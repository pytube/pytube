from unittest import mock

import pytest

from pytube import Channel, Playlist, Search, YouTube
from pytube.contrib.search import Filter


def _video(video_id, title="A video"):
    return {"videoRenderer": {
        "videoId": video_id,
        "title": {"runs": [{"text": title}]},
        "ownerText": {"runs": [{
            "text": "Owner",
            "navigationEndpoint": {"commandMetadata": {
                "webCommandMetadata": {"url": "/@owner"}}},
        }]},
        "viewCountText": {"simpleText": "1,234 views"},
        "lengthText": {"simpleText": "4:20"},
    }}


def _lockup(content_id, content_type):
    return {"lockupViewModel": {"contentId": content_id, "contentType": content_type}}


def _results(items, continuation=None, **extra):
    sections = [{"itemSectionRenderer": {"contents": items}}]
    if continuation:
        sections.append({"continuationItemRenderer": {"continuationEndpoint": {
            "continuationCommand": {"token": continuation}}}})
    return {
        "contents": {"twoColumnSearchResultsRenderer": {"primaryContents": {
            "sectionListRenderer": {"contents": sections}}}},
        **extra,
    }


@mock.patch("pytube.innertube.InnerTube.search")
def test_results_skip_non_video_renderers(innertube_search, caplog):
    innertube_search.return_value = _results([
        {"showingResultsForRenderer": {}},
        _video("aaaaaaaaaaa", "First"),
        {"movieRenderer": {"videoId": "movie"}},
        {"gridShelfViewModel": {}},
        {"adSlotRenderer": {}},
        {"reelShelfRenderer": {}},
        _lockup("PLabc", "LOCKUP_CONTENT_TYPE_PLAYLIST"),
        _lockup("PLcourse", "LOCKUP_CONTENT_TYPE_COURSE"),
        _lockup("bbbbbbbbbbb", "LOCKUP_CONTENT_TYPE_VIDEO"),
        _video("ccccccccccc", "Second"),
    ], continuation="next")
    search = Search("query")
    results = search.results
    assert [video.video_id for video in results] == [
        "aaaaaaaaaaa", "bbbbbbbbbbb", "ccccccccccc"
    ]
    assert results[0].title == "First"
    assert "Unexpected renderer" not in caplog.text


@mock.patch("pytube.innertube.InnerTube.search")
def test_unknown_renderer_is_logged_and_skipped(innertube_search, caplog):
    innertube_search.return_value = _results([
        {"somethingNewRenderer": {}},
        _video("aaaaaaaaaaa"),
    ])
    assert [video.video_id for video in Search("query").results] == ["aaaaaaaaaaa"]
    assert "Unexpected renderer" in caplog.text


@mock.patch("pytube.innertube.InnerTube.search")
def test_completion_suggestions(innertube_search):
    innertube_search.return_value = _results(
        [_video("aaaaaaaaaaa")], refinements=["query one", "query two"]
    )
    assert Search("query").completion_suggestions == ["query one", "query two"]


@mock.patch("pytube.innertube.InnerTube.search")
def test_completion_suggestions_missing(innertube_search):
    innertube_search.return_value = _results([_video("aaaaaaaaaaa")])
    assert Search("query").completion_suggestions == []


@mock.patch("pytube.innertube.InnerTube.search")
def test_search_forwards_params(innertube_search):
    innertube_search.return_value = _results([_video("aaaaaaaaaaa")])
    search = Search("query", params="EgIQAQ==")
    assert [v.video_id for v in search.results] == ["aaaaaaaaaaa"]
    innertube_search.assert_called_once_with("query", None, "EgIQAQ==")


@mock.patch("pytube.innertube.InnerTube.search")
def test_search_playlists(innertube_search):
    innertube_search.return_value = _results([
        _lockup("PL111", "LOCKUP_CONTENT_TYPE_PLAYLIST"),
        _lockup("PL222", "LOCKUP_CONTENT_TYPE_COURSE"),
        _lockup("PL111", "LOCKUP_CONTENT_TYPE_PLAYLIST"),
        _lockup("aaaaaaaaaaa", "LOCKUP_CONTENT_TYPE_VIDEO"),
        {"playlistRenderer": {"playlistId": "PL333"}},
    ])
    search = Search("python tutorial")
    first = search.playlists
    second = search.playlists
    assert first is second
    assert [p.playlist_id for p in first] == ["PL111", "PL222", "PL333"]
    innertube_search.assert_called_once_with("python tutorial", None, "EgIQAw==")


