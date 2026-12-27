import io
import os
import random
import struct
import threading
from datetime import datetime
from unittest import mock
from unittest.mock import MagicMock
from urllib.error import HTTPError

import pytest

from pytube import Stream, exceptions, request
from pytube.exceptions import MaxRetriesExceeded
from pytube.itags import get_format_profile
from tests.stream_factory import (
    TRACK_ES,
    TRACK_ORIGINAL,
    XTAGS_DRC,
    XTAGS_DUBBED_ES,
    XTAGS_ORIGINAL,
    make_stream,
)


@mock.patch("pytube.streams.request")
def test_stream_to_buffer(mock_request, cipher_signature):
    # Given
    stream_bytes = iter(
        [
            bytes(os.urandom(8 * 1024)),
            bytes(os.urandom(8 * 1024)),
            bytes(os.urandom(8 * 1024)),
        ]
    )
    mock_request.stream.return_value = stream_bytes
    buffer = MagicMock()
    # When
    cipher_signature.streams[0].stream_to_buffer(buffer)
    # Then
    assert buffer.write.call_count == 3


def test_filesize(cipher_signature):
    assert cipher_signature.streams[0].filesize == 3399554


def test_filesize_kb(cipher_signature):
    assert cipher_signature.streams[0].filesize_kb == 3319.877


def test_filesize_mb(cipher_signature):
    assert cipher_signature.streams[0].filesize_mb == 3.243


def test_filesize_gb(cipher_signature):
    assert cipher_signature.streams[0].filesize_gb == 0.004


def test_filesize_approx(cipher_signature):
    stream = cipher_signature.streams[0]

    assert stream.filesize_approx == 3403320
    stream.bitrate = None
    assert stream.filesize_approx == 3399554


def test_default_filename(cipher_signature):
    expected = "YouTube Rewind 2019 For the Record  YouTubeRewind.3gpp"
    stream = cipher_signature.streams[0]
    assert stream.default_filename == expected


def test_title(cipher_signature):
    expected = "YouTube Rewind 2019: For the Record | #YouTubeRewind"
    assert cipher_signature.title == expected


def test_expiration(cipher_signature):
    assert cipher_signature.streams[0].expiration >= datetime(2020, 10, 30, 5, 39, 41)


def test_caption_tracks(presigned_video):
    assert len(presigned_video.caption_tracks) == 13


def test_captions(presigned_video):
    assert len(presigned_video.captions) == 13


def test_description(cipher_signature):
    expected = (
        "In 2018, we made something you didn’t like. "
        "For Rewind 2019, let’s see what you DID like.\n\n"
        "Celebrating the creators, music and moments "
        "that mattered most to you in 2019. \n\n"
        "To learn how the top lists in Rewind were generated: "
        "https://rewind.youtube/about\n\n"
        "Top lists featured the following channels:\n\n"
        "@1MILLION Dance Studio \n@A4 \n@Anaysa \n"
        "@Andymation \n@Ariana Grande \n@Awez Darbar \n"
        "@AzzyLand \n@Billie Eilish \n@Black Gryph0n \n"
        "@BLACKPINK \n@ChapkisDanceUSA \n@Daddy Yankee \n"
        "@David Dobrik \n@Dude Perfect \n@Felipe Neto \n"
        "@Fischer's-フィッシャーズ- \n@Galen Hooks \n@ibighit \n"
        "@James Charles \n@jeffreestar \n@Jelly \n@Kylie Jenner \n"
        "@LazarBeam \n@Lil Dicky \n@Lil Nas X \n@LOUD \n@LOUD Babi \n"
        "@LOUD Coringa \n@Magnet World \n@MrBeast \n"
        "@Nilson Izaias Papinho Oficial \n@Noah Schnapp\n"
        "@백종원의 요리비책 Paik's Cuisine \n@Pencilmation \n@PewDiePie \n"
        "@SethEverman \n@shane \n@Shawn Mendes \n@Team Naach \n"
        "@whinderssonnunes \n@워크맨-Workman \n@하루한끼 one meal a day \n\n"
        "To see the full list of featured channels in Rewind 2019, "
        "visit: https://rewind.youtube/about"
    )
    assert cipher_signature.description == expected


def test_rating(cipher_signature):
    """Test the rating value of a YouTube object.

    This changes each time we rebuild the json files, so we want to use
    an estimate of where it will be. The two values seen to make this
    estimate were 2.073431 and 2.0860765. This represents a range of
    ~0.007 below and ~0.006 above 2.08. Allowing for up to 0.02 in either
    direction should provide a steady indicator of correctness.
    """
    assert abs(cipher_signature.rating - 2.08) < 0.02


