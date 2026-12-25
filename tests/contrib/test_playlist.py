import datetime
import json
from unittest import mock

import pytest

from pytube import Playlist
from pytube.contrib.playlist import _short_id
from pytube.exceptions import (
    BotDetection,
    PlaylistUnavailable,
    VideoPrivate,
    VideoUnavailable,
)


@mock.patch("pytube.request.get")
def test_title(request_get, playlist_long_html):
    request_get.return_value = playlist_long_html
    url = (
        "https://www.fakeurl.com/playlist?list=PLS1QulWo1RIaJECMeUT4LFwJ"
        "-ghgoSH6n"
    )
    pl = Playlist(url)
    pl_title = pl.title
    assert (
        pl_title
        == "Python Tutorial for Beginners (For Absolute Beginners)"
    )


@mock.patch("pytube.request.get")
def test_init_with_playlist_url(request_get):
    request_get.return_value = ""
    url = (
        "https://www.youtube.com/playlist?list=PLS1QulWo1RIaJECMeUT4LFwJ"
        "-ghgoSH6n"
    )
    playlist = Playlist(url)
    assert playlist.playlist_url == url


@mock.patch("pytube.request.get")
def test_init_with_watch_url(request_get):
    request_get.return_value = ""
    url = (
        "https://www.youtube.com/watch?v=1KeYzjILqDo&"
        "list=PLS1QulWo1RIaJECMeUT4LFwJ-ghgoSH6n&index=2&t=661s"
    )
    playlist = Playlist(url)
    assert (
        playlist.playlist_url == "https://www.youtube.com/playlist?list"
        "=PLS1QulWo1RIaJECMeUT4LFwJ-ghgoSH6n"
    )


@mock.patch("pytube.request.get")
def test_last_updated(request_get, playlist_long_html):
    expected = datetime.date(2020, 10, 8)
    request_get.return_value = playlist_long_html
    playlist = Playlist(
        "https://www.youtube.com/playlist?list"
        "=PLS1QulWo1RIaJECMeUT4LFwJ-ghgoSH6n"
    )
    assert playlist.last_updated == expected


@mock.patch("pytube.request.get")
def test_video_urls(request_get, playlist_html):
    url = "https://www.fakeurl.com/playlist?list=whatever"
    request_get.return_value = playlist_html
    playlist = Playlist(url)
    assert playlist.video_urls == [
        "https://www.youtube.com/watch?v=ujTCoH21GlA",
        "https://www.youtube.com/watch?v=45ryDIPHdGg",
        "https://www.youtube.com/watch?v=1BYu65vLKdA",
        "https://www.youtube.com/watch?v=3AQ_74xrch8",
        "https://www.youtube.com/watch?v=ddqQUz9mZaM",
        "https://www.youtube.com/watch?v=vwLT6bZrHEE",
        "https://www.youtube.com/watch?v=TQKI0KE-JYY",
        "https://www.youtube.com/watch?v=dNBvQ38MlT8",
        "https://www.youtube.com/watch?v=JHxyrMgOUWI",
        "https://www.youtube.com/watch?v=l2I8NycJMCY",
        "https://www.youtube.com/watch?v=g1Zbuk1gAfk",
        "https://www.youtube.com/watch?v=zixd-si9Q-o",
    ]
    request_get.assert_called()


@mock.patch("pytube.request.get")
def test_html(request_get, playlist_html):
    url = "https://www.fakeurl.com/playlist?list=whatever"
    request_get.return_value = playlist_html
    playlist = Playlist(url)
    assert playlist.html == playlist_html
    request_get.assert_called()