@mock.patch("pytube.innertube.InnerTube.search")
def test_search_channels(innertube_search):
    innertube_search.return_value = _results([
        {"channelRenderer": {"channelId": "UC111"}},
        {"channelRenderer": {"channelId": "UC111"}},
        {"channelRenderer": {"channelId": "UC222"}},
        _video("aaaaaaaaaaa"),
    ])
    search = Search("python tutorial")
    first = search.channels
    second = search.channels
    assert first is second
    assert [c.channel_url for c in first] == [
        "https://www.youtube.com/channel/UC111",
        "https://www.youtube.com/channel/UC222",
    ]
    innertube_search.assert_called_once_with("python tutorial", None, "EgIQAg==")


# Filter


# Encoded by YouTube's own search page; each was checked against the results it
# gives (type, duration, upload date, features and view count order).
F = Filter
VIDEO = Filter.Type.VIDEO


@pytest.mark.parametrize("filters, params", [
    (Filter.create(), ""),
    (Filter.create().type(Filter.Type.VIDEO), "EgIQAQ=="),
    (Filter.create().type(Filter.Type.CHANNEL), "EgIQAg=="),
    (Filter.create().type(Filter.Type.PLAYLIST), "EgIQAw=="),
    (F.create().type(VIDEO).upload_date(F.UploadDate.TODAY), "EgQIAhAB"),
    (F.create().type(VIDEO).duration(F.Duration.UNDER_4_MINUTES), "EgQQARgB"),
    (F.create().type(VIDEO).duration(F.Duration.OVER_20_MINUTES), "EgQQARgC"),
    (Filter.create().type(Filter.Type.VIDEO).sort_by(Filter.SortBy.VIEW_COUNT), "CAMSAhAB"),
    (Filter.create().feature(Filter.Features.LIVE), "EgJAAQ=="),
    (Filter.create().feature(Filter.Features._4K), "EgJwAQ=="),
    (Filter.create().feature(Filter.Features.CREATIVE_COMMONS), "EgIwAQ=="),
    (Filter.create().feature(Filter.Features._360), "EgJ4AQ=="),
    (Filter.create().feature(Filter.Features.VR180), "EgPQAQE="),
    (Filter.create().feature(Filter.Features._3D), "EgI4AQ=="),
    (Filter.create().feature([Filter.Features.HD, Filter.Features.SUBTITLES_CC]), "EgQgASgB"),
])
def test_filter_merge(filters, params):
    assert filters.merge() == params


def test_filter_chaining_changes_the_filter_itself():
    filters = Filter.create()
    assert filters.type(Filter.Type.VIDEO) is filters
    assert filters.feature(Filter.Features.HD).merge() == "EgQQASAB"


def test_filter_feature_order_does_not_matter():
    first = Filter.create().feature([Filter.Features.HD, Filter.Features._4K])
    second = Filter.create().feature(Filter.Features._4K).feature(Filter.Features.HD)
    assert first.merge() == second.merge()


@mock.patch("pytube.innertube.InnerTube.search")
def test_search_with_filters_sends_their_params(innertube_search):
    innertube_search.return_value = _results([_video("aaaaaaaaaaa")])
    filters = Filter.create().type(Filter.Type.VIDEO)
    Search("query", filters=filters).results
    innertube_search.assert_called_once_with("query", None, "EgIQAQ==")


def test_search_takes_params_or_filters_not_both():
    with pytest.raises(ValueError):
        Search("query", params="EgIQAQ==", filters=Filter.create())


@mock.patch("pytube.innertube.InnerTube.search")
def test_continuation_does_not_resend_params(innertube_search):
    innertube_search.side_effect = [
        _results([_video("aaaaaaaaaaa")], continuation="next"),
        {"onResponseReceivedCommands": [{"appendContinuationItemsAction": {
            "continuationItems": [{"itemSectionRenderer": {"contents": [
                _video("bbbbbbbbbbb")]}}]}}]},
    ]
    search = Search("query", params="EgIQAQ==")
    search.results
    search.get_next_results()
    assert [video.video_id for video in search.results] == [
        "aaaaaaaaaaa", "bbbbbbbbbbb"]
    assert [call[0] for call in innertube_search.call_args_list] == [
        ("query", None, "EgIQAQ=="), ("query", "next", None)]