def test_length(cipher_signature):
    assert cipher_signature.length == 337


def test_views(cipher_signature):
    assert cipher_signature.views >= 108531745


def test_download(cipher_signature, tmp_path):
    stream = cipher_signature.streams[0]
    stream._filesize = 4
    with mock.patch("pytube.request.stream", return_value=iter([b"data"])):
        saved = stream.download(str(tmp_path))
    with open(saved, "rb") as fh:
        assert fh.read() == b"data"


def test_download_with_prefix(cipher_signature, tmp_path):
    stream = cipher_signature.streams[0]
    stream._filesize = 4
    with mock.patch("pytube.request.stream", return_value=iter([b"data"])):
        file_path = stream.download(str(tmp_path), filename_prefix="prefix")
    assert file_path == os.path.join(
        str(tmp_path),
        "prefixYouTube Rewind 2019 For the Record  YouTubeRewind.3gpp"
    )


def test_download_with_filename(cipher_signature, tmp_path):
    stream = cipher_signature.streams[0]
    stream._filesize = 4
    with mock.patch("pytube.request.stream", return_value=iter([b"data"])):
        file_path = stream.download(str(tmp_path), filename="cool name bro")
    assert file_path == os.path.join(str(tmp_path), "cool name bro")


@mock.patch(
    "pytube.request.head", MagicMock(return_value={"content-length": "16384"})
)
@mock.patch(
    "pytube.request.stream",
    MagicMock(return_value=iter([str(random.getrandbits(8 * 1024))])),
)
@mock.patch("pytube.streams.target_directory", MagicMock(return_value="/target"))
@mock.patch("os.path.isfile", MagicMock(return_value=True))
def test_download_with_existing(cipher_signature):
    with mock.patch("pytube.streams.open", mock.mock_open(), create=True):
        stream = cipher_signature.streams[0]
        with mock.patch("os.path.getsize", return_value=stream.filesize):
            file_path = stream.download()
        assert file_path == os.path.join(
            "/target",
            "YouTube Rewind 2019 For the Record  YouTubeRewind.3gpp"
        )
        assert not request.stream.called


def test_download_with_existing_no_skip(cipher_signature, tmp_path):
    stream = cipher_signature.streams[0]
    stream._filesize = 4
    name = "YouTube Rewind 2019 For the Record  YouTubeRewind.3gpp"
    (tmp_path / name).write_bytes(b"old!")  # the right size, so only the flag
    with mock.patch(
        "pytube.request.stream", return_value=iter([b"data"])
    ) as chunks:
        file_path = stream.download(str(tmp_path), skip_existing=False)
    assert file_path == os.path.join(str(tmp_path), name)
    assert chunks.called
    assert (tmp_path / name).read_bytes() == b"data"


def test_progressive_streams_return_includes_audio_track(cipher_signature):
    stream = cipher_signature.streams.filter(progressive=True)[0]
    assert stream.includes_audio_track


def test_progressive_streams_return_includes_video_track(cipher_signature):
    stream = cipher_signature.streams.filter(progressive=True)[0]
    assert stream.includes_video_track


def test_on_progress_hook(cipher_signature, tmp_path):
    callback_fn = mock.MagicMock()
    cipher_signature.register_on_progress_callback(callback_fn)
    stream = cipher_signature.streams[0]
    stream._filesize = 4

    with mock.patch("pytube.request.stream", return_value=iter([b"data"])):
        stream.download(str(tmp_path))
    assert callback_fn.called
    args, _ = callback_fn.call_args
    assert len(args) == 3
    stream, _, _ = args
    assert isinstance(stream, Stream)


def test_on_complete_hook(cipher_signature, tmp_path):
    callback_fn = mock.MagicMock()
    cipher_signature.register_on_complete_callback(callback_fn)
    stream = cipher_signature.streams[0]
    stream._filesize = 4

    with mock.patch("pytube.request.stream", return_value=iter([b"data"])):
        stream.download(str(tmp_path))
    assert callback_fn.called


def test_author(cipher_signature):
    assert cipher_signature.author == 'YouTube'


def test_thumbnail_when_in_details(cipher_signature):
    expected = f"https://i.ytimg.com/vi/{cipher_signature.video_id}/sddefault.jpg"
    cipher_signature._player_response = {
        "videoDetails": {"thumbnail": {"thumbnails": [{"url": expected}]}}
    }
    assert cipher_signature.thumbnail_url == expected


