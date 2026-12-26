"""Tests for picking and downloading merged video and audio streams."""
import io
import os
from unittest import mock

import pytest

from pytube import MergedStream, StreamQuery, cli, exceptions
from tests.stream_factory import (
    TRACK_ES,
    TRACK_ORIGINAL,
    XTAGS_DRC,
    XTAGS_DUBBED_ES,
    XTAGS_ORIGINAL,
    make_stream,
)


@pytest.fixture
def adaptive_only(cipher_signature):
    """The fixture's streams without the progressive ones, as VISION_OS gives."""
    return StreamQuery(
        [s for s in cipher_signature.streams if not s.is_progressive]
    )


def _stream(cipher_signature, itag):
    return cipher_signature.streams.get_by_itag(itag)


# Picking streams


def test_highest_resolution_prefers_progressive(cipher_signature):
    stream = cipher_signature.streams.get_highest_resolution()
    assert stream.itag == 22
    assert stream.is_progressive


def test_highest_resolution_merges_when_no_progressive(adaptive_only):
    stream = adaptive_only.get_highest_resolution()
    assert isinstance(stream, MergedStream)
    # 1080p: mp4 over webm, H.264 (137) over AV1 (399)
    assert stream.video_stream.itag == 137
    assert stream.audio_stream.itag == 140
    assert stream.resolution == '1080p'
    assert stream.subtype == 'mp4'
    assert stream.includes_audio_track and stream.includes_video_track
    assert not stream.is_progressive


def test_lowest_resolution_merges_when_no_progressive(adaptive_only):
    stream = adaptive_only.get_lowest_resolution()
    assert isinstance(stream, MergedStream)
    assert stream.video_stream.itag == 160
    assert stream.resolution == '144p'


def test_get_by_resolution_merges_when_no_progressive(adaptive_only):
    stream = adaptive_only.get_by_resolution('480p')
    assert isinstance(stream, MergedStream)
    assert stream.video_stream.itag == 135
    assert adaptive_only.get_by_resolution('4320p') is None


def test_get_by_resolution_prefers_progressive(cipher_signature):
    assert cipher_signature.streams.get_by_resolution('720p').itag == 22


def test_webm_video_pairs_with_webm_audio(cipher_signature):
    webm_only = StreamQuery([
        s for s in cipher_signature.streams
        if not s.is_progressive and s.subtype == 'webm'
    ])
    stream = webm_only.get_highest_resolution()
    assert stream.video_stream.itag == 248
    assert stream.audio_stream.itag == 251
    assert stream.subtype == 'webm'


def test_mixed_containers_merge_to_mkv(cipher_signature):
    query = StreamQuery([
        _stream(cipher_signature, 248), _stream(cipher_signature, 140)
    ])
    stream = query.get_highest_resolution()
    assert stream.subtype == 'mkv'
    assert stream.default_filename.endswith('.mkv')


def test_no_audio_or_no_video_gives_none(cipher_signature):
    video_only = StreamQuery([_stream(cipher_signature, 137)])
    audio_only = StreamQuery([_stream(cipher_signature, 140)])
    assert video_only.get_highest_resolution() is None
    assert audio_only.get_highest_resolution() is None
    assert audio_only.get_lowest_resolution() is None


# Downloading


@pytest.fixture
def merged(cipher_signature):
    return MergedStream(
        video_stream=_stream(cipher_signature, 137),
        audio_stream=_stream(cipher_signature, 140),
    )


def _fake_part_download(self, output_path=None, filename=None, **kwargs):
    path = os.path.join(output_path, filename)
    with open(path, 'wb') as fh:
        fh.write(b'part')
    return path


def _fake_ffmpeg(returncode=0, stderr=''):
    def run(command, **kwargs):
        if returncode == 0:
            with open(command[-1], 'wb') as fh:
                fh.write(b'merged')
        result = mock.Mock()
        result.returncode = returncode
        result.stderr = stderr
        return result
    return run


