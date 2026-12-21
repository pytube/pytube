from unittest import mock

from pytube import Search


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
