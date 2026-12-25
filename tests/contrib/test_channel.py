import json
from unittest import mock

import pytest

from pytube import Channel, Playlist, YouTube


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


# title, description and the other details


@mock.patch('pytube.request.get')
def test_title_is_the_channel_name(request_get, channel_videos_html):
    request_get.return_value = channel_videos_html
    c = Channel('https://www.youtube.com/c/ProgrammingKnowledge/videos')
    assert c.title == 'ProgrammingKnowledge'
    assert c.description.startswith('')
    assert isinstance(c.description, str)


def _page_html(data):
    return (
        '<html><script>ytcfg.set({"VISITOR_DATA": "visitor"});'
        'var ytInitialData = ' + json.dumps(data) + ';</script></html>'
    )


ABOUT_PANEL = {"engagementPanelSectionListRenderer": {"content": {
    "sectionListRenderer": {"contents": [{"itemSectionRenderer": {"contents": [
        _continuation_item("about-token")]}}]}}}}


def _channel_page(tab_content=None, **extra):
    """A channel page in the current layout, on its videos tab."""
    return {
        "metadata": {"channelMetadataRenderer": {
            "title": "A channel",
            "description": "Full description",
            "externalId": "UCabc",
            "avatar": {"thumbnails": [{"url": "https://yt3/small"}, {"url": "https://yt3/big"}]},
        }},
        "header": {"pageHeaderRenderer": {"content": {"pageHeaderViewModel": {
            "metadata": {"contentMetadataViewModel": {"metadataRows": [
                {"metadataParts": [{"text": {"content": "@channel"}}]},
                {"metadataParts": [{
                    "text": {"content": "17M8K"},
                    "accessibilityLabel": "17 million subscribers, 8K videos",
                }]},
            ]}},
            "description": {"descriptionPreviewViewModel": {"rendererContext": {
                "commandContext": {"onTap": {"innertubeCommand": {
                    "showEngagementPanelEndpoint": {"engagementPanel": ABOUT_PANEL},
                }}}}}},
        }}}},
        "contents": {"twoColumnBrowseResultsRenderer": {"tabs": [
            {"tabRenderer": {"selected": True, "content": tab_content or {}}},
        ]}},
        **extra,
    }


ABOUT_RESPONSE = {"onResponseReceivedEndpoints": [{"appendContinuationItemsAction": {
    "continuationItems": [{"aboutChannelRenderer": {"metadata": {
        "aboutChannelViewModel": {
            "viewCountText": "10,151,915,841 views",
            "videoCountText": "8,059 videos",
        }}}}]}}]}


@mock.patch('pytube.innertube.InnerTube.browse', return_value=ABOUT_RESPONSE)
@mock.patch('pytube.request.get')
def test_channel_details(request_get, browse):
    request_get.return_value = _page_html(_channel_page())
    c = Channel('https://www.youtube.com/@channel')
    assert c.title == 'A channel'
    assert c.description == 'Full description'
    assert c.thumbnail_url == 'https://yt3/big'
    assert c.views == 10151915841
    assert c.length == 8059
    browse.assert_called_once_with(continuation='about-token', visitor_data='visitor')
    c.views, c.length
    assert browse.call_count == 1


@mock.patch('pytube.innertube.InnerTube.browse', side_effect=OSError('offline'))
@mock.patch('pytube.request.get')
def test_channel_details_without_the_about_panel(request_get, browse):
    request_get.return_value = _page_html(_channel_page())
    c = Channel('https://www.youtube.com/@channel')
    assert c.views is None
    # The header only has a rounded count.
    assert c.length == 8000


@mock.patch('pytube.request.get')
def test_channel_details_missing_from_the_page(request_get):
    page = _channel_page()
    del page['header'], page['metadata']['channelMetadataRenderer']['avatar']
    request_get.return_value = _page_html(page)
    c = Channel('https://www.youtube.com/@channel')
    assert (c.views, c.length, c.thumbnail_url, c.last_updated) == (None,) * 4


