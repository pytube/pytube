"""Tests for the metadata read from the InnerTube ``next`` endpoint.

``next-aircAruvnKk.json.gz`` is a trimmed real ``next`` response (WEB client,
2026-12). ``web-player-dQw4w9WgXcQ.json.gz`` is a trimmed real WEB player
response requested with a signatureTimestamp.
"""
import json
from unittest import mock
from urllib.error import URLError

import pytest

import pytube
from pytube import YouTube, extract, video_details
from pytube.exceptions import PytubeError

from .conftest import load_playback_file

URL = "https://www.youtube.com/watch?v=aircAruvnKk"
SIGNATURE_JS = "var x={signatureTimestamp:20802,other:1};"
TITLE = "But what is a neural network? | Deep learning chapter 1"


@pytest.fixture
def next_data():
    return load_playback_file("next-aircAruvnKk.json.gz")


@pytest.fixture
def web_player():
    return load_playback_file("web-player-dQw4w9WgXcQ.json.gz")


@pytest.fixture
def youtube():
    with mock.patch.object(
        YouTube, "visitor_data", new_callable=mock.PropertyMock
    ) as visitor_data:
        visitor_data.return_value = "visitor"
        yield YouTube(URL)


def _primary_info(next_data):
    return next_data["contents"]["twoColumnWatchNextResults"]["results"][
        "results"]["contents"][0]["videoPrimaryInfoRenderer"]


def _like_button(next_data):
    button = _primary_info(next_data)["videoActions"]["menuRenderer"][
        "topLevelButtons"][0]["segmentedLikeDislikeButtonViewModel"][
        "likeButtonViewModel"]["likeButtonViewModel"]["toggleButtonViewModel"][
        "toggleButtonViewModel"]
    return button["defaultButtonViewModel"]["buttonViewModel"]


def test_readers_on_real_next_response(next_data):
    assert video_details.title(next_data) == TITLE
    assert video_details.view_count(next_data) == 25885851
    assert video_details.description(next_data).startswith(
        "What are the neurons, why are there layers")
    assert len(video_details.contents(next_data)) == 2


def test_likes_is_the_exact_count_not_the_rounded_title(next_data):
    # The button's title says "576K"; its accessibility label has the count.
    assert _like_button(next_data)["title"] == "576K"
    assert video_details.likes(next_data) == "576069"


def test_likes_falls_back_to_a_plain_number_title(next_data):
    button = _like_button(next_data)
    del button["accessibilityText"]
    button["title"] = "1,234"
    assert video_details.likes(next_data) == "1234"
    button["title"] = "576K"
    assert video_details.likes(next_data) == ""


def test_likes_empty_when_hidden_or_layout_unknown(next_data):
    button = _like_button(next_data)
    button["accessibilityText"] = "Like this video"
    button["title"] = "Like"
    assert video_details.likes(next_data) == ""
    assert video_details.likes({}) == ""
    assert video_details.likes({"contents": None}) == ""


def test_readers_return_none_for_unknown_layout():
    assert video_details.title({}) is None
    assert video_details.view_count({}) is None
    assert video_details.description({}) is None
    assert video_details.contents({}) == []


def test_no_views_means_zero(next_data):
    _primary_info(next_data)["viewCount"]["videoViewCountRenderer"][
        "viewCount"] = {"simpleText": "No views"}
    assert video_details.view_count(next_data) == 0


def test_description_from_engagement_panel(next_data):
    secondary = next_data["contents"]["twoColumnWatchNextResults"]["results"][
        "results"]["contents"][1]["videoSecondaryInfoRenderer"]
    del secondary["attributedDescription"]
    assert video_details.description(next_data).startswith(
        "What are the neurons")


def test_description_skips_malformed_panels_and_runs(next_data):
    secondary = next_data["contents"]["twoColumnWatchNextResults"]["results"][
        "results"]["contents"][1]["videoSecondaryInfoRenderer"]
    del secondary["attributedDescription"]
    # A run with no text keeps the rest of the description.
    secondary["description"] = {"runs": [{"text": None}, {"text": "kept"}]}
    assert video_details.description(next_data) == "kept"
    del secondary["description"]
    # Panels that are null at any level are skipped, not raised on.
    next_data["engagementPanels"][:0] = [
        {"engagementPanelSectionListRenderer": None},
        {"engagementPanelSectionListRenderer": {"content": {
            "structuredDescriptionContentRenderer": None}}},
    ]
    assert video_details.description(next_data).startswith("What are the neurons")


