import json
from unittest import mock

from pytube import Channel


@mock.patch('pytube.request.get')
def test_init_with_url(request_get, channel_videos_html):
    request_get.return_value = channel_videos_html
    c = Channel('https://www.youtube.com/c/ProgrammingKnowledge/videos')
    assert c.channel_url == 'https://www.youtube.com/c/ProgrammingKnowledge'
    assert c.videos_url == f'{c.channel_url}/videos'
    assert c.playlists_url == f'{c.channel_url}/playlists'
    assert c.community_url == f'{c.channel_url}/community'
    assert c.featured_channels_url == f'{c.channel_url}/channels'
    assert c.about_url == f'{c.channel_url}/about'


@mock.patch('pytube.request.get')
def test_channel_uri(request_get, channel_videos_html):
    request_get.return_value = channel_videos_html

    c = Channel('https://www.youtube.com/c/ProgrammingKnowledge/videos')
    assert c.channel_uri == '/c/ProgrammingKnowledge'

    c = Channel('https://www.youtube.com/channel/UCs6nmQViDpUw0nuIx9c_WvA/videos')
    assert c.channel_uri == '/channel/UCs6nmQViDpUw0nuIx9c_WvA'

    c = Channel('https://www.youtube.com/@ProgrammingKnowledge/videos')
    assert c.channel_uri == '/@ProgrammingKnowledge'
    assert c.channel_url == 'https://www.youtube.com/@ProgrammingKnowledge'
    assert c.videos_url == 'https://www.youtube.com/@ProgrammingKnowledge/videos'


@mock.patch('pytube.request.get')
def test_channel_name(request_get, channel_videos_html):
    request_get.return_value = channel_videos_html

    c = Channel('https://www.youtube.com/c/ProgrammingKnowledge/videos')
    assert c.channel_name == 'ProgrammingKnowledge'


@mock.patch('pytube.request.get')
def test_channel_id(request_get, channel_videos_html):
    request_get.return_value = channel_videos_html

    c = Channel('https://www.youtube.com/c/ProgrammingKnowledge/videos')
    assert c.channel_id == 'UCs6nmQViDpUw0nuIx9c_WvA'


@mock.patch('pytube.request.get')
def test_channel_vanity_url(request_get, channel_videos_html):
    request_get.return_value = channel_videos_html

    c = Channel('https://www.youtube.com/c/ProgrammingKnowledge/videos')
    assert c.vanity_url == 'http://www.youtube.com/c/ProgrammingKnowledge'


@mock.patch('pytube.request.get')
def test_channel_video_list(request_get, channel_videos_html):
    request_get.return_value = channel_videos_html

    c = Channel('https://www.youtube.com/c/ProgrammingKnowledge/videos')
    first_ten = [
        'https://www.youtube.com/watch?v=t_xLpJo_35k',
        'https://www.youtube.com/watch?v=ccbh5YhxouQ',
        'https://www.youtube.com/watch?v=wDnFjDjxW_0',
        'https://www.youtube.com/watch?v=F3W_p_4XftA',
        'https://www.youtube.com/watch?v=_fxm0xGGEi4',
        'https://www.youtube.com/watch?v=cRbKZzcuIsg',
        'https://www.youtube.com/watch?v=sdDu3dfIuow',
        'https://www.youtube.com/watch?v=10KIbp-gJCE',
        'https://www.youtube.com/watch?v=wZIT-cRtd6s',
        'https://www.youtube.com/watch?v=KucCvEbTj0w',
    ]
    assert c.video_urls[:10] == first_ten


@mock.patch('pytube.request.get')
def test_videos_html(request_get, channel_videos_html):
    request_get.return_value = channel_videos_html

    c = Channel('https://www.youtube.com/c/ProgrammingKnowledge')
    assert c.html == channel_videos_html

# Because the Channel object subclasses the Playlist object, most of the tests
# are already taken care of by the Playlist test suite.


def _rich_item(video_id):
    return {"richItemRenderer": {"content": {
        "videoRenderer": {"videoId": video_id}}}}


def _continuation_item(token):
    return {"continuationItemRenderer": {"continuationEndpoint": {
        "continuationCommand": {"token": token}}}}


def test_extract_videos_rich_grid():
    data = {"contents": {"twoColumnBrowseResultsRenderer": {"tabs": [
        {"tabRenderer": {"content": {"sectionListRenderer": {}}}},
        {"tabRenderer": {"content": {"richGridRenderer": {"contents": [
            _rich_item("aaaaaaaaaaa"),
            _rich_item("bbbbbbbbbbb"),
            _rich_item("aaaaaaaaaaa"),
            {"richSectionRenderer": {}},
            _continuation_item("next-page"),
        ]}}}},
    ]}}}
    videos, continuation = Channel._extract_videos(json.dumps(data))
    assert videos == ["/watch?v=aaaaaaaaaaa", "/watch?v=bbbbbbbbbbb"]
    assert continuation == "next-page"