@mock.patch('pytube.merged_stream.ffmpeg_path', return_value=None)
@mock.patch('pytube.streams.Stream.download')
def test_download_without_ffmpeg_raises_before_downloading(
    download, which, merged, tmp_path
):
    with pytest.raises(exceptions.FFmpegNotFound) as err:
        merged.download(output_path=str(tmp_path))
    assert 'ffmpeg' in str(err.value)
    assert 'get_audio_only()' in str(err.value)
    download.assert_not_called()
    assert os.listdir(tmp_path) == []


FFMPEG = mock.patch(
    'pytube.merged_stream.ffmpeg_path', return_value='/usr/bin/ffmpeg'
)
PARTS = mock.patch('pytube.streams.Stream.download', _fake_part_download)


@mock.patch('pytube.merged_stream.subprocess.run')
@FFMPEG
@PARTS
def test_download_merges_and_cleans_up(which, run, merged, tmp_path):
    run.side_effect = _fake_ffmpeg()
    completed = []
    on_complete = lambda stream, path: completed.append((stream, path))  # noqa: E731
    merged.video_stream._monostate.on_complete = on_complete

    path = merged.download(output_path=str(tmp_path), filename='out.mp4')

    assert path == os.path.join(str(tmp_path), 'out.mp4')
    with open(path, 'rb') as fh:
        assert fh.read() == b'merged'
    # The staging directory and parts are gone
    assert os.listdir(tmp_path) == ['out.mp4']
    command = run.call_args[0][0]
    assert command[0] == '/usr/bin/ffmpeg'
    assert command[command.index('-c') + 1] == 'copy'
    assert command[command.index('-f') + 1] == 'mp4'
    inputs = [command[i + 1] for i, a in enumerate(command) if a == '-i']
    assert [os.path.basename(i) for i in inputs] == ['video.mp4', 'audio.mp4']
    staging = os.path.dirname(inputs[0])
    assert os.path.dirname(staging) == str(tmp_path)
    assert os.path.dirname(command[-1]) == staging
    # Called once, with the merged stream and file, not for the parts, and
    # the YouTube object's callback is left as it was
    assert completed == [(merged, path)]
    assert merged.video_stream._monostate.on_complete is on_complete


@mock.patch('pytube.merged_stream.subprocess.run')
@FFMPEG
@PARTS
def test_download_leaves_other_files_alone(which, run, merged, tmp_path):
    run.side_effect = _fake_ffmpeg()
    for name in ('out.video-part.mp4', 'video.mp4', 'audio.mp4'):
        (tmp_path / name).write_bytes(b'not ours')

    merged.download(output_path=str(tmp_path), filename='out.mp4')

    for name in ('out.video-part.mp4', 'video.mp4', 'audio.mp4'):
        assert (tmp_path / name).read_bytes() == b'not ours'


@mock.patch('pytube.merged_stream.subprocess.run')
@FFMPEG
@PARTS
def test_failed_merge_raises_and_cleans_up(which, run, merged, tmp_path):
    run.side_effect = _fake_ffmpeg(returncode=1, stderr='Invalid data found')
    on_complete = mock.Mock()
    merged.video_stream._monostate.on_complete = on_complete

    with pytest.raises(exceptions.FFmpegError) as err:
        merged.download(output_path=str(tmp_path), filename='out.mp4')

    assert 'Invalid data found' in str(err.value)
    assert os.listdir(tmp_path) == []
    on_complete.assert_not_called()
    assert merged.video_stream._monostate.on_complete is on_complete


@mock.patch('pytube.merged_stream.subprocess.run')
@FFMPEG
@PARTS
def test_interrupted_merge_leaves_no_output(which, run, merged, tmp_path):
    def interrupted(command, **kwargs):
        with open(command[-1], 'wb') as fh:
            fh.write(b'half')
        raise KeyboardInterrupt
    run.side_effect = interrupted

    with pytest.raises(KeyboardInterrupt):
        merged.download(output_path=str(tmp_path), filename='out.mp4')

    # Nothing at the output path for a retry to mistake for a finished file
    assert os.listdir(tmp_path) == []