@mock.patch('pytube.request.get')
def test_last_updated_is_the_newest_upload_age(request_get):
    legacy = {"gridVideoRenderer": {
        "videoId": "aaaaaaaaaaa", "publishedTimeText": {"simpleText": "3 days ago"}}}
    lockup = {"richItemRenderer": {"content": {"lockupViewModel": {
        "contentId": "bbbbbbbbbbb", "contentType": "LOCKUP_CONTENT_TYPE_VIDEO",
        "metadata": {"lockupMetadataViewModel": {"metadata": {
            "contentMetadataViewModel": {"metadataRows": [{"metadataParts": [
                {"text": {"content": "1.2M views"}},
                {"text": {"content": "1d ago"}, "accessibilityLabel": "1 day ago"},
            ]}]}}}},
    }}}}
    request_get.return_value = _page_html(_channel_page(
        {"richGridRenderer": {"contents": [lockup, legacy]}}))
    assert Channel('https://www.youtube.com/@channel').last_updated == '1 day ago'
    request_get.return_value = _page_html(_channel_page(
        {"richGridRenderer": {"contents": [legacy]}}))
    assert Channel('https://www.youtube.com/@channel').last_updated == '3 days ago'


# tabs


def _tab(slug, content, others=('featured', 'videos', 'shorts', 'streams')):
    """A channel page showing the tab ``slug``, among tabs that are not."""
    def tab(name, selected):
        return {"tabRenderer": {
            "selected": selected,
            "endpoint": {"commandMetadata": {"webCommandMetadata": {
                "url": f"/@channel/{name}"}}},
            "content": content if selected else {},
        }}
    return {"contents": {"twoColumnBrowseResultsRenderer": {"tabs": [
        tab(name, name == slug) for name in others]}}}


def _short(video_id):
    return {"richItemRenderer": {"content": {"shortsLockupViewModel": {
        "entityId": f"shorts-shelf-item-{video_id}",
        "onTap": {"innertubeCommand": {"reelWatchEndpoint": {"videoId": video_id}}},
    }}}}


def _continuation_page(*items):
    return {"onResponseReceivedActions": [{"appendContinuationItemsAction": {
        "continuationItems": list(items)}}]}


CHANNEL = 'https://www.youtube.com/@channel'


@mock.patch('pytube.innertube.InnerTube.browse')
@mock.patch('pytube.request.get')
def test_shorts_follow_continuations(request_get, browse):
    request_get.return_value = _page_html(_tab('shorts', {"richGridRenderer": {
        "contents": [_short("aaaaaaaaaaa"), _short("bbbbbbbbbbb"),
                     _continuation_item("page-2")]}}))
    browse.side_effect = [
        _continuation_page(_short("ccccccccccc"), _short("aaaaaaaaaaa"),
                           _continuation_item("page-3")),
        _continuation_page(_short("ddddddddddd")),
    ]
    c = Channel(CHANNEL)
    shorts = c.shorts
    assert [s.video_id for s in shorts] == [
        "aaaaaaaaaaa", "bbbbbbbbbbb", "ccccccccccc", "ddddddddddd"]
    assert all(isinstance(s, YouTube) for s in shorts)
    request_get.assert_called_once_with(CHANNEL + '/shorts')
    assert [call[1]['continuation'] for call in browse.call_args_list] == [
        'page-2', 'page-3']
    assert all(call[1]['visitor_data'] == 'visitor' for call in browse.call_args_list)


@mock.patch('pytube.innertube.InnerTube.browse')
@mock.patch('pytube.request.get')
def test_a_tab_is_read_page_by_page_and_remembered_when_complete(request_get, browse):
    request_get.return_value = _page_html(_tab('shorts', {"richGridRenderer": {
        "contents": [_short("aaaaaaaaaaa"), _continuation_item("page-2")]}}))
    browse.side_effect = [
        _continuation_page(_short("bbbbbbbbbbb"), _continuation_item("page-3")),
        _continuation_page(_short("ccccccccccc")),
    ]
    c = Channel(CHANNEL)
    # The first Short doesn't load the rest of the tab.
    assert c.shorts[0].video_id == "aaaaaaaaaaa"
    browse.assert_not_called()
    # Reading all of it does, and then it is remembered.
    assert [s.video_id for s in c.shorts] == [
        "aaaaaaaaaaa", "bbbbbbbbbbb", "ccccccccccc"]
    assert browse.call_count == 2
    assert len(c.shorts) == 3
    assert browse.call_count == 2
    assert request_get.call_count == 2  # the first read stopped early