def test_repr_for_audio_streams(cipher_signature):
    stream = str(cipher_signature.streams.filter(only_audio=True)[1])
    expected = (
        '<Stream: itag="140" mime_type="audio/mp4" abr="128kbps" '
        'acodec="mp4a.40.2" progressive="False" type="audio">'
    )
    assert stream == expected


def test_repr_for_video_streams(cipher_signature):
    stream = str(cipher_signature.streams.filter(only_video=True)[0])
    expected = (
        '<Stream: itag="137" mime_type="video/mp4" res="1080p" fps="24fps" '
        'vcodec="avc1.640028" progressive="False" type="video">'
    )
    assert stream == expected


def test_repr_for_progressive_streams(cipher_signature):
    stream_reprs = [
        str(s)
        for s in cipher_signature.streams.filter(progressive=True)
    ]
    expected = (
        '<Stream: itag="18" mime_type="video/mp4" res="360p" fps="24fps" '
        'vcodec="avc1.42001E" acodec="mp4a.40.2" progressive="True" '
        'type="video">'
    )
    assert expected in stream_reprs


def test_repr_for_adaptive_streams(cipher_signature):
    stream = str(cipher_signature.streams.filter(adaptive=True)[0])
    expected = (
        '<Stream: itag="137" mime_type="video/mp4" res="1080p" fps="24fps" '
        'vcodec="avc1.640028" progressive="False" type="video">'
    )
    assert stream == expected


def test_segmented_stream_on_404(cipher_signature, tmp_path):
    stream = cipher_signature.streams.filter(adaptive=True)[0]
    with mock.patch('pytube.request.head') as mock_head:
        with mock.patch('pytube.request.urlopen') as mock_url_open:
            # Mock the responses to YouTube
            mock_url_open_object = mock.Mock()

            # These are our 4 "segments" of a dash stream
            # The first explains how many pieces there are, and
            # the rest are those pieces
            responses = [
                b'Raw_data\r\nSegment-Count: 3',
                b'a',
                b'b',
                b'c',
            ]
            joined_responses = b''.join(responses)

            # We create response headers to match the segments
            response_headers = [
                {
                    'content-length': len(r),
                    'Content-Length': str(len(r)),
                    'Content-Range': f'0-{str(len(r))}/{str(len(r))}'
                }
                for r in responses
            ]

            # Request order for stream:
            #   1. get(url&sn=0)
            #   2. head(url&sn=[1,2,3])
            #   3. info(url) -> 404
            #   4. get(url&sn=0)
            #   5. get(url&sn=[1,2,3])

            # Handle filesize requests
            mock_head.side_effect = [
                HTTPError('', 404, 'Not Found', None, None),
                *response_headers[1:],
            ]

            # Each response must be followed by None, to break iteration
            #  in the stream() function
            mock_url_open_object.read.side_effect = [
                responses[0], None,
                responses[1], None,
                responses[2], None,
                responses[3], None,
            ]

            # This handles the HEAD requests to get content-length
            mock_url_open_object.info.side_effect = [
                HTTPError('', 404, 'Not Found', None, None),
                *response_headers
            ]

            mock_url_open.return_value = mock_url_open_object

            fp = stream.download(str(tmp_path))

            with open(fp, 'rb') as fh:
                assert fh.read() == joined_responses


def test_segmented_only_catches_404(cipher_signature):
    stream = cipher_signature.streams.filter(adaptive=True)[0]
    with mock.patch('pytube.request.stream') as mock_stream:
        mock_stream.side_effect = HTTPError('', 403, 'Forbidden', None, None)
        with mock.patch("pytube.streams.open", mock.mock_open(), create=True):
            with pytest.raises(HTTPError):
                stream.download()


def test_stream_missing_bitrate(cipher_signature):
    stream_data = {
        "url": "https://example.com/videoplayback",
        "itag": 18,
        "mimeType": 'video/mp4; codecs="avc1.42001E, mp4a.40.2"',
        "is_otf": False,
        "contentLength": "1024",
    }
    stream = Stream(stream_data, cipher_signature.streams[0]._monostate)
    assert stream.bitrate is None
    assert stream.filesize_approx == 1024


