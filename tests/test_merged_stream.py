"""Tests for picking and downloading merged video and audio streams."""
import os
from unittest import mock

import pytest

from pytube import MergedStream, StreamQuery, cli, exceptions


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


@mock.patch('pytube.merged_stream.subprocess.run')
@mock.patch('pytube.merged_stream.ffmpeg_path', return_value='/usr/bin/ffmpeg')
@mock.patch('pytube.streams.Stream.download', _fake_part_download)
def test_download_merges_and_cleans_up(which, run, merged, tmp_path):
    run.side_effect = _fake_ffmpeg()
    completed = []
    merged.video_stream._monostate.on_complete = (
        lambda stream, path: completed.append(path)
    )

    path = merged.download(output_path=str(tmp_path), filename='out.mp4')

    assert path == os.path.join(str(tmp_path), 'out.mp4')
    assert os.listdir(tmp_path) == ['out.mp4']
    command = run.call_args[0][0]
    assert command[0] == '/usr/bin/ffmpeg'
    assert command[-1] == path
    assert command[command.index('-c') + 1] == 'copy'
    inputs = [command[i + 1] for i, a in enumerate(command) if a == '-i']
    assert [os.path.basename(i) for i in inputs] == [
        'out.video-part.mp4', 'out.audio-part.mp4'
    ]
    # Called once, for the merged file, not for the parts
    assert completed == [path]


@mock.patch('pytube.merged_stream.subprocess.run')
@mock.patch('pytube.merged_stream.ffmpeg_path', return_value='/usr/bin/ffmpeg')
@mock.patch('pytube.streams.Stream.download', _fake_part_download)
def test_failed_merge_raises_and_cleans_up(which, run, merged, tmp_path):
    run.side_effect = _fake_ffmpeg(returncode=1, stderr='Invalid data found')
    on_complete = mock.Mock()
    merged.video_stream._monostate.on_complete = on_complete

    with pytest.raises(exceptions.FFmpegError) as err:
        merged.download(output_path=str(tmp_path), filename='out.mp4')

    assert 'Invalid data found' in str(err.value)
    assert os.listdir(tmp_path) == []
    on_complete.assert_not_called()
    # The callback is restored for later downloads
    assert merged.video_stream._monostate.on_complete is on_complete


@mock.patch('pytube.merged_stream.subprocess.run')
@mock.patch('pytube.merged_stream.ffmpeg_path', return_value='/usr/bin/ffmpeg')
@mock.patch('pytube.streams.Stream.download')
def test_download_skips_existing_file(download, which, run, merged, tmp_path):
    existing = tmp_path / 'out.mp4'
    existing.write_bytes(b'already here')

    path = merged.download(output_path=str(tmp_path), filename='out.mp4')

    assert path == str(existing)
    download.assert_not_called()
    run.assert_not_called()


def test_merged_stream_describes_both_parts(merged):
    with mock.patch.object(
        type(merged.video_stream), 'filesize', new_callable=mock.PropertyMock
    ) as filesize:
        filesize.side_effect = [100, 20]
        assert merged.filesize == 120
    assert merged.itag == 137
    assert merged.abr == '128kbps'
    assert merged.mime_type == 'video/mp4'
    assert 'itag="137"' in repr(merged)


# CLI


def test_cli_default_download_reports_missing_ffmpeg(merged, capsys):
    youtube = mock.Mock()
    youtube.streams.get_highest_resolution.return_value = merged
    with mock.patch.object(
        cli, '_download', side_effect=exceptions.FFmpegNotFound(137)
    ), pytest.raises(SystemExit) as exit_info:
        cli.download_highest_resolution_progressive(youtube, 'highest')
    assert exit_info.value.code == 1
    out = capsys.readouterr().out
    assert 'ffmpeg' in out
    assert '--itag' in out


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