@mock.patch('pytube.merged_stream.subprocess.run')
@FFMPEG
@mock.patch('pytube.streams.Stream.download')
def test_failed_part_download_cleans_up(download, which, run, merged, tmp_path):
    def partial(self=None, output_path=None, filename=None, **kwargs):
        with open(os.path.join(output_path, filename), 'wb') as fh:
            fh.write(b'par')
        raise OSError('connection reset')
    download.side_effect = partial

    with pytest.raises(OSError):
        merged.download(output_path=str(tmp_path), filename='out.mp4')

    assert os.listdir(tmp_path) == []
    run.assert_not_called()


@mock.patch('pytube.merged_stream.subprocess.run')
@FFMPEG
@PARTS
def test_container_given_to_ffmpeg_for_any_filename(
    which, run, cipher_signature, tmp_path
):
    run.side_effect = _fake_ffmpeg()
    mkv = MergedStream(
        video_stream=_stream(cipher_signature, 248),
        audio_stream=_stream(cipher_signature, 140),
    )

    path = mkv.download(output_path=str(tmp_path), filename='no extension')

    assert os.path.basename(path) == 'no extension'
    command = run.call_args[0][0]
    assert command[command.index('-f') + 1] == 'matroska'


@mock.patch('pytube.merged_stream.subprocess.run')
@FFMPEG
@PARTS
def test_replacing_a_file_keeps_its_mode(which, run, merged, tmp_path):
    run.side_effect = _fake_ffmpeg()
    existing = tmp_path / 'out.mp4'
    existing.write_bytes(b'old')
    existing.chmod(0o600)
    mode = existing.stat().st_mode  # what the platform actually applied

    merged.download(
        output_path=str(tmp_path), filename='out.mp4', skip_existing=False
    )

    assert existing.read_bytes() == b'merged'
    assert existing.stat().st_mode == mode
    if os.name == 'posix':
        assert existing.stat().st_mode & 0o777 == 0o600


@mock.patch('pytube.merged_stream.subprocess.run')
@FFMPEG
@mock.patch('pytube.streams.Stream.download')
def test_file_without_write_bits_is_not_replaced_even_for_root(
    download, which, run, merged, tmp_path
):
    existing = tmp_path / 'out.mp4'
    existing.write_bytes(b'keep me')
    existing.chmod(0o444)
    try:
        # os.access says yes for root; the missing write bits still count
        with mock.patch('pytube.merged_stream.os.access', return_value=True):
            with pytest.raises(PermissionError):
                merged.download(
                    output_path=str(tmp_path), filename='out.mp4',
                    skip_existing=False,
                )
    finally:
        existing.chmod(0o644)
    assert existing.read_bytes() == b'keep me'
    download.assert_not_called()


@mock.patch('pytube.merged_stream.subprocess.run')
@FFMPEG
@mock.patch('pytube.streams.Stream.download')
def test_destination_made_read_only_during_download_is_kept(
    download, which, run, merged, tmp_path
):
    existing = tmp_path / 'out.mp4'
    existing.write_bytes(b'keep me')

    def part(output_path=None, filename=None, **kwargs):
        existing.chmod(0o444)  # another process locks it meanwhile
        path = os.path.join(output_path, filename)
        with open(path, 'wb') as fh:
            fh.write(b'part')
        return path
    download.side_effect = part
    run.side_effect = _fake_ffmpeg()

    try:
        with pytest.raises(PermissionError):
            merged.download(
                output_path=str(tmp_path), filename='out.mp4',
                skip_existing=False,
            )
    finally:
        existing.chmod(0o644)
    assert existing.read_bytes() == b'keep me'
    assert os.listdir(tmp_path) == ['out.mp4']