def test_download_atomic_success_and_cleanup_on_error(cipher_signature, tmp_path):
    stream = cipher_signature.streams[0]
    stream._filesize = 6
    out_file = tmp_path / "video.mp4"
    unrelated_part = tmp_path / "video.mp4.part"
    unrelated_part.write_bytes(b"keep-me")

    with mock.patch("pytube.streams.request.stream", return_value=iter([b"abc", b"def"])):
        saved = stream.download(output_path=str(tmp_path), filename="video.mp4", atomic=True)
    assert saved == str(out_file)
    assert out_file.read_bytes() == b"abcdef"
    assert unrelated_part.read_bytes() == b"keep-me"

    if os.name == "posix":
        import stat
        os.chmod(out_file, 0o600)
        stream._filesize = 3
        with mock.patch("pytube.streams.request.stream", return_value=iter([b"new"])):
            stream.download(
                output_path=str(tmp_path),
                filename="video.mp4",
                skip_existing=False,
                atomic=True,
            )
        assert out_file.read_bytes() == b"new"
        assert stat.S_IMODE(out_file.stat().st_mode) == 0o600

    stream._filesize = 10
    short_target = tmp_path / "short.mp4"
    with mock.patch("pytube.streams.request.stream", return_value=iter([b"abc"])):
        with pytest.raises(IOError, match="incomplete download"):
            stream.download(output_path=str(tmp_path), filename="short.mp4", atomic=True)
    assert not short_target.exists()
    assert not list(tmp_path.glob(".pytube-*.part"))

    def failing_chunks(*args, **kwargs):
        yield b"partial"
        raise RuntimeError("interrupted")

    target = tmp_path / "failed.mp4"
    with mock.patch("pytube.streams.request.stream", side_effect=failing_chunks):
        with pytest.raises(RuntimeError, match="interrupted"):
            stream.download(output_path=str(tmp_path), filename="failed.mp4", atomic=True)
    assert not target.exists()
    assert not list(tmp_path.glob(".pytube-*.part"))


def test_download_seq_stream_fallback_resets_partial_output(cipher_signature, tmp_path):
    stream = cipher_signature.streams[0]
    stream._filesize = 5

    def stream_partial_404(*args, **kwargs):
        yield b"stale"
        raise HTTPError("", 404, "Not Found", None, None)

    with mock.patch(
        "pytube.streams.request.stream", side_effect=stream_partial_404
    ), mock.patch(
        "pytube.streams.request.seq_stream", return_value=iter([b"fresh"])
    ):
        fp = stream.download(output_path=str(tmp_path), filename="seq.mp4", atomic=True)
    with open(fp, "rb") as fh:
        assert fh.read() == b"fresh"


def test_merged_stream_download_accepts_atomic():
    import inspect

    from pytube.merged_stream import MergedStream

    sig = inspect.signature(MergedStream.download)
    assert "atomic" in sig.parameters
    assert sig.parameters["atomic"].default is False


# Attributes of dubbed, DRC and video streams
# (shapes recorded from YouTube; see tests/stream_factory.py)


def test_audio_track_attributes():
    original = make_stream(
        251, xtags=XTAGS_ORIGINAL, audioTrack=TRACK_ORIGINAL,
        approxDurationMs='1541261', lastModified='1737164522331731',
    )
    dub = make_stream(251, xtags=XTAGS_DUBBED_ES, audioTrack=TRACK_ES)
    assert original.includes_multiple_audio_tracks
    assert original.is_default_audio_track
    assert original.audio_track_name == 'English'
    assert original.audio_track_name_regionalized == 'English (US) original'
    assert original.audio_track_language_id == 'en'
    assert original.audio_track_language_id_regionalized == 'en-US'
    assert original.xtags == XTAGS_ORIGINAL
    assert original.durationMs == 1541261
    assert original.last_Modified == 1737164522331731
    assert not original.is_drc

    assert dub.includes_multiple_audio_tracks
    assert not dub.is_default_audio_track
    assert dub.audio_track_name == dub.audio_track_name_regionalized == 'Spanish'
    assert dub.audio_track_language_id == dub.audio_track_language_id_regionalized == 'es'


def test_audio_track_attributes_without_audio_track():
    stream = make_stream(140)
    assert not stream.includes_multiple_audio_tracks
    assert stream.is_default_audio_track
    assert stream.audio_track_name is None
    assert stream.audio_track_language_id_regionalized is None
    assert stream.durationMs is None
    assert stream.last_Modified is None
    assert stream.width is None
    assert stream.po_token is None