@mock.patch("pytube.request.get")
def test_repr(request_get, playlist_html):
    url = "https://www.fakeurl.com/playlist?list=whatever"
    request_get.return_value = playlist_html
    playlist = Playlist(url)
    assert (
        repr(playlist) == "["
        "'https://www.youtube.com/watch?v=ujTCoH21GlA', "
        "'https://www.youtube.com/watch?v=45ryDIPHdGg', "
        "'https://www.youtube.com/watch?v=1BYu65vLKdA', "
        "'https://www.youtube.com/watch?v=3AQ_74xrch8', "
        "'https://www.youtube.com/watch?v=ddqQUz9mZaM', "
        "'https://www.youtube.com/watch?v=vwLT6bZrHEE', "
        "'https://www.youtube.com/watch?v=TQKI0KE-JYY', "
        "'https://www.youtube.com/watch?v=dNBvQ38MlT8', "
        "'https://www.youtube.com/watch?v=JHxyrMgOUWI', "
        "'https://www.youtube.com/watch?v=l2I8NycJMCY', "
        "'https://www.youtube.com/watch?v=g1Zbuk1gAfk', "
        "'https://www.youtube.com/watch?v=zixd-si9Q-o'"
        "]"
    )
    request_get.assert_called()


@mock.patch("pytube.request.get")
def test_sequence(request_get, playlist_html):
    url = "https://www.fakeurl.com/playlist?list=whatever"
    request_get.return_value = playlist_html
    playlist = Playlist(url)
    assert playlist[0] == "https://www.youtube.com/watch?v=ujTCoH21GlA"
    assert len(playlist) == 12


@mock.patch("pytube.request.get")
@mock.patch("pytube.cli.YouTube.__init__", return_value=None)
def test_videos(youtube, request_get, playlist_html):
    url = "https://www.fakeurl.com/playlist?list=whatever"
    request_get.return_value = playlist_html
    playlist = Playlist(url)
    assert len(list(playlist.videos)) == 12
    request_get.assert_called()


@mock.patch("pytube.request.get")
@mock.patch("pytube.cli.YouTube.__init__", return_value=None)
def test_load_more(youtube, request_get, playlist_html):
    url = "https://www.fakeurl.com/playlist?list=whatever"
    request_get.side_effect = [
        playlist_html,
        '{"content_html":"", "load_more_widget_html":""}',
    ]
    playlist = Playlist(url)
    assert len(list(playlist.videos)) == 12
    request_get.assert_called()


@mock.patch("pytube.request.get")
@mock.patch("pytube.contrib.playlist.install_proxy", return_value=None)
def test_proxy(install_proxy, request_get):
    url = "https://www.fakeurl.com/playlist?list=whatever"
    request_get.return_value = ""
    Playlist(url, proxies={"http": "things"})
    install_proxy.assert_called_with({"http": "things"})


@mock.patch("pytube.request.get")
def test_trimmed(request_get, playlist_html):
    url = "https://www.fakeurl.com/playlist?list=whatever"
    request_get.return_value = playlist_html
    playlist = Playlist(url)
    trimmed = list(playlist.trimmed("1BYu65vLKdA"))
    assert trimmed == [
        "https://www.youtube.com/watch?v=ujTCoH21GlA",
        "https://www.youtube.com/watch?v=45ryDIPHdGg",
    ]
    assert request_get.call_count == 1


def _continuation_response(*video_ids, token=None):
    items = [_lockup(video_id) for video_id in video_ids]
    if token:
        items.append(_continuation_view_model(token))
    return {"onResponseReceivedActions": [{
        "appendContinuationItemsAction": {"continuationItems": items}}]}


@mock.patch("pytube.innertube.InnerTube.next", return_value={})
@mock.patch("pytube.innertube.InnerTube.browse", return_value={})
@mock.patch("pytube.request.get")
def test_playlist_failed_pagination(request_get, browse, next_, playlist_long_html):
    url = "https://www.fakeurl.com/playlist?list=whatever"
    request_get.side_effect = [
        playlist_long_html,
    ]
    playlist = Playlist(url)
    video_urls = playlist.video_urls
    assert len(video_urls) == 100
    assert request_get.call_count == 1
    assert browse.call_count == 1
    assert browse.call_args[1]["continuation"].startswith("4qmF")
    # Browsing gave nothing back, so the watch panel was asked what follows
    # the last video found.
    assert next_.call_count == 1
    assert next_.call_args[1]["playlist_id"] == "whatever"
    assert next_.call_args[1]["video_id"] == video_urls[-1].split("=")[1]


