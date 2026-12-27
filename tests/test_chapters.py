"""Unit tests for chapters and key moments extraction."""
from unittest import mock

from pytube import Chapter, ChapterThumbnail, KeyMoment, YouTube, extract
from pytube.__main__ import DESCRIPTION_FALLBACK_TIMEOUT
from pytube.exceptions import RegexMatchError


def _markers_initial_data(markers_map):
    return {
        "playerOverlays": {
            "playerOverlayRenderer": {
                "decoratedPlayerBarRenderer": {
                    "decoratedPlayerBarRenderer": {
                        "playerBar": {
                            "multiMarkersPlayerBarRenderer": {
                                "markersMap": markers_map
                            }
                        }
                    }
                }
            }
        }
    }


def _chapter_item(title, start_ms, thumbs=None):
    renderer = {
        "title": {"simpleText": title},
        "timeRangeStartMillis": start_ms,
    }
    if thumbs is not None:
        renderer["thumbnail"] = {"thumbnails": thumbs}
    return {"chapterRenderer": renderer}


def test_extract_chapters_from_description_chapters():
    data = _markers_initial_data([
        {"key": "OTHER_MARKERS", "value": {"markers": []}},
        {
            "key": "DESCRIPTION_CHAPTERS",
            "value": {
                "chapters": [
                    _chapter_item(
                        "Intro",
                        0,
                        [{"width": 168, "height": 94, "url": "https://img/1.jpg"}],
                    ),
                    _chapter_item("Main topic", 67_000),
                    _chapter_item("Wrap up", 180_000),
                ]
            },
        },
    ])
    chapters = extract.chapters(data, length_seconds=240)
    assert len(chapters) == 3
    assert isinstance(chapters[0], Chapter)
    assert chapters[0].title == "Intro"
    assert chapters[0].start_seconds == 0
    assert chapters[0].start_label == "0:00:00"
    assert chapters[0].duration == 67
    assert chapters[0].thumbnails == [
        ChapterThumbnail(width=168, height=94, url="https://img/1.jpg")
    ]
    assert repr(chapters[0]) == "<Chapter: Intro | 0:00:00>"

    assert chapters[1].title == "Main topic"
    assert chapters[1].start_seconds == 67
    assert chapters[1].start_label == "0:01:07"
    assert chapters[1].duration == 113

    assert chapters[2].title == "Wrap up"
    assert chapters[2].start_seconds == 180
    assert chapters[2].duration == 60


def test_extract_chapters_prefers_description_over_auto():
    data = _markers_initial_data([
        {
            "key": "AUTO_CHAPTERS",
            "value": {"chapters": [_chapter_item("Auto", 0)]},
        },
        {
            "key": "DESCRIPTION_CHAPTERS",
            "value": {"chapters": [_chapter_item("Author", 0)]},
        },
    ])
    chapters = extract.chapters(data)
    assert [c.title for c in chapters] == ["Author"]


def test_extract_chapters_engagement_panel_fallback():
    data = {
        "engagementPanels": [
            {
                "engagementPanelSectionListRenderer": {
                    "panelIdentifier": "engagement-panel-macro-markers-description-chapters",
                    "content": {
                        "macroMarkersListRenderer": {
                            "contents": [
                                {
                                    "macroMarkersListItemRenderer": {
                                        "title": {"runs": [{"text": "Start"}]},
                                        "timeDescription": {"simpleText": "0:00"},
                                        "thumbnail": {
                                            "thumbnails": [
                                                {
                                                    "width": 120,
                                                    "height": 68,
                                                    "url": "https://img/a.jpg",
                                                }
                                            ]
                                        },
                                    }
                                },
                                {
                                    "macroMarkersListItemRenderer": {
                                        "title": {"simpleText": "Second"},
                                        "timeDescription": {"simpleText": "1:02:03"},
                                    }
                                },
                            ]
                        }
                    },
                }
            }
        ]
    }
    chapters = extract.chapters(data, length_seconds=4000)
    assert len(chapters) == 2
    assert chapters[0].title == "Start"
    assert chapters[0].start_seconds == 0
    assert chapters[0].duration == 3723
    assert chapters[0].thumbnails[0].url == "https://img/a.jpg"
    assert chapters[1].title == "Second"
    assert chapters[1].start_seconds == 3723
    assert chapters[1].duration == 277


def test_extract_chapters_empty_when_missing():
    assert extract.chapters({}) == []
    assert extract.chapters(_markers_initial_data([])) == []
    assert extract.chapters(None) == []


def test_extract_key_moments_from_markers():
    data = _markers_initial_data([
        {
            "key": "KEY_MOMENTS",
            "value": {
                "markers": [
                    {
                        "title": {"simpleText": "Hook"},
                        "startMillis": "0",
                        "durationMillis": "15000",
                        "thumbnailDetails": {
                            "thumbnails": [
                                {"width": 160, "height": 90, "url": "https://img/k1.jpg"}
                            ]
                        },
                    },
                    {
                        "title": {"simpleText": "Climax"},
                        "startMillis": "45000",
                    },
                ]
            },
        }
    ])
    moments = extract.key_moments(data, length_seconds=100)
    assert len(moments) == 2
    assert isinstance(moments[0], KeyMoment)
    assert moments[0].title == "Hook"
    assert moments[0].start_seconds == 0
    assert moments[0].duration == 15
    assert moments[0].start_label == "0:00:00"
    assert moments[0].thumbnails[0].url == "https://img/k1.jpg"
    assert repr(moments[0]) == "<KeyMoment: Hook | 0:00:00>"

    assert moments[1].title == "Climax"
    assert moments[1].start_seconds == 45
    assert moments[1].duration == 55