@mock.patch('pytube.merged_stream.subprocess.run')
@FFMPEG
@mock.patch('pytube.streams.Stream.download')
def test_read_only_file_is_not_replaced(download, which, run, merged, tmp_path):
    existing = tmp_path / 'out.mp4'
    existing.write_bytes(b'keep me')
    with mock.patch('pytube.merged_stream.os.access', return_value=False):
        with pytest.raises(PermissionError):
            merged.download(
                output_path=str(tmp_path), filename='out.mp4',
                skip_existing=False,
            )
    assert existing.read_bytes() == b'keep me'
    download.assert_not_called()
    assert os.listdir(tmp_path) == ['out.mp4']


def _ffprobe(stdout):
    result = mock.Mock()
    result.returncode = 0
    result.stdout = stdout + '\n'
    return result


FFPROBE = mock.patch(
    'pytube.merged_stream.ffprobe_path', return_value='/usr/bin/ffprobe'
)


def test_merge_tag_tells_the_audio_track_and_drc_apart(merged):
    video = merged.video_stream
    dubbed = MergedStream(
        video, make_stream(140, xtags=XTAGS_DUBBED_ES, audioTrack=TRACK_ES)
    )
    drc = MergedStream(video, make_stream(140, xtags=XTAGS_DRC, isDrc=True))
    original = MergedStream(
        video,
        make_stream(140, xtags=XTAGS_ORIGINAL, audioTrack=TRACK_ORIGINAL),
    )
    assert len({merged._merge_tag, dubbed._merge_tag, drc._merge_tag}) == 3
    # The original keeps the tag that files already carry.
    assert original._merge_tag == merged._merge_tag
    assert dubbed._legacy_merge_tag != merged._legacy_merge_tag


def test_merge_tag_depends_on_video_and_both_streams(merged, cipher_signature):
    other_audio = MergedStream(merged.video_stream, _stream(cipher_signature, 139))
    other_video = MergedStream(_stream(cipher_signature, 136), merged.audio_stream)
    tags = {merged._merge_tag, other_audio._merge_tag, other_video._merge_tag}
    assert len(tags) == 3
    with mock.patch.object(merged.video_stream._monostate, 'video_id', 'other'):
        assert merged._merge_tag not in tags


@mock.patch('pytube.merged_stream.subprocess.run')
@FFPROBE
@FFMPEG
@mock.patch('pytube.streams.Stream.download')
def test_download_skips_a_file_tagged_by_15_1_0(
    download, which, probe, run, merged, tmp_path
):
    (tmp_path / 'out.mp4').write_bytes(b'already here')
    video = merged.video_stream._monostate.video_id
    run.return_value = _ffprobe(f'pytube-merge {video}:137+140')

    merged.download(output_path=str(tmp_path), filename='out.mp4')

    download.assert_not_called()


@mock.patch('pytube.merged_stream.subprocess.run')
@FFPROBE
@FFMPEG
@mock.patch('pytube.streams.Stream.download')
def test_download_skips_the_same_merge(
    download, which, probe, run, merged, tmp_path
):
    existing = tmp_path / 'out.mp4'
    existing.write_bytes(b'already here')
    run.return_value = _ffprobe(merged._merge_tag)
    completed = []
    merged.video_stream._monostate.on_complete = (
        lambda stream, path: completed.append(stream)
    )

    path = merged.download(output_path=str(tmp_path), filename='out.mp4')

    assert path == str(existing)
    download.assert_not_called()
    assert run.call_count == 1
    assert run.call_args[0][0][0] == '/usr/bin/ffprobe'
    assert completed == [merged]


@pytest.mark.parametrize('tag', [
    '',  # an audio-only download, or any file pytube didn't merge
    'pytube-merge 0123456789abcdef0123456789abcdef',  # another merge
])
@mock.patch('pytube.merged_stream.subprocess.run')
@FFPROBE
@FFMPEG
@PARTS
def test_download_replaces_a_different_file(
    which, probe, run, merged, tmp_path, tag
):
    existing = tmp_path / 'out.mp4'
    existing.write_bytes(b'something else')
    merge = _fake_ffmpeg()
    run.side_effect = lambda command, **kw: (
        _ffprobe(tag)
        if command[0].endswith('ffprobe') else merge(command, **kw)
    )

    merged.download(output_path=str(tmp_path), filename='out.mp4')

    assert existing.read_bytes() == b'merged'