@mock.patch("pytube.innertube.InnerTube.browse")
@mock.patch("pytube.request.get")
def test_playlist_pagination(request_get, browse, playlist_long_html):
    url = "https://www.fakeurl.com/playlist?list=whatever"
    request_get.side_effect = [
        playlist_long_html
    ]
    browse.return_value = _continuation_response("BcWz41-4cDk")
    playlist = Playlist(url)
    assert len(playlist.video_urls) == 101
    assert playlist.video_urls[-1] == "https://www.youtube.com/watch?v=BcWz41-4cDk"
    assert request_get.call_count == 1
    assert browse.call_count == 1


@mock.patch("pytube.innertube.InnerTube.browse")
@mock.patch("pytube.request.get")
def test_pagination_sends_visitor_data_with_each_continuation(request_get, browse):
    request_get.return_value = _lockup_page_html(
        [_lockup("aaaaaaaaaaa"), _continuation_view_model("page-2")],
        responseContext={"visitorData": "visitor"},
    )
    browse.side_effect = [
        _continuation_response("bbbbbbbbbbb", token="page-3"),
        _continuation_response("ccccccccccc"),
    ]
    playlist = Playlist("https://www.youtube.com/playlist?list=PLabc")
    assert len(playlist.video_urls) == 3
    assert [c[1] for c in browse.call_args_list] == [
        {"continuation": "page-2", "visitor_data": "visitor"},
        {"continuation": "page-3", "visitor_data": "visitor"},
    ]


def _full_page_html(count):
    return _lockup_page_html(
        [_lockup(f"v{i:010d}") for i in range(count)],
        responseContext={"visitorData": "visitor"},
    )


def _panel(*video_ids):
    return {"contents": {"twoColumnWatchNextResults": {"playlist": {"playlist": {
        "contents": [
            {"playlistPanelVideoRenderer": {"videoId": video_id}}
            for video_id in video_ids
        ]}}}}}


@mock.patch("pytube.innertube.InnerTube.next")
@mock.patch("pytube.request.get")
def test_watch_panel_finishes_a_playlist_browsing_cut_short(request_get, next_):
    request_get.return_value = _full_page_html(100)
    # The panel lists videos around the playing one, so it repeats known ones.
    next_.side_effect = [
        _panel("v0000000098", "v0000000099", "wwwwwwwwwww", "xxxxxxxxxxx"),
        _panel("wwwwwwwwwww", "xxxxxxxxxxx", "yyyyyyyyyyy"),
        _panel("xxxxxxxxxxx", "yyyyyyyyyyy"),
    ]
    playlist = Playlist("https://www.youtube.com/playlist?list=PLabc")
    urls = list(playlist.url_generator())
    assert len(urls) == 103
    assert urls[100:] == [
        f"https://www.youtube.com/watch?v={v}"
        for v in ("wwwwwwwwwww", "xxxxxxxxxxx", "yyyyyyyyyyy")
    ]
    assert [c[1] for c in next_.call_args_list] == [
        {"video_id": "v0000000099", "playlist_id": "PLabc"},
        {"video_id": "xxxxxxxxxxx", "playlist_id": "PLabc"},
        {"video_id": "yyyyyyyyyyy", "playlist_id": "PLabc"},
    ]


@mock.patch("pytube.innertube.InnerTube.next")
@mock.patch("pytube.innertube.InnerTube.browse")
@mock.patch("pytube.request.get")
def test_watch_panel_picks_up_after_a_dropped_continuation(request_get, browse, next_):
    request_get.return_value = _lockup_page_html(
        [_lockup(f"a{i:010d}") for i in range(100)]
        + [_continuation_view_model("page-2")],
    )
    # Browsing returns the second full page without a continuation.
    browse.return_value = _continuation_response(
        *(f"b{i:010d}" for i in range(100)))
    next_.side_effect = [_panel("b0000000099", "zzzzzzzzzzz"), _panel("zzzzzzzzzzz")]
    playlist = Playlist("https://www.youtube.com/playlist?list=PLabc")
    urls = list(playlist.url_generator())
    assert len(urls) == 201
    assert urls[-1].endswith("zzzzzzzzzzz")
    assert next_.call_args_list[0][1]["video_id"] == "b0000000099"