@mock.patch('pytube.request.get')
def test_channel_without_the_tab_has_no_items(request_get):
    # YouTube answers a missing tab with the channel's videos.
    request_get.return_value = _page_html(_tab('videos', {"richGridRenderer": {
        "contents": [_rich_item("aaaaaaaaaaa")]}}))
    c = Channel(CHANNEL)
    assert list(c.shorts) == []
    assert list(c.live) == []
    assert list(c.releases) == []
    assert list(c.playlists) == []


@mock.patch('pytube.request.get')
def test_live_streams_and_lives_alias(request_get):
    request_get.return_value = _page_html(_tab('streams', {"richGridRenderer": {
        "contents": [_lockup_rich_item("aaaaaaaaaaa"), _lockup_rich_item("bbbbbbbbbbb"),
                     _lockup_rich_item("PL123456789", "LOCKUP_CONTENT_TYPE_PLAYLIST")]}}))
    c = Channel(CHANNEL)
    assert [v.video_id for v in c.live] == ["aaaaaaaaaaa", "bbbbbbbbbbb"]
    assert [v.video_id for v in c.lives] == ["aaaaaaaaaaa", "bbbbbbbbbbb"]
    request_get.assert_called_once_with(CHANNEL + '/streams')


@mock.patch('pytube.innertube.InnerTube.browse')
@mock.patch('pytube.request.get')
def test_playlists_tab_in_grid_layout(request_get, browse):
    request_get.return_value = _page_html(_tab(
        'playlists',
        {"sectionListRenderer": {"contents": [{"itemSectionRenderer": {"contents": [
            {"gridRenderer": {"items": [
                _lockup_rich_item("PLaaaaaaaaa", "LOCKUP_CONTENT_TYPE_PLAYLIST")[
                    "richItemRenderer"]["content"],
                {"gridPlaylistRenderer": {"playlistId": "PLbbbbbbbbb"}},
                _continuation_item("more"),
            ]}}]}}]}},
        others=('featured', 'videos', 'playlists'),
    ))
    browse.return_value = _continuation_page(
        {"lockupViewModel": {"contentId": "PLccccccccc",
                             "contentType": "LOCKUP_CONTENT_TYPE_COURSE"}})
    playlists = Channel(CHANNEL).playlists
    assert [p.playlist_id for p in playlists] == [
        "PLaaaaaaaaa", "PLbbbbbbbbb", "PLccccccccc"]
    assert all(isinstance(p, Playlist) for p in playlists)
    request_get.assert_called_once_with(CHANNEL + '/playlists')


@mock.patch('pytube.request.get')
def test_releases_tab(request_get):
    request_get.return_value = _page_html(_tab(
        'releases',
        {"richGridRenderer": {"contents": [
            {"richItemRenderer": {"content": {"playlistRenderer": {
                "playlistId": "OLAK5uy_album",
                "videos": [{"childVideoRenderer": {"videoId": "aaaaaaaaaaa"}}]}}}},
        ]}},
        others=('featured', 'videos', 'releases'),
    ))
    releases = Channel(CHANNEL).releases
    assert [p.playlist_id for p in releases] == ["OLAK5uy_album"]


def _shelf(*items):
    return {"itemSectionRenderer": {"contents": [{"shelfRenderer": {"content": {
        "horizontalListRenderer": {"items": list(items)}}}}]}}