def test_youtube_likes_vid_details_and_content(youtube, next_data):
    youtube.vid_details = next_data
    assert youtube.likes == "576069"
    assert youtube.vid_details_content() == next_data["contents"][
        "twoColumnWatchNextResults"]["results"]["results"]["contents"]


def test_vid_details_asks_the_web_client_once(youtube, next_data):
    with mock.patch(
        "pytube.innertube.InnerTube.next", return_value=next_data
    ) as call:
        assert youtube.vid_details is next_data
        assert youtube.likes == "576069"
    # Bounded, as an optional field can't hold the caller up.
    call.assert_called_once_with(
        "aircAruvnKk", timeout=pytube.__main__.DESCRIPTION_FALLBACK_TIMEOUT)


def test_replayed_heatmap_shape(youtube, next_data):
    with mock.patch.object(
        YouTube, "initial_data", new_callable=mock.PropertyMock
    ) as initial_data:
        initial_data.return_value = next_data
        heatmap = youtube.replayed_heatmap
        assert len(heatmap) == len(youtube.heatmap) == 100
    assert heatmap[0] == {
        "start_seconds": 0.0,
        "duration": 11.2,
        "norm_intensity": 0.34394974756639535,
    }


# Key moments from MARKER_TYPE_TIMESTAMPS mutations.

def _timestamps_markers(next_data):
    for mutation in next_data["frameworkUpdates"]["entityBatchUpdate"]["mutations"]:
        markers_list = mutation.get("payload", {}).get(
            "macroMarkersListEntity", {}).get("markersList", {})
        if markers_list.get("markerType") == "MARKER_TYPE_TIMESTAMPS":
            return markers_list["markers"]
    raise AssertionError("fixture has no timestamps markers")


def test_untitled_timestamp_markers_are_not_key_moments(next_data):
    # Real data: this video's MARKER_TYPE_TIMESTAMPS are quiz markers.
    assert len(_timestamps_markers(next_data)) == 10
    assert extract.key_moments(next_data, 1200) == []


def test_key_moments_from_titled_timestamp_markers(next_data):
    # Synthetic: the real quiz markers with titles added.
    markers = _timestamps_markers(next_data)
    for i, marker in enumerate(markers):
        marker["title"] = {"simpleText": f"Moment {i}"}
    del markers[3]["title"]
    moments = extract.key_moments(next_data, 1200)
    assert [m.title for m in moments][:3] == ["Moment 0", "Moment 1", "Moment 2"]
    assert len(moments) == 9  # the marker without a title is left out
    assert moments[0].start_seconds == 139
    assert moments[0].duration == 18
    assert moments[1].start_seconds == 157


def test_markers_map_key_moments_win_over_timestamp_markers(next_data):
    for marker in _timestamps_markers(next_data):
        marker["title"] = {"simpleText": "from mutation"}
    next_data["playerOverlays"] = {"playerOverlayRenderer": {
        "decoratedPlayerBarRenderer": {"decoratedPlayerBarRenderer": {
            "playerBar": {"multiMarkersPlayerBarRenderer": {"markersMap": [{
                "key": "KEY_MOMENTS",
                "value": {"markers": [{"macroMarkersListItemRenderer": {
                    "title": {"simpleText": "from map"},
                    "timeDescription": {"simpleText": "0:10"},
                }}]},
            }]}}}}}}
    assert [m.title for m in extract.key_moments(next_data, 100)] == ["from map"]


# Fallbacks to the next response.

@pytest.mark.parametrize("view_count", [None, "", "0"])
def test_views_from_next_when_player_response_has_none(
    youtube, next_data, view_count
):
    details = {} if view_count is None else {"viewCount": view_count}
    youtube._vid_info = {"videoDetails": details}
    youtube.vid_details = next_data
    assert youtube.views == 25885851


def test_views_prefers_the_player_response(youtube):
    youtube._vid_info = {"videoDetails": {"viewCount": "42"}}
    with mock.patch("pytube.innertube.InnerTube.next") as call:
        assert youtube.views == 42
    call.assert_not_called()


def test_views_zero_when_next_is_unavailable(youtube):
    youtube._vid_info = {"videoDetails": {"viewCount": "0"}}
    with mock.patch(
        "pytube.innertube.InnerTube.next", side_effect=URLError("down")
    ):
        assert youtube.views == 0