@mock.patch("pytube.innertube.InnerTube.next")
@mock.patch("pytube.request.get")
def test_watch_panel_requests_are_capped(request_get, next_, caplog):
    request_get.return_value = _full_page_html(100)
    # A panel that never stops offering new videos.
    next_.side_effect = (_panel(f"n{i:010d}") for i in range(1000))
    playlist = Playlist("https://www.youtube.com/playlist?list=PLabc")
    assert len(list(playlist.url_generator())) == 130
    assert next_.call_count == 30
    assert "may have more videos" in caplog.text


def test_short_id_keeps_hyphens_of_the_id_without_an_endpoint():
    short = {"entityId": "shorts-shelf-item-abc-defg_hi"}
    assert _short_id(short) == "abc-defg_hi"
    assert _short_id({}) is None


@mock.patch("pytube.innertube.InnerTube.next")
@mock.patch("pytube.request.get")
def test_short_playlist_does_not_ask_the_watch_panel(request_get, next_):
    request_get.return_value = _full_page_html(99)
    assert len(Playlist("https://www.youtube.com/playlist?list=PLabc").video_urls) == 99
    next_.assert_not_called()


@mock.patch("pytube.request.get")
def test_playlist_of_shorts(request_get):
    short = {"richItemRenderer": {"content": {"shortsLockupViewModel": {
        "entityId": "shorts-shelf-item-sssssssssss",
        "onTap": {"innertubeCommand": {"reelWatchEndpoint": {
            "videoId": "sssssssssss"}}},
    }}}}
    legacy = {"richItemRenderer": {"content": {"reelItemRenderer": {
        "videoId": "rrrrrrrrrrr"}}}}
    no_endpoint = {"richItemRenderer": {"content": {"shortsLockupViewModel": {
        "entityId": "shorts-shelf-item-eeeeeeeeeee"}}}}
    request_get.return_value = _lockup_page_html(
        [{"richGridRenderer": {"contents": [short, legacy, no_endpoint]}}])
    playlist = Playlist("https://www.youtube.com/playlist?list=UUSHabc")
    assert playlist.video_urls == [
        "https://www.youtube.com/watch?v=sssssssssss",
        "https://www.youtube.com/watch?v=rrrrrrrrrrr",
        "https://www.youtube.com/watch?v=eeeeeeeeeee",
    ]


@mock.patch("pytube.request.get")
def test_thumbnail_url(request_get):
    request_get.return_value = _lockup_page_html(
        [_lockup("aaaaaaaaaaa")],
        microformat={"microformatDataRenderer": {"thumbnail": {"thumbnails": [
            {"url": "https://i.ytimg.com/small.jpg"},
            {"url": "https://i.ytimg.com/big.jpg"}]}}},
    )
    playlist = Playlist("https://www.youtube.com/playlist?list=PLabc")
    assert playlist.thumbnail_url == "https://i.ytimg.com/big.jpg"


@mock.patch("pytube.request.get")
def test_thumbnail_url_falls_back_to_the_sidebar(request_get):
    request_get.return_value = _lockup_page_html(
        [_lockup("aaaaaaaaaaa")],
        sidebar={"playlistSidebarRenderer": {"items": [
            {"playlistSidebarPrimaryInfoRenderer": {"thumbnailRenderer": {
                "playlistVideoThumbnailRenderer": {"thumbnail": {"thumbnails": [
                    {"url": "https://i.ytimg.com/side.jpg"}]}}}}}]}},
    )
    playlist = Playlist("https://www.youtube.com/playlist?list=PLabc")
    assert playlist.thumbnail_url == "https://i.ytimg.com/side.jpg"
    request_get.return_value = _lockup_page_html([_lockup("aaaaaaaaaaa")])
    assert Playlist("https://www.youtube.com/playlist?list=PLabc").thumbnail_url is None