def test_original_track_found_by_xtags_when_name_is_not_english():
    # Localised name without the word "original": the xtags still say so.
    track = {'displayName': 'Englisch (USA)', 'id': 'en-US.4', 'audioIsDefault': False}
    stream = make_stream(251, xtags=XTAGS_ORIGINAL, audioTrack=track)
    assert stream.is_default_audio_track


@pytest.mark.parametrize('extra', [{'isDrc': True}, {'xtags': XTAGS_DRC}])
def test_is_drc(extra):
    assert make_stream(140, **extra).is_drc


@pytest.mark.parametrize('xtags', ['', None, '!!!', 'Cg', 'CggKA2RyYxIBMA'])
def test_is_not_drc(xtags):
    # Malformed xtags, and drc=0, are not DRC.
    assert not make_stream(140, xtags=xtags).is_drc


def test_video_width_and_height():
    stream = make_stream(134, width=640, height=360)
    assert (stream.width, stream.height) == (640, 360)


# interrupt_checker


@pytest.fixture
def fresh_stream():
    stream = make_stream(140)
    stream._filesize = 6
    return stream


def test_download_interrupted_leaves_no_file(fresh_stream, tmp_path):
    complete = mock.Mock()
    fresh_stream._monostate.on_complete = complete
    checks = iter([False, False, True])  # not at the start, not at chunk 1
    with mock.patch(
        'pytube.streams.request.stream', return_value=iter([b'abc', b'def'])
    ):
        saved = fresh_stream.download(
            output_path=str(tmp_path), filename='a.mp4',
            interrupt_checker=lambda: next(checks),
        )
    assert saved is None
    assert list(tmp_path.iterdir()) == []
    complete.assert_not_called()


@pytest.mark.skipif(
    os.name == 'nt', reason="Windows can't replace a file that is open"
)
def test_download_interrupted_keeps_a_file_another_download_put_in_place(
    fresh_stream, tmp_path
):
    target = tmp_path / 'a.mp4'
    checks = iter([False, False, True])

    def checker():
        result = next(checks)
        if result:  # another download replaces the file before this one stops
            (tmp_path / 'other').write_bytes(b'finished elsewhere')
            os.replace(tmp_path / 'other', target)
        return result

    with mock.patch(
        'pytube.streams.request.stream', return_value=iter([b'abc', b'def'])
    ):
        saved = fresh_stream.download(
            output_path=str(tmp_path), filename='a.mp4', interrupt_checker=checker,
        )
    assert saved is None
    assert target.read_bytes() == b'finished elsewhere'


def test_download_interrupted_atomic_leaves_no_file(fresh_stream, tmp_path):
    (tmp_path / 'a.mp4').write_bytes(b'old')
    checks = iter([False, False, True])
    with mock.patch(
        'pytube.streams.request.stream', return_value=iter([b'abc', b'def'])
    ):
        saved = fresh_stream.download(
            output_path=str(tmp_path), filename='a.mp4', skip_existing=False,
            atomic=True, interrupt_checker=lambda: next(checks),
        )
    assert saved is None
    # The old file is untouched, and no .part is left.
    assert [p.name for p in tmp_path.iterdir()] == ['a.mp4']
    assert (tmp_path / 'a.mp4').read_bytes() == b'old'


def test_download_interrupted_before_start_keeps_existing_file(fresh_stream, tmp_path):
    (tmp_path / 'a.mp4').write_bytes(b'old')
    with mock.patch('pytube.streams.request.stream') as stream:
        saved = fresh_stream.download(
            output_path=str(tmp_path), filename='a.mp4', skip_existing=False,
            interrupt_checker=lambda: True,
        )
    assert saved is None
    stream.assert_not_called()
    assert (tmp_path / 'a.mp4').read_bytes() == b'old'


def test_download_interrupt_checker_false_downloads(fresh_stream, tmp_path):
    complete = mock.Mock()
    fresh_stream._monostate.on_complete = complete
    with mock.patch(
        'pytube.streams.request.stream', return_value=iter([b'abc', b'def'])
    ) as stream:
        saved = fresh_stream.download(
            output_path=str(tmp_path), filename='a.mp4',
            interrupt_checker=lambda: False,
        )
    assert (tmp_path / 'a.mp4').read_bytes() == b'abcdef'
    assert saved == str(tmp_path / 'a.mp4')
    complete.assert_called_once()
    # A smaller range, so the checker is asked more often than every 9 MiB.
    assert stream.call_args.kwargs['range_size'] == 1024 * 1024