@mock.patch('pytube.request.get')
def test_home_lists_everything_featured(request_get):
    content = {"sectionListRenderer": {"contents": [
        {"itemSectionRenderer": {"contents": [
            {"channelVideoPlayerRenderer": {"videoId": "aaaaaaaaaaa"}}]}},
        _shelf(
            {"gridVideoRenderer": {"videoId": "bbbbbbbbbbb"}},
            {"lockupViewModel": {"contentId": "aaaaaaaaaaa",
                                 "contentType": "LOCKUP_CONTENT_TYPE_VIDEO"}},
        ),
        _shelf({"gridChannelRenderer": {"channelId": "UCother"}}),
        _shelf({"lockupViewModel": {"contentId": "PLxxxxxxxxx",
                                    "contentType": "LOCKUP_CONTENT_TYPE_PLAYLIST"}}),
        {"itemSectionRenderer": {"contents": [{"reelShelfRenderer": {"items": [
            {"shortsLockupViewModel": {
                "onTap": {"innertubeCommand": {"reelWatchEndpoint": {
                    "videoId": "sssssssssss"}}}}},
        ]}}]}},
    ]}}
    request_get.return_value = _page_html(_tab('featured', content))
    home = Channel(CHANNEL).home
    assert [type(x) for x in home] == [YouTube, YouTube, Channel, Playlist, YouTube]
    assert home[0].video_id == "aaaaaaaaaaa"
    assert home[1].video_id == "bbbbbbbbbbb"
    assert home[2].channel_url == 'https://www.youtube.com/channel/UCother'
    assert home[3].playlist_id == "PLxxxxxxxxx"
    assert home[4].video_id == "sssssssssss"
    request_get.assert_called_once_with(CHANNEL + '/featured')


@mock.patch('pytube.request.get')
def test_items_are_made_with_the_given_client(request_get):
    request_get.return_value = _page_html(_tab('shorts', {"richGridRenderer": {
        "contents": [_short("aaaaaaaaaaa")]}}))
    verifier = mock.Mock()
    c = Channel(CHANNEL, client='ANDROID_VR', po_token_verifier=verifier)
    short = c.shorts[0]
    assert short.client == 'ANDROID_VR'
    assert short.po_token_verifier is verifier


@mock.patch('pytube.innertube.InnerTube.next')
@mock.patch('pytube.innertube.InnerTube.browse')
@mock.patch('pytube.request.get')
def test_video_list_follows_continuations_without_the_watch_panel(
    request_get, browse, next_
):
    request_get.return_value = _page_html(_tab('videos', {"richGridRenderer": {
        "contents": [_rich_item(f"a{i:010d}") for i in range(100)]
        + [_continuation_item("page-2")]}}))
    browse.return_value = _continuation_page(
        *(_rich_item(f"b{i:010d}") for i in range(100)))
    c = Channel(CHANNEL)
    assert len(c.video_urls) == 200
    # A channel's video list has no playlist for the watch panel to list.
    next_.assert_not_called()


@mock.patch('pytube.innertube.InnerTube.browse')
@mock.patch('pytube.request.get')
def test_a_repeated_continuation_token_ends_the_tab(request_get, browse):
    request_get.return_value = _page_html(_tab('shorts', {"richGridRenderer": {
        "contents": [_short("aaaaaaaaaaa"), _continuation_item("page-2")]}}))
    browse.return_value = _continuation_page(
        _short("bbbbbbbbbbb"), _continuation_item("page-2"))
    assert [s.video_id for s in list(Channel(CHANNEL).shorts)] == [
        "aaaaaaaaaaa", "bbbbbbbbbbb"]
    assert browse.call_count == 1


@mock.patch('pytube.innertube.InnerTube.browse', return_value=ABOUT_RESPONSE)
@mock.patch('pytube.request.get')
def test_channel_details_are_asked_for_after_a_failed_page_load(request_get, browse):
    request_get.side_effect = [OSError('offline'), _page_html(_channel_page())]
    c = Channel('https://www.youtube.com/@channel')
    with pytest.raises(OSError):
        _ = c.views
    assert c.views == 10151915841


@mock.patch('pytube.request.get')
def test_home_lists_a_video_that_is_also_a_short_once(request_get):
    video = {"videoRenderer": {"videoId": "aaaaaaaaaaa"}}
    request_get.return_value = _page_html(_tab(
        'featured', {"richGridRenderer": {
            "contents": [video, _short("aaaaaaaaaaa")]}}))
    assert [v.video_id for v in Channel(CHANNEL).home] == ["aaaaaaaaaaa"]