@mock.patch('pytube.merged_stream.subprocess.run')
@mock.patch('pytube.merged_stream.ffprobe_path', return_value=None)
@FFMPEG
@PARTS
def test_download_without_ffprobe_never_skips(which, probe, run, merged, tmp_path):
    (tmp_path / 'out.mp4').write_bytes(b'something')
    run.side_effect = _fake_ffmpeg()

    merged.download(output_path=str(tmp_path), filename='out.mp4')

    assert (tmp_path / 'out.mp4').read_bytes() == b'merged'


@mock.patch('pytube.merged_stream.subprocess.run')
@FFMPEG
@PARTS
def test_merge_tags_the_file(which, run, merged, tmp_path):
    run.side_effect = _fake_ffmpeg()
    merged.download(output_path=str(tmp_path), filename='out.mp4')
    command = run.call_args[0][0]
    assert command[command.index('-metadata') + 1] == (
        f'comment={merged._merge_tag}'
    )
    # A hash, so the file doesn't carry the video id
    assert merged._merge_tag.startswith('pytube-merge ')
    assert '2lAe1cqCOXo' not in merged._merge_tag


@mock.patch('pytube.merged_stream.subprocess.run')
@FFMPEG
@PARTS
def test_stream_to_buffer(which, run, merged):
    run.side_effect = _fake_ffmpeg()
    completed = []
    merged.video_stream._monostate.on_complete = (
        lambda stream, path: completed.append((stream, path))
    )
    buffer = io.BytesIO()

    merged.stream_to_buffer(buffer)

    assert buffer.getvalue() == b'merged'
    assert completed == [(merged, None)]


def test_merged_stream_describes_both_parts(merged):
    with mock.patch.object(
        type(merged.video_stream), 'filesize', new_callable=mock.PropertyMock
    ) as filesize:
        filesize.side_effect = [100, 20]
        assert merged.filesize == 120
    with mock.patch.object(
        type(merged.video_stream), 'filesize', new_callable=mock.PropertyMock
    ) as filesize:
        filesize.return_value = 1024 * 1024
        assert merged.filesize_mb == 2.0
        assert merged.filesize_kb == 2048.0
    assert merged.bitrate == (
        merged.video_stream.bitrate + merged.audio_stream.bitrate
    )
    assert merged.codecs == [
        merged.video_stream.video_codec, merged.audio_stream.audio_codec
    ]
    assert merged.expiration == min(
        merged.video_stream.expiration, merged.audio_stream.expiration
    )
    assert merged.itag == 137
    assert merged.abr == '128kbps'
    assert merged.mime_type == 'video/mp4'
    assert 'itag="137"' in repr(merged)


# CLI


@mock.patch('pytube.cli._perform_args_on_youtube')
@mock.patch('pytube.cli.YouTube')
def test_cli_single_video_reports_missing_ffmpeg(youtube, perform, capsys):
    perform.side_effect = exceptions.FFmpegNotFound(137)
    with mock.patch('sys.argv', ['pytube', 'https://youtu.be/2lAe1cqCOXo']):
        with pytest.raises(SystemExit) as exit_info:
            cli.main()
    assert exit_info.value.code == 1
    out = capsys.readouterr().out
    assert 'ffmpeg' in out
    assert '--itag' in out


@mock.patch('pytube.cli._perform_args_on_youtube')
@mock.patch('pytube.cli.Playlist')
def test_cli_playlist_carries_on_after_a_failed_merge(playlist, perform, capsys):
    playlist.return_value.videos = ['first', 'second']
    playlist.return_value.title = 'list'
    perform.side_effect = [exceptions.FFmpegError(1, 'bad data'), None]
    url = 'https://www.youtube.com/playlist?list=PL123'
    with mock.patch('sys.argv', ['pytube', url, '--target', 'out']):
        cli.main()
    assert perform.call_count == 2
    assert 'There was an error with video: first' in capsys.readouterr().out