def test_download_interrupted_during_seq_stream_fallback(fresh_stream, tmp_path):
    def not_found(*args, **kwargs):
        raise HTTPError('', 404, 'Not Found', None, None)
        yield  # makes this a generator, as request.stream is

    checks = iter([False, True])
    with mock.patch('pytube.streams.request.stream', side_effect=not_found), \
            mock.patch('pytube.streams.request.seq_stream', return_value=iter([b'abc'])):
        saved = fresh_stream.download(
            output_path=str(tmp_path), filename='a.mp4',
            interrupt_checker=lambda: next(checks),
        )
    assert saved is None
    assert list(tmp_path.iterdir()) == []


# iter_chunks


def test_iter_chunks_yields_bytes_and_reports_progress(fresh_stream):
    progress = mock.Mock()
    complete = mock.Mock()
    fresh_stream._monostate.on_progress = progress
    fresh_stream._monostate.on_complete = complete
    with mock.patch(
        'pytube.streams.request.stream', return_value=iter([b'abc', b'def'])
    ) as stream:
        chunks = list(fresh_stream.iter_chunks(chunk_size=3))
    assert chunks == [b'abc', b'def']
    assert stream.call_args.kwargs['range_size'] == 3
    assert progress.call_args_list == [
        mock.call(fresh_stream, b'abc', 3), mock.call(fresh_stream, b'def', 0),
    ]
    complete.assert_called_once_with(fresh_stream, None)


def test_iter_chunks_does_not_change_the_default_range_size(fresh_stream):
    before = request.default_range_size
    with mock.patch('pytube.streams.request.stream', return_value=iter([b'abc'])):
        list(fresh_stream.iter_chunks(chunk_size=3))
    assert request.default_range_size == before


def test_iter_chunks_is_lazy_and_does_not_complete_if_abandoned(fresh_stream):
    complete = mock.Mock()
    fresh_stream._monostate.on_complete = complete
    with mock.patch(
        'pytube.streams.request.stream', return_value=iter([b'abc', b'def'])
    ):
        chunks = fresh_stream.iter_chunks()
        assert next(chunks) == b'abc'
        chunks.close()
    complete.assert_not_called()


@pytest.mark.parametrize('size', [0, -1])
def test_iter_chunks_rejects_bad_chunk_size(fresh_stream, size):
    with pytest.raises(ValueError, match='chunk_size'):
        next(fresh_stream.iter_chunks(chunk_size=size))


def _not_found(*args, **kwargs):
    # request.stream is a generator, so the 404 is raised by next(), not by
    # calling it.
    raise HTTPError('', 404, 'Not Found', None, None)
    yield


def test_iter_chunks_falls_back_to_seq_stream_on_404(fresh_stream):
    with mock.patch('pytube.streams.request.stream', side_effect=_not_found), \
            mock.patch(
                'pytube.streams.request.seq_stream', return_value=iter([b'abc', b'def'])
            ) as seq:
        assert b''.join(fresh_stream.iter_chunks(chunk_size=3)) == b'abcdef'
    # The fallback keeps to the chunk size asked for.
    assert seq.call_args.kwargs['range_size'] == 3


def test_stream_to_buffer_writes_a_chunk_before_reporting_it(fresh_stream):
    buffer = io.BytesIO()
    seen = []
    fresh_stream._monostate.on_progress = (
        lambda stream, chunk, remaining: seen.append((buffer.getvalue(), remaining))
    )
    with mock.patch(
        'pytube.streams.request.stream', return_value=iter([b'abc', b'def'])
    ):
        fresh_stream.stream_to_buffer(buffer)
    assert seen == [(b'abc', 3), (b'abcdef', 0)]


def test_stream_to_buffer_falls_back_to_seq_stream_on_404(fresh_stream):
    buffer = io.BytesIO(b'kept:')
    buffer.seek(0, io.SEEK_END)
    with mock.patch('pytube.streams.request.stream', side_effect=_not_found), \
            mock.patch(
                'pytube.streams.request.seq_stream', return_value=iter([b'abc', b'def'])
            ):
        fresh_stream.stream_to_buffer(buffer)
    assert buffer.getvalue() == b'kept:abcdef'