def test_title_from_next_when_player_response_lacks_it(youtube, next_data):
    youtube._vid_info = {
        "playabilityStatus": {"status": "OK"}, "videoDetails": {}}
    youtube.vid_details = next_data
    assert youtube.title == TITLE


def test_title_still_raises_when_nothing_has_it(youtube):
    youtube._vid_info = {
        "playabilityStatus": {"status": "OK"}, "videoDetails": {}}
    with mock.patch("pytube.innertube.InnerTube.next", return_value={}):
        with pytest.raises(PytubeError):
            youtube.title


def test_description_from_next_after_the_watch_page(youtube, next_data):
    youtube._vid_info = {"videoDetails": {}}
    youtube.vid_details = next_data
    with mock.patch("pytube.request.get", return_value="<html></html>"):
        assert youtube.description.startswith("What are the neurons")


# WEB player: original_title and the caption fallback.

def _patched_web_player(web_player):
    return (
        mock.patch.object(YouTube, "js", new_callable=mock.PropertyMock,
                          return_value=SIGNATURE_JS),
        mock.patch("pytube.innertube.InnerTube._call_api",
                   return_value=web_player),
    )


def test_original_title_asks_web_with_signature_timestamp(youtube, web_player):
    js, call_api = _patched_web_player(web_player)
    with js, call_api as call:
        assert youtube.original_title == (
            "Rick Astley - Never Gonna Give You Up (Official Video) (4K Remaster)")
        assert youtube.original_title  # cached: one request
    call.assert_called_once()
    _endpoint, _query, data = call.call_args[0]
    assert data["videoId"] == "aircAruvnKk"
    assert data["context"]["client"]["clientName"] == "WEB"
    assert data["context"]["client"]["visitorData"] == "visitor"
    assert data["playbackContext"]["contentPlaybackContext"][
        "signatureTimestamp"] == 20802


def test_original_title_falls_back_to_title(youtube, web_player):
    del web_player["microformat"]
    youtube._title = "translated"
    js, call_api = _patched_web_player(web_player)
    with js, call_api:
        assert youtube.original_title == "translated"


def test_captions_from_web_only_when_stream_client_has_none(youtube, web_player):
    youtube._vid_info = {"videoDetails": {}}
    js, call_api = _patched_web_player(web_player)
    with js, call_api as call:
        tracks = youtube.caption_tracks
        assert [t.code for t in tracks][:2] == ["en", "a.en"]
        assert len(tracks) == 6
        assert youtube.captions["en"].name
    call.assert_called_once()  # asked once, not once per access


def test_captions_not_asked_from_web_when_stream_client_has_them(
    youtube, web_player
):
    one_track = web_player["captions"]["playerCaptionsTracklistRenderer"][
        "captionTracks"][:1]
    youtube._vid_info = {"captions": {"playerCaptionsTracklistRenderer": {
        "captionTracks": one_track}}}
    js, call_api = _patched_web_player(web_player)
    with js, call_api as call:
        assert len(youtube.caption_tracks) == 1
    call.assert_not_called()


def test_captions_empty_when_web_fails(youtube):
    youtube._vid_info = {"videoDetails": {}}
    with mock.patch.object(
        YouTube, "js", new_callable=mock.PropertyMock, return_value=SIGNATURE_JS
    ), mock.patch(
        "pytube.innertube.InnerTube._call_api", side_effect=URLError("down")
    ):
        assert youtube.caption_tracks == []


def test_web_player_sent_without_timestamp_when_js_unavailable(
    youtube, web_player
):
    youtube._vid_info = {"videoDetails": {}}
    with mock.patch.object(
        YouTube, "js", new_callable=mock.PropertyMock,
        side_effect=URLError("down"),
    ), mock.patch(
        "pytube.innertube.InnerTube._call_api", return_value=web_player
    ) as call:
        assert len(youtube.caption_tracks) == 6
    assert "playbackContext" not in call.call_args[0][2]


def test_info():
    details = pytube.info()
    assert set(details) == {"OS", "Python", "Pytube"}
    assert details["Pytube"] == pytube.__version__
    json.dumps(details)


def test_live_viewers_are_not_views(next_data):
    _primary_info(next_data)["viewCount"]["videoViewCountRenderer"][
        "viewCount"] = {"simpleText": "1,234 watching now"}
    assert video_details.view_count(next_data) is None