# typed results


def _short_shelf(*video_ids):
    return {"gridShelfViewModel": {"contents": [
        {"shortsLockupViewModel": {
            "entityId": f"shorts-shelf-item-{video_id}",
            "onTap": {"innertubeCommand": {"reelWatchEndpoint": {"videoId": video_id}}},
        }} for video_id in video_ids]}}


@mock.patch("pytube.innertube.InnerTube.search")
def test_results_by_type(innertube_search):
    innertube_search.return_value = _results([
        {"channelRenderer": {"channelId": "UCabc"}},
        _video("aaaaaaaaaaa"),
        _short_shelf("sssssssssss", "ttttttttttt"),
        _lockup("PLabc", "LOCKUP_CONTENT_TYPE_PLAYLIST"),
        {"reelShelfRenderer": {"items": [
            {"reelItemRenderer": {"videoId": "rrrrrrrrrrr"}}]}},
        {"playlistRenderer": {"playlistId": "PLold"}},
        _lockup("bbbbbbbbbbb", "LOCKUP_CONTENT_TYPE_VIDEO"),
    ])
    search = Search("query")
    # Videos only, as before.
    assert [v.video_id for v in search.results] == ["aaaaaaaaaaa", "bbbbbbbbbbb"]
    assert search.videos is search.results
    assert [v.video_id for v in search.shorts] == [
        "sssssssssss", "ttttttttttt", "rrrrrrrrrrr"]
    assert [p.playlist_id for p in search.playlist] == ["PLabc", "PLold"]
    assert [c.channel_uri for c in search.channel] == ["/channel/UCabc"]
    assert [type(x) for x in search.all] == [
        Channel, YouTube, YouTube, YouTube, Playlist, YouTube, Playlist, YouTube]
    assert innertube_search.call_count == 1


@mock.patch("pytube.innertube.InnerTube.search")
def test_typed_results_grow_with_the_next_page(innertube_search):
    innertube_search.side_effect = [
        _results([_video("aaaaaaaaaaa"), _short_shelf("sssssssssss")], continuation="n"),
        {"onResponseReceivedCommands": [{"appendContinuationItemsAction": {
            "continuationItems": [{"itemSectionRenderer": {"contents": [
                _short_shelf("ttttttttttt"), _video("bbbbbbbbbbb")]}}]}}]},
    ]
    search = Search("query")
    assert len(search.shorts) == 1
    search.get_next_results()
    assert [v.video_id for v in search.shorts] == ["sssssssssss", "ttttttttttt"]
    assert [x.video_id for x in search.all] == [
        "aaaaaaaaaaa", "sssssssssss", "ttttttttttt", "bbbbbbbbbbb"]


@mock.patch("pytube.innertube.InnerTube.search")
def test_search_results_use_the_given_client(innertube_search):
    innertube_search.return_value = _results([
        _video("aaaaaaaaaaa"), _short_shelf("sssssssssss"),
        _lockup("PLabc", "LOCKUP_CONTENT_TYPE_PLAYLIST"),
        _lockup("bbbbbbbbbbb", "LOCKUP_CONTENT_TYPE_VIDEO"),
        {"channelRenderer": {"channelId": "UCabc"}},
    ])
    verifier = mock.Mock()
    search = Search("query", client="ANDROID_VR", po_token_verifier=verifier)
    search.results
    assert len(search.all) == 5
    for item in search.all:
        assert item.client == "ANDROID_VR"
        assert item.po_token_verifier is verifier


@mock.patch("pytube.innertube.InnerTube.search")
def test_playlists_and_channels_use_the_given_client(innertube_search):
    innertube_search.return_value = _results([
        _lockup("PLabc", "LOCKUP_CONTENT_TYPE_PLAYLIST"),
        {"channelRenderer": {"channelId": "UCabc"}},
    ])
    verifier = mock.Mock()
    search = Search("query", client="ANDROID_VR", po_token_verifier=verifier)
    for item in search.playlists + search.channels:
        assert item.client == "ANDROID_VR"
        assert item.po_token_verifier is verifier