def test_iter_chunks_raises_404_after_chunks_went_out(fresh_stream):
    # Sequence streams start over, which would repeat the chunks given.
    def partial_then_404(*args, **kwargs):
        yield b'abc'
        raise HTTPError('', 404, 'Not Found', None, None)

    with mock.patch('pytube.streams.request.stream', side_effect=partial_then_404), \
            mock.patch('pytube.streams.request.seq_stream') as seq:
        chunks = fresh_stream.iter_chunks()
        assert next(chunks) == b'abc'
        with pytest.raises(HTTPError):
            next(chunks)
    seq.assert_not_called()


def test_iter_chunks_raises_other_http_errors(fresh_stream):
    def forbidden(*args, **kwargs):
        raise HTTPError('', 403, 'Forbidden', None, None)
        yield

    with mock.patch('pytube.streams.request.stream', side_effect=forbidden):
        with pytest.raises(HTTPError):
            list(fresh_stream.iter_chunks())


def test_on_progress_for_chunks_calls_callback(fresh_stream):
    progress = mock.Mock()
    fresh_stream._monostate.on_progress = progress
    fresh_stream.on_progress_for_chunks(b'x', 5)
    progress.assert_called_once_with(fresh_stream, b'x', 5)
    fresh_stream._monostate.on_progress = None
    fresh_stream.on_progress_for_chunks(b'x', 5)  # no callback: no error


@pytest.mark.skipif(os.name != "posix", reason="POSIX file modes")
def test_atomic_download_file_modes(cipher_signature, tmp_path):
    stream = cipher_signature.streams[0]
    stream._filesize = 3
    old = os.umask(0o022)
    try:
        with mock.patch("pytube.streams.request.stream", return_value=iter([b"abc"])):
            new = stream.download(str(tmp_path), "new.mp4", atomic=True)
        assert os.stat(new).st_mode & 0o777 == 0o644

        kept = tmp_path / "kept.mp4"
        kept.write_bytes(b"x")
        kept.chmod(0o600)
        with mock.patch("pytube.streams.request.stream", return_value=iter([b"abc"])):
            stream.download(str(tmp_path), "kept.mp4", atomic=True, skip_existing=False)
        assert kept.stat().st_mode & 0o777 == 0o600
    finally:
        os.umask(old)


@pytest.mark.skipif(os.name != "posix", reason="POSIX file modes")
def test_atomic_download_is_private_until_whole(cipher_signature, tmp_path):
    stream = cipher_signature.streams[0]
    stream._filesize = 3
    modes = []

    def chunks(*args, **kwargs):
        part, = tmp_path.glob(".pytube-*.part")
        modes.append(part.stat().st_mode & 0o777)
        yield b"abc"

    old = os.umask(0o022)
    try:
        with mock.patch("pytube.streams.request.stream", side_effect=chunks), \
                mock.patch("pytube.streams.os.umask") as umask:
            saved = stream.download(str(tmp_path), "new.mp4", atomic=True)
    finally:
        os.umask(old)
    umask.assert_not_called()
    assert modes == [0o600]
    assert os.stat(saved).st_mode & 0o777 == 0o644
    assert [p.name for p in tmp_path.iterdir()] == ["new.mp4"]


@pytest.mark.parametrize("atomic", [False, True])
def test_an_unconfirmed_download_leaves_nothing_at_the_destination(
    cipher_signature, tmp_path, atomic
):
    stream = cipher_signature.streams[0]
    stream._filesize = 10

    def chunks(*args, **kwargs):
        yield b"abc"
        raise exceptions.UnconfirmedDownload("cut")

    completed = mock.Mock()
    stream._monostate.on_complete = completed
    with mock.patch("pytube.streams.request.stream", side_effect=chunks):
        with pytest.raises(exceptions.UnconfirmedDownload):
            stream.download(str(tmp_path), "a.mp4", atomic=atomic)
    assert list(tmp_path.iterdir()) == []
    completed.assert_not_called()


@pytest.mark.parametrize("atomic", [False, True])
@pytest.mark.parametrize("error", [
    OSError("disk"), MaxRetriesExceeded(), KeyboardInterrupt(),
    HTTPError("", 403, "Forbidden", None, None),
])
@pytest.mark.parametrize("had_a_file", [False, True])
def test_a_failed_download_leaves_no_broken_file(
    cipher_signature, tmp_path, atomic, error, had_a_file
):
    stream = cipher_signature.streams[0]
    stream._filesize = 10
    target = tmp_path / "a.mp4"
    if had_a_file:
        target.write_bytes(b"an earlier file")

    def chunks(*args, **kwargs):
        yield b"abc"
        raise error

    with mock.patch("pytube.streams.request.stream", side_effect=chunks):
        with pytest.raises(type(error)):
            stream.download(str(tmp_path), "a.mp4", atomic=atomic)
    assert list(tmp_path.iterdir()) == ([target] if had_a_file else [])
    if had_a_file:
        assert target.read_bytes() == b"an earlier file"


