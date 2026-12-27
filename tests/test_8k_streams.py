"""Tests for 8K (4320p) DASH streams: listing, labelling, sorting and picking.

The formats mirror what YouTube's VISION_OS client returned in Dec 2026 for
1La4QzGeaaQ (8K 60fps AV1 HDR, itag 702) and VUa_j59LHe4 (8K 30fps AV1, itag
571): adaptive formats only, highest resolution first, no progressive ones.
Itags 402 and 272 are the 8K 60fps SDR AV1 and VP9 variants in pytube's itag
table that neither response carried.
"""
from unittest import mock

import pytest

from pytube import MergedStream, YouTube
from tests.test_innertube import (
    VISION_OS,
    WEB,
    _response,
    _unplayable,
    _web_response,
)

VIDEO_URL = 'https://www.youtube.com/watch?v=1La4QzGeaaQ'
IOS = '5'

# (itag, container, codec, height, fps)
VIDEOS = [
    (702, 'mp4', 'av01.0.17M.10.0.110.09.16.09.0', 4320, 60),
    (571, 'mp4', 'av01.0.16M.08', 4320, 30),
    (402, 'mp4', 'av01.0.17M.08', 4320, 60),
    (272, 'webm', 'vp9', 4320, 60),
    (315, 'webm', 'vp9', 2160, 60),
    (701, 'mp4', 'av01.0.13M.10.0.110.09.16.09.0', 2160, 60),
    (308, 'webm', 'vp9', 1440, 60),
    (299, 'mp4', 'avc1.64002A', 1080, 60),
    (137, 'mp4', 'avc1.640028', 1080, 30),
    (298, 'mp4', 'avc1.4D4020', 720, 60),
    (135, 'mp4', 'avc1.4D401F', 480, 30),
    (160, 'mp4', 'avc1.4D400C', 144, 30),
]
AUDIO = [(140, 'mp4', 'mp4a.40.2'), (251, 'webm', 'opus')]


def _format(itag, mime, bitrate, **extra):
    return {
        'itag': itag,
        'url': f'https://example.invalid/videoplayback?itag={itag}',
        'mimeType': mime,
        'bitrate': bitrate,
        'contentLength': str(bitrate * 100),
        **extra,
    }


def _player_response(formats):
    return {
        'playabilityStatus': {'status': 'OK'},
        'videoDetails': {'title': 'Peru 8K', 'lengthSeconds': '337'},
        'streamingData': {'adaptiveFormats': formats},
    }


@pytest.fixture
def adaptive_formats():
    return [
        _format(
            itag, f'video/{container}; codecs="{codec}"', height * 1000,
            width=height * 16 // 9, height=height, fps=fps,
        )
        for itag, container, codec, height, fps in VIDEOS
    ] + [
        _format(itag, f'audio/{container}; codecs="{codec}"', 130000)
        for itag, container, codec in AUDIO
    ]


@pytest.fixture
def eight_k(adaptive_formats):
    yt = YouTube(VIDEO_URL)
    yt._vid_info = _player_response(adaptive_formats)
    yt._vid_info_client = 'VISION_OS'
    return yt


def test_every_4320p_dash_video_is_listed_and_labelled(eight_k):
    streams = eight_k.streams.filter(is_dash=True, only_video=True)
    assert [s.itag for s in streams.filter(res='4320p')] == [702, 571, 402, 272]
    assert len(streams) == len(VIDEOS)

    by_itag = {s.itag: s for s in streams}
    hdr_60 = by_itag[702]
    assert (hdr_60.resolution, hdr_60.fps, hdr_60.mime_type) == (
        '4320p', 60, 'video/mp4'
    )
    assert hdr_60.video_codec == 'av01.0.17M.10.0.110.09.16.09.0'
    assert (by_itag[571].fps, by_itag[571].video_codec) == (30, 'av01.0.16M.08')
    assert (by_itag[272].subtype, by_itag[272].video_codec) == ('webm', 'vp9')
    assert not any(s.includes_audio_track for s in streams)


def test_order_by_resolution_ranks_4320p_above_every_other(eight_k):
    streams = eight_k.streams.filter(is_dash=True, only_video=True)
    heights = [int(s.resolution[:-1]) for s in streams.order_by('resolution')]
    assert heights == sorted(heights)
    assert heights[-1] == 4320
    assert streams.order_by('resolution').desc().first().resolution == '4320p'


def test_highest_resolution_merges_the_best_8k_video(eight_k):
    stream = eight_k.streams.get_highest_resolution()
    assert isinstance(stream, MergedStream)
    assert stream.resolution == '4320p'
    # mp4 at the highest frame rate, not the 30fps or the webm 4320p
    assert (stream.video_stream.subtype, stream.video_stream.fps) == ('mp4', 60)
    assert stream.audio_stream.itag == 140
    assert eight_k.streams.get_by_resolution('4320p').resolution == '4320p'


def test_av1_hdr_8k_is_flagged_hdr(eight_k):
    hdr = {s.itag: s.is_hdr for s in eight_k.streams.filter(res='4320p')}
    assert hdr == {702: True, 571: False, 402: False, 272: False}


# End to end. Which client YouTube serves 8K stream urls to, as seen live in
# Dec 2026: VISION_OS does. IOS tops out at 2160p and gives server ABR formats
# with no url. WEB is told to reload the page, as is any other client.


def _youtube_server(adaptive_formats):
    full = _player_response(adaptive_formats)
    ios = _player_response([
        {k: v for k, v in f.items() if k != 'url'}
        for f in adaptive_formats if f.get('height', 0) <= 2160
    ])
    ios['streamingData']['serverAbrStreamingUrl'] = 'https://example.invalid/sabr'
    bodies = {WEB: _web_response(), VISION_OS: full, IOS: ios}

    def respond(url, method, headers=None, data=None, **kwargs):
        client = headers.get('X-Youtube-Client-Name')
        return _response(
            bodies.get(client, _unplayable('The page needs to be reloaded.'))
        )

    return respond


@mock.patch('pytube.request.get')
@mock.patch('pytube.innertube.request._execute_request')
def test_default_client_returns_8k_streams_with_urls(
    execute, get, adaptive_formats
):
    execute.side_effect = _youtube_server(adaptive_formats)

    streams = YouTube(VIDEO_URL).streams.filter(is_dash=True, only_video=True)

    assert [s.itag for s in streams.filter(res='4320p')] == [702, 571, 402, 272]
    assert all(s.url.startswith('https://') for s in streams)