def test_extract_videos_rich_grid_continuation():
    data = {"onResponseReceivedActions": [{"appendContinuationItemsAction": {
        "continuationItems": [_rich_item("ccccccccccc")]}}]}
    videos, continuation = Channel._extract_videos(json.dumps(data))
    assert videos == ["/watch?v=ccccccccccc"]
    assert continuation is None


def test_extract_videos_grid_renderer_fallback():
    data = {"contents": {"twoColumnBrowseResultsRenderer": {"tabs": [
        {"tabRenderer": {}},
        {"tabRenderer": {"content": {"sectionListRenderer": {"contents": [
            {"itemSectionRenderer": {"contents": [{"gridRenderer": {"items": [
                {"gridVideoRenderer": {"videoId": "ddddddddddd"}},
                {"gridVideoRenderer": {"videoId": "eeeeeeeeeee"}},
                _continuation_item("grid-next"),
            ]}}]}},
        ]}}}},
    ]}}}
    videos, continuation = Channel._extract_videos(json.dumps(data))
    assert videos == ["/watch?v=ddddddddddd", "/watch?v=eeeeeeeeeee"]
    assert continuation == "grid-next"


def test_extract_videos_rich_grid_prefers_selected_tab():
    data = {"contents": {"twoColumnBrowseResultsRenderer": {"tabs": [
        {"tabRenderer": {"content": {"richGridRenderer": {"contents": [
            _rich_item("hhhhhhhhhhh"),
        ]}}}},
        {"tabRenderer": {"selected": True, "content": {"richGridRenderer": {
            "contents": [_rich_item("vvvvvvvvvvv")]}}}},
    ]}}}
    videos, _ = Channel._extract_videos(json.dumps(data))
    assert videos == ["/watch?v=vvvvvvvvvvv"]


def test_extract_videos_selected_legacy_tab_beats_other_rich_grid():
    data = {"contents": {"twoColumnBrowseResultsRenderer": {"tabs": [
        {"tabRenderer": {"content": {"richGridRenderer": {"contents": [
            _rich_item("hhhhhhhhhhh"),
        ]}}}},
        {"tabRenderer": {"selected": True, "content": {"sectionListRenderer": {
            "contents": [{"itemSectionRenderer": {"contents": [{"gridRenderer": {
                "items": [{"gridVideoRenderer": {"videoId": "lllllllllll"}}],
            }}]}}],
        }}}},
    ]}}}
    videos, _ = Channel._extract_videos(json.dumps(data))
    assert videos == ["/watch?v=lllllllllll"]


def test_extract_videos_unselected_legacy_tab_beats_other_rich_grid():
    data = {"contents": {"twoColumnBrowseResultsRenderer": {"tabs": [
        {"tabRenderer": {"content": {"richGridRenderer": {"contents": []}}}},
        {"tabRenderer": {"content": {"sectionListRenderer": {
            "contents": [{"itemSectionRenderer": {"contents": [{"gridRenderer": {
                "items": [{"gridVideoRenderer": {"videoId": "lllllllllll"}}],
            }}]}}],
        }}}},
    ]}}}
    videos, _ = Channel._extract_videos(json.dumps(data))
    assert videos == ["/watch?v=lllllllllll"]


def _lockup_rich_item(content_id, content_type="LOCKUP_CONTENT_TYPE_VIDEO"):
    return {"richItemRenderer": {"content": {"lockupViewModel": {
        "contentId": content_id,
        "contentType": content_type,
    }}}}


def test_extract_videos_rich_grid_lockup_view_model():
    data = {"contents": {"twoColumnBrowseResultsRenderer": {"tabs": [
        {"tabRenderer": {"selected": True, "content": {"richGridRenderer": {
            "contents": [
                _lockup_rich_item("aaaaaaaaaaa"),
                _lockup_rich_item("bbbbbbbbbbb"),
                _lockup_rich_item("aaaaaaaaaaa"),
                _lockup_rich_item("PL123456789", "LOCKUP_CONTENT_TYPE_PLAYLIST"),
                _continuation_item("next-page"),
            ],
        }}}},
    ]}}}
    videos, continuation = Channel._extract_videos(json.dumps(data))
    assert videos == ["/watch?v=aaaaaaaaaaa", "/watch?v=bbbbbbbbbbb"]
    assert continuation == "next-page"


def test_extract_videos_rich_grid_mixed_video_and_lockup():
    data = {"onResponseReceivedActions": [{"appendContinuationItemsAction": {
        "continuationItems": [
            _rich_item("ccccccccccc"),
            _lockup_rich_item("ddddddddddd"),
        ]}}]}
    videos, continuation = Channel._extract_videos(json.dumps(data))
    assert videos == ["/watch?v=ccccccccccc", "/watch?v=ddddddddddd"]
    assert continuation is None