@mock.patch("pytube.innertube.InnerTube.search")
def test_a_first_page_without_videos_is_loaded_once(innertube_search):
    innertube_search.return_value = _results([
        _short_shelf("sssssssssss"), {"channelRenderer": {"channelId": "UCabc"}}])
    search = Search("query")
    assert search.results == []
    assert len(search.channel) == 1
    assert len(search.shorts) == 1
    assert len(search.all) == 2
    assert innertube_search.call_count == 1


@mock.patch("pytube.innertube.InnerTube.search")
def test_a_page_that_fails_to_parse_adds_nothing_when_asked_again(innertube_search):
    broken = {"onResponseReceivedCommands": [{"appendContinuationItemsAction": {
        "continuationItems": [{"itemSectionRenderer": {"contents": [
            _short_shelf("ttttttttttt"), {"videoRenderer": {}}]}}]}}]}
    fixed = {"onResponseReceivedCommands": [{"appendContinuationItemsAction": {
        "continuationItems": [{"itemSectionRenderer": {"contents": [
            _short_shelf("ttttttttttt")]}}]}}]}
    innertube_search.side_effect = [
        _results([_short_shelf("sssssssssss")], continuation="n"), broken, fixed]
    search = Search("query")
    assert len(search.shorts) == 1
    with pytest.raises(KeyError):
        search.get_next_results()
    assert len(search.shorts) == 1 and len(search.all) == 1
    search.get_next_results()
    assert [v.video_id for v in search.shorts] == ["sssssssssss", "ttttttttttt"]
    assert len(search.all) == 2


@mock.patch("pytube.contrib.search.install_proxy")
def test_search_installs_proxies(install_proxy):
    Search("query", proxies={"http": "things"})
    install_proxy.assert_called_once_with({"http": "things"})


@mock.patch("pytube.innertube.InnerTube.search")
def test_results_come_from_every_item_section(innertube_search):
    innertube_search.return_value = {"contents": {"twoColumnSearchResultsRenderer": {
        "primaryContents": {"sectionListRenderer": {"contents": [
            {"itemSectionRenderer": {"contents": [
                {"channelRenderer": {"channelId": "UCabc"}}, _video("aaaaaaaaaaa")]}},
            {"itemSectionRenderer": {"contents": [
                {"channelRenderer": {"channelId": "UCdef"}}, _video("bbbbbbbbbbb")]}},
        ]}}}}}
    search = Search("query")
    assert [c.channel_uri for c in search.channel] == [
        "/channel/UCabc", "/channel/UCdef"]
    assert [v.video_id for v in search.results] == ["aaaaaaaaaaa", "bbbbbbbbbbb"]


@mock.patch("pytube.innertube.InnerTube.search")
def test_a_page_without_results_is_an_empty_list(innertube_search):
    innertube_search.return_value = {"contents": {"twoColumnSearchResultsRenderer": {
        "primaryContents": {"sectionListRenderer": {"contents": []}}}}}
    search = Search("query")
    assert search.results is None  # as before
    assert search.videos == []


@mock.patch("pytube.innertube.InnerTube.search")
def test_fetch_and_parse_leaves_the_typed_results_alone(innertube_search):
    innertube_search.return_value = _results([_video("aaaaaaaaaaa")])
    search = Search("query")
    search.results
    search.fetch_and_parse()
    assert [v.video_id for v in search.all] == ["aaaaaaaaaaa"]


@mock.patch("pytube.innertube.InnerTube.search")
def test_results_start_on_a_later_page(innertube_search):
    empty = {"contents": {"twoColumnSearchResultsRenderer": {"primaryContents": {
        "sectionListRenderer": {"contents": [{"continuationItemRenderer": {
            "continuationEndpoint": {"continuationCommand": {"token": "n"}}}}]}}}}}
    innertube_search.side_effect = [empty, {"onResponseReceivedCommands": [{
        "appendContinuationItemsAction": {"continuationItems": [
            {"itemSectionRenderer": {"contents": [_video("aaaaaaaaaaa")]}}]}}]}]
    search = Search("query")
    assert search.results is None
    search.get_next_results()
    assert [v.video_id for v in search.results] == ["aaaaaaaaaaa"]