@mock.patch("pytube.contrib.playlist.YouTube")
@mock.patch("pytube.request.get")
def test_videos_use_the_given_client(request_get, youtube):
    request_get.return_value = _lockup_page_html([_lockup("aaaaaaaaaaa")])
    verifier = mock.Mock()
    playlist = Playlist(
        "https://www.youtube.com/playlist?list=PLabc",
        client="ANDROID_VR", po_token_verifier=verifier)
    list(playlist.videos)
    youtube.assert_called_once_with(
        "https://www.youtube.com/watch?v=aaaaaaaaaaa",
        client="ANDROID_VR", po_token_verifier=verifier)


@mock.patch("pytube.request.get")
def test_trimmed_pagination(request_get, playlist_html, playlist_long_html):
    url = "https://www.fakeurl.com/playlist?list=whatever"
    request_get.side_effect = [
        playlist_long_html,
        '{"content_html":"<a '
        'href=\\"/watch?v=BcWz41-4cDk&amp;feature=plpp_video&amp;ved'
        '=CCYQxjQYACITCO33n5-pn-cCFUG3xAodLogN2yj6LA\\">}", '
        '"load_more_widget_html":""}',
        "{}",
    ]
    playlist = Playlist(url)
    assert len(list(playlist.trimmed("GTpl5yq3bvk"))) == 3
    assert request_get.call_count == 1


# TODO: Test case not clear to me
@mock.patch("pytube.request.get")
def test_trimmed_pagination_not_found(
    request_get, playlist_html, playlist_long_html
):
    url = "https://www.fakeurl.com/playlist?list=whatever"
    request_get.side_effect = [
        playlist_long_html,
        '{"content_html":"<a '
        'href=\\"/watch?v=BcWz41-4cDk&amp;feature=plpp_video&amp;ved'
        '=CCYQxjQYACITCO33n5-pn-cCFUG3xAodLogN2yj6LA\\">}", '
        '"load_more_widget_html":""}',
        "{}",
    ]
    playlist = Playlist(url) # noqa
    # assert len(list(playlist.trimmed("wont-be-found"))) == 101 # noqa
    assert True


# test case for playlist with submenus
@mock.patch("pytube.request.get")
def test_playlist_submenu(request_get, playlist_submenu_html):
    url = "https://www.fakeurl.com/playlist?list=whatever"
    request_get.side_effect = [
        playlist_submenu_html,
        '{"content_html":"<a '
        'href=\\"/watch?v=BcWz41-4cDk&amp;feature=plpp_video&amp;ved'
        '=CCYQxjQYACITCO33n5-pn-cCFUG3xAodLogN2yj6LA\\">}", '
        '"load_more_widget_html":""}',
        "{}",
    ]
    playlist = Playlist(url)
    assert len(playlist.video_urls) == 12


@mock.patch("pytube.request.get")
def test_playlist_length(request_get, playlist_long_html):
    url = 'https://www.example.com/playlist?list=whatever'
    request_get.return_value = playlist_long_html
    p = Playlist(url)
    assert p.length == 217


@mock.patch("pytube.request.get")
def test_playlist_description(request_get, playlist_long_html):
    url = 'https://www.example.com/playlist?list=whatever'
    request_get.return_value = playlist_long_html
    p = Playlist(url)
    assert p.description == (
        'Python Object Oriented - Learning Python in '
        "simple and easy steps ,python,xml,script,install, A beginner's "
        'tutorial containing complete knowledge of Python Syntax Object '
        'Oriented Language, Methods, Tuples,Learn,Python,Tutorial,Interactive,'
        'Free, Tools/Utilities,Getting the most popular pages from your Apache'
        ' logfile,Make your life easier with Virtualenvwrapper,This site now '
        'runs on Django,PythonForBeginners.com has a new owner,How to use '
        'Pillow, a fork of PIL,How to use the Python Imaging Library,Python '
        'Websites and Tutorials,How to use Envoy,Using Feedparser in Python,'
        'Subprocess and Shell Commands in Python, Exceptions Handling, '
        'Sockets, GUI, Extentions, XML Programming'
    )