def test_cli_default_download_lets_merge_errors_through(merged):
    youtube = mock.Mock()
    youtube.streams.get_highest_resolution.return_value = merged
    with mock.patch.object(
        cli, '_download', side_effect=exceptions.FFmpegNotFound(137)
    ), pytest.raises(exceptions.FFmpegNotFound):
        cli.download_highest_resolution_progressive(youtube, 'highest')


@mock.patch('pytube.cli.display_streams')
def test_cli_default_download_without_video(display_streams, capsys):
    youtube = mock.Mock()
    youtube.streams.get_highest_resolution.return_value = None
    cli.download_highest_resolution_progressive(youtube, 'highest')
    assert 'Could not find a video stream' in capsys.readouterr().out
    display_streams.assert_called_once_with(youtube)


@mock.patch('pytube.cli._download')
def test_cli_default_download_uses_merged_stream(_download, merged):
    youtube = mock.Mock()
    youtube.streams.get_highest_resolution.return_value = merged
    cli.download_highest_resolution_progressive(youtube, 'highest', target='/t')
    _download.assert_called_once_with(merged, target='/t')


# interrupt_checker


@mock.patch('pytube.merged_stream.subprocess.run')
@FFMPEG
@mock.patch('pytube.streams.Stream.download', return_value=None)
def test_interrupted_merge_returns_none_and_leaves_nothing(
    download, which, run, merged, tmp_path
):
    on_complete = mock.Mock()
    merged.video_stream._monostate.on_complete = on_complete
    checker = mock.Mock(return_value=True)

    result = merged.download(output_path=str(tmp_path), interrupt_checker=checker)

    assert result is None
    # The checker is passed on to the part downloads
    assert download.call_args.kwargs['interrupt_checker'] is checker
    # and the audio isn't started once the video was interrupted
    assert download.call_count == 1
    run.assert_not_called()
    on_complete.assert_not_called()
    assert os.listdir(tmp_path) == []


@mock.patch('pytube.merged_stream.subprocess.run')
@FFMPEG
@mock.patch('pytube.streams.Stream.download')
def test_merge_without_interrupt_checker_calls_parts_as_before(
    download, which, run, merged, tmp_path
):
    download.side_effect = lambda **kwargs: _fake_part_download(None, **kwargs)
    run.side_effect = _fake_ffmpeg()

    merged.download(output_path=str(tmp_path), filename='out.mp4')

    assert all('interrupt_checker' not in c.kwargs for c in download.call_args_list)


@pytest.mark.parametrize('cancel_after', ['audio', 'merge'])
@mock.patch('pytube.merged_stream.shutil.which', return_value='/usr/bin/ffmpeg')
@mock.patch('pytube.merged_stream.subprocess.run')
def test_interrupt_once_the_parts_are_down_installs_nothing(
    run, which, cancel_after, merged, tmp_path
):
    ffmpeg = _fake_ffmpeg()
    on_complete = mock.Mock()
    merged.video_stream._monostate.on_complete = on_complete
    cancelled = []

    def part(self, output_path=None, filename=None, **kwargs):
        if cancel_after == 'audio' and filename.startswith('audio'):
            cancelled.append(True)
        return _fake_part_download(self, output_path, filename)

    def merge(command, **kwargs):
        if cancel_after == 'merge':
            cancelled.append(True)
        return ffmpeg(command, **kwargs)

    run.side_effect = merge
    with mock.patch('pytube.merged_stream.Stream.download', part):
        result = merged.download(
            output_path=str(tmp_path), filename='out.mp4',
            interrupt_checker=lambda: bool(cancelled),
        )
    assert result is None
    assert run.call_count == (1 if cancel_after == 'merge' else 0)
    assert os.listdir(tmp_path) == []
    on_complete.assert_not_called()