def test_extract_key_moments_empty_when_missing():
    assert extract.key_moments({}) == []
    assert extract.key_moments(_markers_initial_data([])) == []
    assert extract.key_moments(None) == []


def test_youtube_chapters_and_key_moments_cached():
    yt = YouTube("https://www.youtube.com/watch?v=dQw4w9WgXcQ")
    yt._initial_data = _markers_initial_data([
        {
            "key": "DESCRIPTION_CHAPTERS",
            "value": {"chapters": [_chapter_item("Only chapter", 0)]},
        }
    ])
    with mock.patch.object(
        YouTube, "length", new_callable=mock.PropertyMock, return_value=120
    ):
        first = yt.chapters
        second = yt.chapters
        assert first is second
        assert len(first) == 1
        assert first[0].title == "Only chapter"
        assert first[0].duration == 120

        km_first = yt.key_moments
        km_second = yt.key_moments
        assert km_first is km_second
        assert km_first == []


def test_youtube_chapters_falls_back_to_innertube_next():
    yt = YouTube("https://www.youtube.com/watch?v=dQw4w9WgXcQ")
    next_data = _markers_initial_data([
        {
            "key": "DESCRIPTION_CHAPTERS",
            "value": {"chapters": [_chapter_item("From next", 0)]},
        }
    ])
    with mock.patch.object(
        YouTube,
        "initial_data",
        new_callable=mock.PropertyMock,
        side_effect=RegexMatchError("initial_data", "pattern"),
    ), mock.patch(
        "pytube.innertube.InnerTube.next", return_value=next_data
    ) as mock_next, mock.patch.object(
        YouTube, "length", new_callable=mock.PropertyMock, return_value=90
    ):
        chapters = yt.chapters
        assert len(chapters) == 1
        assert chapters[0].title == "From next"
        assert chapters[0].duration == 90
        # Key moments and heatmap read the same response, not another one.
        yt.key_moments
        yt.heatmap
        mock_next.assert_called_once_with(
            "dQw4w9WgXcQ", timeout=DESCRIPTION_FALLBACK_TIMEOUT)


def test_extract_heatmap_markers():
    from pytube import HeatmapMarker

    data = _markers_initial_data([
        {
            "key": "HEATSEEKER",
            "value": {
                "heatmap": {
                    "heatmapRenderer": {
                        "heatMarkers": [
                            {
                                "heatMarkerRenderer": {
                                    "timeRangeStartMillis": "0",
                                    "markerDurationMillis": "2000",
                                    "heatMarkerIntensityScoreNormalized": 0.42,
                                }
                            },
                            {
                                "heatMarkerRenderer": {
                                    "timeRangeStartMillis": "2000",
                                    "markerDurationMillis": "2000",
                                    "heatMarkerIntensityScoreNormalized": 1.0,
                                }
                            },
                        ]
                    }
                }
            },
        }
    ])
    markers = extract.heatmap(data)
    assert markers == [
        HeatmapMarker(start_seconds=0.0, duration_seconds=2.0, value=0.42),
        HeatmapMarker(start_seconds=2.0, duration_seconds=2.0, value=1.0),
    ]
    assert extract.heatmap({}) == []
    assert extract.heatmap(None) == []


def test_extract_heatmap_entity_batch_update():
    from pytube import HeatmapMarker

    data = {
        "frameworkUpdates": {
            "entityBatchUpdate": {
                "mutations": [
                    {
                        "payload": {
                            "macroMarkersListEntity": {
                                "markersList": {
                                    "markerType": "MARKER_TYPE_HEATMAP",
                                    "markers": [
                                        {
                                            "startMillis": "0",
                                            "durationMillis": "2000",
                                            "intensityScoreNormalized": 0.42,
                                        }
                                    ],
                                }
                            }
                        }
                    }
                ]
            }
        }
    }
    assert extract.heatmap(data) == [
        HeatmapMarker(start_seconds=0.0, duration_seconds=2.0, value=0.42)
    ]


def test_extract_thumbnails_and_storyboards():
    from pytube import StoryboardLevel

    vid_info = {
        "videoDetails": {
            "thumbnail": {
                "thumbnails": [
                    {"url": "https://img/mq.jpg", "width": 320, "height": 180},
                    {"url": "https://img/hd.jpg", "width": 1280, "height": 720},
                ]
            }
        },
        "storyboards": {
            "playerStoryboardSpecRenderer": {
                "spec": (
                    "https://i.ytimg.com/sb/abc/storyboard3_L$L/$N.jpg?sqp=1"
                    "|48#27#100#10#10#0#default#rs$AAA"
                    "|160#90#10#2#2#2000#M$M#rs$BBB"
                )
            }
        },
    }
    thumbs = extract.thumbnails(vid_info)
    assert thumbs == [
        ChapterThumbnail(width=320, height=180, url="https://img/mq.jpg"),
        ChapterThumbnail(width=1280, height=720, url="https://img/hd.jpg"),
    ]
    assert extract.thumbnails({}) == []

    levels = extract.storyboards(vid_info)
    assert len(levels) == 2
    assert isinstance(levels[0], StoryboardLevel)
    assert levels[0].width == 48
    assert levels[0].sheet_urls == [
        "https://i.ytimg.com/sb/abc/storyboard3_L0/default.jpg?sqp=1&sigh=rs$AAA"
    ]
    assert levels[1].width == 160
    assert len(levels[1].sheet_urls) == 3
    assert levels[1].sheet_urls[2].endswith("storyboard3_L1/M2.jpg?sqp=1&sigh=rs$BBB")
    assert extract.storyboards({}) == []