@mock.patch("pytube.request.get")
def test_playlist_views(request_get, playlist_long_html):
    url = 'https://www.example.com/playlist?list=whatever'
    request_get.return_value = playlist_long_html
    p = Playlist(url)
    assert p.views == 4617130


@mock.patch("pytube.request.get")
def test_playlist_owner(request_get, playlist_long_html):
    url = 'https://www.example.com/playlist?list=whatever'
    request_get.return_value = playlist_long_html
    p = Playlist(url)
    assert p.owner == 'ProgrammingKnowledge'


@mock.patch("pytube.request.get")
def test_playlist_owner_id(request_get, playlist_long_html):
    url = 'https://www.example.com/playlist?list=whatever'
    request_get.return_value = playlist_long_html
    p = Playlist(url)
    assert p.owner_id == 'UCs6nmQViDpUw0nuIx9c_WvA'


@mock.patch("pytube.request.get")
def test_playlist_owner_url(request_get, playlist_long_html):
    url = 'https://www.example.com/playlist?list=whatever'
    request_get.return_value = playlist_long_html
    p = Playlist(url)
    assert p.owner_url == 'https://www.youtube.com/channel/UCs6nmQViDpUw0nuIx9c_WvA'


def _lockup(video_id, content_type="LOCKUP_CONTENT_TYPE_VIDEO"):
    return {"lockupViewModel": {"contentId": video_id, "contentType": content_type}}


def _continuation_view_model(token):
    return {"continuationItemViewModel": {"continuationCommand": {
        "innertubeCommand": {"continuationCommand": {"token": token}}}}}


def _lockup_page_html(items, **extra):
    """Playlist page html in YouTube's current layout (lockupViewModel items)."""
    initial_data = {
        "contents": {"twoColumnBrowseResultsRenderer": {"tabs": [{"tabRenderer": {
            "content": {"sectionListRenderer": {"contents": [
                {"itemSectionRenderer": {"contents": items}},
            ]}}}}]}},
        **extra,
    }
    return (
        '<html><script>ytcfg.set({"INNERTUBE_API_KEY": "key"});'
        "var ytInitialData = "
        + json.dumps(initial_data)
        + ";</script></html>"
    )


@mock.patch("pytube.innertube.InnerTube.browse")
@mock.patch("pytube.request.get")
def test_video_urls_lockup_layout_with_continuation(request_get, browse):
    request_get.return_value = _lockup_page_html([
        _lockup("aaaaaaaaaaa"),
        _lockup("PLxxxxxxxxx", content_type="LOCKUP_CONTENT_TYPE_PLAYLIST"),
        _lockup("bbbbbbbbbbb"),
        _continuation_view_model("next-page"),
    ])
    browse.return_value = _continuation_response("ccccccccccc", "aaaaaaaaaaa")
    playlist = Playlist("https://www.youtube.com/playlist?list=PLabc")
    assert playlist.video_urls == [
        "https://www.youtube.com/watch?v=aaaaaaaaaaa",
        "https://www.youtube.com/watch?v=bbbbbbbbbbb",
        "https://www.youtube.com/watch?v=ccccccccccc",
        "https://www.youtube.com/watch?v=aaaaaaaaaaa",
    ]
    assert browse.call_count == 1
    assert browse.call_args[1]["continuation"] == "next-page"


@mock.patch("pytube.request.get")
def test_unavailable_playlist_raises_clear_error(request_get):
    request_get.return_value = (
        "<html><script>var ytInitialData = "
        + json.dumps({"alerts": [{"alertRenderer": {
            "type": "ERROR",
            "text": {"runs": [{"text": "The playlist does not exist."}]}}}]})
        + ";</script></html>"
    )
    playlist = Playlist("https://www.youtube.com/playlist?list=PLgone")
    with pytest.raises(PlaylistUnavailable, match="does not exist"):
        playlist.title
    with pytest.raises(PlaylistUnavailable):
        playlist.length
    with pytest.raises(PlaylistUnavailable):
        list(playlist.url_generator())
    for _ in range(2):
        with pytest.raises(PlaylistUnavailable):
            list(playlist.video_urls)
        with pytest.raises(PlaylistUnavailable):
            list(playlist.videos)