def test_a_download_that_ends_short_is_an_error(cipher_signature, tmp_path):
    stream = cipher_signature.streams[0]
    stream._filesize = 10
    with mock.patch(
        "pytube.streams.request.stream", return_value=iter([b"abc"])
    ), pytest.raises(OSError, match="incomplete download"):
        stream.download(str(tmp_path), "a.mp4")
    assert list(tmp_path.iterdir()) == []


@pytest.mark.skipif(os.name != "posix", reason="POSIX links and modes")
def test_download_writes_through_a_link_and_not_over_a_read_only_file(
    cipher_signature, tmp_path
):
    stream = cipher_signature.streams[0]
    stream._filesize = 3
    real, link = tmp_path / "real.mp4", tmp_path / "link.mp4"
    real.write_bytes(b"x")
    link.symlink_to(real)
    with mock.patch("pytube.streams.request.stream", return_value=iter([b"abc"])):
        stream.download(str(tmp_path), "link.mp4", skip_existing=False)
    assert link.is_symlink()
    assert real.read_bytes() == b"abc"

    real.chmod(0o400)
    with mock.patch("pytube.streams.request.stream") as chunks:
        with pytest.raises(PermissionError):
            stream.download(str(tmp_path), "real.mp4", skip_existing=False)
    chunks.assert_not_called()
    assert real.read_bytes() == b"abc"


@pytest.mark.skipif(not hasattr(os, "mkfifo"), reason="needs named pipes")
def test_download_into_a_pipe_leaves_it_a_pipe(cipher_signature, tmp_path):
    stream = cipher_signature.streams[0]
    stream._filesize = 3
    pipe = tmp_path / "pipe"
    os.mkfifo(pipe)
    received = []
    reader = threading.Thread(target=lambda: received.append(pipe.read_bytes()))
    reader.start()
    with mock.patch("pytube.streams.request.stream", return_value=iter([b"abc"])):
        stream.download(str(tmp_path), "pipe")
    reader.join(timeout=10)
    assert received == [b"abc"]
    assert pipe.is_fifo()


@pytest.mark.parametrize("itag", [779, 780, 787, 788])
def test_portrait_itags_have_a_resolution(itag):
    assert get_format_profile(itag)["resolution"] == "480p"
    assert get_format_profile(itag)["is_dash"]


@pytest.mark.skipif(os.name != "posix", reason="POSIX file modes")
def test_download_keeps_permissions_changed_while_it_ran(
    cipher_signature, tmp_path
):
    stream = cipher_signature.streams[0]
    stream._filesize = 3
    target = tmp_path / "a.mp4"
    target.write_bytes(b"an earlier file")
    target.chmod(0o644)

    def chunks(*args, **kwargs):
        target.chmod(0o600)
        yield b"abc"

    with mock.patch("pytube.streams.request.stream", side_effect=chunks):
        stream.download(str(tmp_path), "a.mp4")
    assert target.read_bytes() == b"abc"
    assert target.stat().st_mode & 0o777 == 0o600


@pytest.mark.skipif(not hasattr(os, "setxattr"), reason="Linux ACLs")
def test_download_keeps_the_acl_of_the_file_it_replaces(
    cipher_signature, tmp_path
):
    # Version 2; then (tag, permissions, id): the owner reads and writes, the
    # user 65534 is refused, and group, mask and others read.
    none = 0xFFFFFFFF
    entries = [
        (1, 6, none), (2, 0, 65534), (4, 4, none), (16, 4, none), (32, 4, none),
    ]
    acl = struct.pack("<I", 2) + b"".join(
        struct.pack("<HHI", *entry) for entry in entries
    )
    target = tmp_path / "a.mp4"
    target.write_bytes(b"an earlier file")
    try:
        os.setxattr(target, "system.posix_acl_access", acl)
    except OSError:
        pytest.skip("this filesystem has no ACLs")
    stream = cipher_signature.streams[0]
    stream._filesize = 3

    with mock.patch("pytube.streams.request.stream", return_value=iter([b"abc"])):
        stream.download(str(tmp_path), "a.mp4", skip_existing=False)

    assert target.read_bytes() == b"abc"
    assert os.getxattr(target, "system.posix_acl_access") == acl
