import json
from unittest import mock
from urllib.error import URLError

import pytest

import pytube
from pytube import YouTube
from pytube.exceptions import VideoUnavailable


@mock.patch("urllib.request.install_opener")
def test_install_proxy(opener):
    proxies = {"http": "http://www.example.com:3128/"}
    YouTube(
        "https://www.youtube.com/watch?v=9bZkp7q19f0",
        proxies=proxies,
    )
    opener.assert_called()


@mock.patch.object(YouTube, "visitor_data", new_callable=mock.PropertyMock)
@mock.patch("pytube.innertube.InnerTube.player")
def test_video_unavailable(player, visitor_data):
    player.return_value = {
        'playabilityStatus': {'status': 'ERROR', 'reason': 'Video unavailable'}
    }
    youtube = YouTube("https://www.youtube.com/watch?v=9bZkp7q19f0")
    with pytest.raises(VideoUnavailable):
        youtube.check_availability()


def test_video_keywords(cipher_signature):
    expected = [
        'Rewind', 'Rewind 2019',
        'youtube rewind 2019', '#YouTubeRewind',
        'MrBeast', 'PewDiePie', 'James Charles',
        'Shane Dawson', 'CaseyNeistat', 'RiceGum',
        'Simone Giertz', 'JennaMarbles', 'Lilly Singh',
        'emma chamberlain', 'The Try Guys', 'Fortnite',
        'Minecraft', 'Roblox', 'Marshmello',
        'Garena Free Fire', 'GTA V', 'Lachlan',
        'Anaysa', 'jeffreestar', 'Noah Schnapp',
        'Jennelle Eliana', 'T-Series', 'Azzyland',
        'LazarBeam', 'Dude Perfect', 'David Dobrik',
        'KSI', 'NikkieTutorials', 'Kurzgesagt',
        'Jelly', 'Ariana Grande', 'Billie Eilish',
        'BLACKPINK', 'Year in Review'
    ]
    assert cipher_signature.keywords == expected


def test_js_caching(cipher_signature):
    assert pytube.__js__ is not None
    assert pytube.__js_url__ is not None
    assert pytube.__js__ == cipher_signature.js
    assert pytube.__js_url__ == cipher_signature.js_url


def test_channel_id(cipher_signature):
    assert cipher_signature.channel_id == 'UCBR8-60-B28hp2BmDPdntcQ'


def test_channel_url(cipher_signature):
    assert cipher_signature.channel_url == 'https://www.youtube.com/channel/UCBR8-60-B28hp2BmDPdntcQ'  # noqa:E501


@pytest.mark.parametrize(
    ("vid_info", "expected"),
    [
        (None, None),
        ({}, None),
        ({"videoDetails": None}, None),
        ({"videoDetails": {}}, None),
        ({"videoDetails": {"lengthSeconds": None}}, None),
        ({"videoDetails": {"lengthSeconds": ""}}, None),
        ({"videoDetails": {"lengthSeconds": "0"}}, 0),
        ({"videoDetails": {"lengthSeconds": "337"}}, 337),
    ],
)
@mock.patch.object(YouTube, "visitor_data", new_callable=mock.PropertyMock)
def test_length_handles_missing_length_seconds(visitor_data, vid_info, expected):
    youtube = YouTube("https://www.youtube.com/watch?v=9bZkp7q19f0")
    with mock.patch("pytube.__main__.InnerTube") as mock_innertube:
        mock_innertube.return_value.player.return_value = vid_info
        assert youtube.length == expected


def _watch_html(player_response):
    return (
        "<html><script>var ytInitialPlayerResponse = "
        + json.dumps(player_response)
        + ";</script></html>"
    )


@pytest.mark.parametrize(
    ("vid_info", "watch_html", "expected"),
    [
        # The player response has the description: the watch page isn't read.
        ({"videoDetails": {"shortDescription": "from player"}}, None, "from player"),
        ({"videoDetails": {"shortDescription": ""}}, None, ""),
        # Missing from the player response: read it from the watch page.
        (
            {"videoDetails": {}},
            _watch_html({"videoDetails": {"shortDescription": "from page"}}),
            "from page",
        ),
        (
            {"videoDetails": {"title": "t"}},
            _watch_html({"microformat": {"playerMicroformatRenderer": {
                "description": {"simpleText": "from microformat"}}}}),
            "from microformat",
        ),
        ({"videoDetails": {"title": "t"}}, "<html>no player response</html>", None),
    ],
)
@mock.patch.object(YouTube, "visitor_data", new_callable=mock.PropertyMock)
def test_description_falls_back_to_watch_page(
    visitor_data, vid_info, watch_html, expected
):
    youtube = YouTube("https://www.youtube.com/watch?v=9bZkp7q19f0")
    youtube._vid_info = vid_info
    youtube.vid_details = {}  # nothing to fall back to after the watch page
    with mock.patch("pytube.request.get") as request_get:
        request_get.return_value = watch_html
        assert youtube.description == expected
        if watch_html is None:
            request_get.assert_not_called()


@pytest.mark.parametrize(
    "error",
    [
        URLError("down"),
        ConnectionResetError(),
        IndexError(),
        UnicodeDecodeError("utf-8", b"\xff", 0, 1, "bad"),
        RecursionError(),
        TimeoutError(),
    ],
)
@mock.patch.object(YouTube, "visitor_data", new_callable=mock.PropertyMock)
def test_description_fallback_errors_mean_no_description(visitor_data, error):
    youtube = YouTube("https://www.youtube.com/watch?v=9bZkp7q19f0")
    youtube._vid_info = {"videoDetails": {"title": "t"}}
    youtube.vid_details = {}
    with mock.patch("pytube.request.get", side_effect=error):
        assert youtube.description is None


@mock.patch.object(YouTube, "visitor_data", new_callable=mock.PropertyMock)
def test_description_fallback_ignores_unexpected_shapes(visitor_data):
    youtube = YouTube("https://www.youtube.com/watch?v=9bZkp7q19f0")
    youtube._vid_info = {"videoDetails": {"title": "t"}}
    youtube.vid_details = {}
    with mock.patch("pytube.request.get") as request_get:
        request_get.return_value = _watch_html({
            "videoDetails": {"shortDescription": None},
            "microformat": {"playerMicroformatRenderer": {"description": None}},
        })
        assert youtube.description is None


@mock.patch.object(YouTube, "visitor_data", new_callable=mock.PropertyMock)
def test_description_fallback_fetch_has_timeout(visitor_data):
    youtube = YouTube("https://www.youtube.com/watch?v=9bZkp7q19f0")
    youtube._vid_info = {"videoDetails": {"title": "t"}}
    with mock.patch("pytube.request.get") as request_get:
        request_get.return_value = _watch_html(
            {"videoDetails": {"shortDescription": "from page"}})
        assert youtube.description == "from page"
        assert request_get.call_args[1]["timeout"] == (
            pytube.__main__.DESCRIPTION_FALLBACK_TIMEOUT)