@mock.patch("pytube.request.get")
def test_title_and_description_without_sidebar(request_get):
    request_get.return_value = _lockup_page_html(
        [_lockup("aaaaaaaaaaa")],
        metadata={"playlistMetadataRenderer": {
            "title": "My list", "description": "About it"}},
    )
    playlist = Playlist("https://www.youtube.com/playlist?list=PLabc")
    assert playlist.title == "My list"
    assert playlist.description == "About it"


@mock.patch("pytube.request.get")
def test_error_alert_takes_precedence_over_metadata(request_get):
    request_get.return_value = _lockup_page_html(
        [],
        alerts=[{"alertRenderer": {
            "type": "ERROR", "text": {"simpleText": "This playlist is private."}}}],
        metadata={"playlistMetadataRenderer": {"title": "Old title"}},
    )
    playlist = Playlist("https://www.youtube.com/playlist?list=PLprivate")
    with pytest.raises(PlaylistUnavailable, match="private"):
        playlist.title
    with pytest.raises(PlaylistUnavailable):
        playlist.description


def test_unreadable_continuation_is_logged(caplog):
    page = json.dumps({"onResponseReceivedActions": [{
        "appendContinuationItemsAction": {"continuationItems": [
            _lockup("aaaaaaaaaaa"),
            {"continuationItemViewModel": {"somethingNew": {}}},
        ]}}]})
    videos, continuation = Playlist._extract_videos(page)
    assert videos == ["/watch?v=aaaaaaaaaaa"]
    assert continuation is None
    assert "continuation token could not be read" in caplog.text


@mock.patch("pytube.innertube.InnerTube.player")
@mock.patch("pytube.request.get")
def test_a_video_turned_away_does_not_stop_the_iteration(request_get, player):
    # Each video asks the po_token_verifier once, when it is first used, and
    # fails with its own error without ending the loop.
    request_get.return_value = _lockup_page_html(
        [_lockup(v) for v in ("aaaaaaaaaaa", "bbbbbbbbbbb", "ccccccccccc")])
    status = {
        "aaaaaaaaaaa": {"status": "OK"},
        "bbbbbbbbbbb": {
            "status": "LOGIN_REQUIRED",
            "reason": "Sign in to confirm you\u2019re not a bot"},
        "ccccccccccc": {
            "status": "LOGIN_REQUIRED",
            "reason": "Please sign in",
            "messages": ["This is a private video. Please sign in to verify "
                         "that you may see it."]},
    }
    player.side_effect = lambda video_id: {
        "playabilityStatus": status[video_id], "streamingData": {}}
    verifier = mock.Mock(return_value=("visitor", "token"))
    playlist = Playlist(
        "https://www.youtube.com/playlist?list=PLabc",
        po_token_verifier=verifier)

    errors = []
    for reached, video in enumerate(playlist.videos):
        assert verifier.call_count == reached
        try:
            video.check_availability()
        except VideoUnavailable as e:
            errors.append(type(e))
        assert video.po_token == "token"
    assert errors == [BotDetection, VideoPrivate]
    assert verifier.call_count == 3


@mock.patch("pytube.innertube.InnerTube.next", side_effect=OSError("offline"))
@mock.patch("pytube.request.get")
def test_a_failing_watch_panel_keeps_what_was_found(request_get, next_):
    request_get.return_value = _full_page_html(100)
    playlist = Playlist("https://www.youtube.com/playlist?list=PLabc")
    assert len(list(playlist.url_generator())) == 100
    next_.assert_called_once()


@mock.patch("pytube.innertube.InnerTube.next", return_value={})
@mock.patch("pytube.request.get")
def test_a_full_page_with_a_repeat_still_asks_the_watch_panel(request_get, next_):
    request_get.return_value = _lockup_page_html(
        [_lockup(f"a{i:010d}") for i in range(99)] + [_lockup(f"a{0:010d}")])
    playlist = Playlist("https://www.youtube.com/playlist?list=PLabc")
    assert len(list(playlist.url_generator())) == 99
    next_.assert_called_once()
