"""Opt-in live end-to-end tests against YouTube.

Run explicitly with:
    pytest -m live
"""
import itertools
import os
import shutil
import subprocess

import pytest

from pytube import Channel, Playlist, Search, YouTube, js, request
from pytube.contrib.search import Filter
from pytube.exceptions import UnconfirmedDownload

pytestmark = pytest.mark.live

SAMPLE_VIDEO_URL = "https://www.youtube.com/watch?v=dQw4w9WgXcQ"
SAMPLE_CHAPTERS_VIDEO_URL = "https://www.youtube.com/watch?v=aircAruvnKk"
SAMPLE_CHANNEL_URL = "https://www.youtube.com/@3blue1brown"
SAMPLE_PLAYLIST_URL = (
    "https://www.youtube.com/playlist?list=PLillGF-RfqbbnEGy3ROiLWk7JMCuSyQtX"
)


def test_youtube_metadata_and_streams():
    yt = YouTube(SAMPLE_VIDEO_URL)
    assert yt.title
    assert yt.author
    assert yt.length > 0
    assert yt.views > 0
    assert yt.description
    assert yt.publish_date is not None
    assert yt.thumbnail_url.startswith("http")
    assert len(yt.streams) > 0


def test_youtube_audio_download(tmp_path):
    yt = YouTube(SAMPLE_VIDEO_URL)
    audio = yt.streams.get_audio_only()
    assert audio is not None
    output_path = audio.download(output_path=str(tmp_path))
    assert os.path.isfile(output_path)
    assert os.path.getsize(output_path) > 100_000


def test_youtube_captions_srt():
    yt = YouTube(SAMPLE_VIDEO_URL)
    cap = yt.captions["en"]
    srt = cap.generate_srt_captions()
    assert "-->" in srt
    assert len(srt) > 100


def test_search_basic():
    search = Search("python tutorial")
    assert len(search.results) > 0
    assert search.results[0].video_id
    assert search.results[0].title


def test_search_with_params():
    search = Search("python tutorial", params="EgIQAQ==")
    assert len(search.results) > 0
    assert search.results[0].video_id


def test_channel_videos():
    channel = Channel(SAMPLE_CHANNEL_URL)
    assert channel.channel_name
    sample = channel.video_urls[:3]
    assert len(sample) == 3
    assert all(url.startswith("https://www.youtube.com/watch?v=") for url in sample)


def test_playlist_videos():
    playlist = Playlist(SAMPLE_PLAYLIST_URL)
    assert playlist.title
    sample = playlist.video_urls[:3]
    assert len(sample) == 3
    assert all(url.startswith("https://www.youtube.com/watch?v=") for url in sample)


def test_youtube_chapters():
    yt = YouTube(SAMPLE_CHAPTERS_VIDEO_URL)
    chapters = yt.chapters
    assert len(chapters) >= 10
    assert chapters[0].title
    assert chapters[0].start_seconds == 0
    assert chapters[0].start_label == "0:00:00"
    assert chapters[0].duration > 0

    no_chapters = YouTube(SAMPLE_VIDEO_URL).chapters
    assert no_chapters == []


def test_search_playlists_and_channels():
    search = Search("python tutorial")
    playlists = search.playlists
    assert len(playlists) > 0
    assert playlists[0].playlist_id

    channels = search.channels
    assert len(channels) > 0
    assert "/channel/" in channels[0].channel_url


def test_youtube_thumbnails_and_storyboards():
    yt = YouTube(SAMPLE_VIDEO_URL)
    thumbs = yt.thumbnails
    assert len(thumbs) >= 1
    assert thumbs[0].url.startswith("http")

    levels = yt.storyboards
    assert len(levels) >= 1
    assert levels[0].sheet_urls[0].startswith("http")


def test_playlist_pagination_past_100_and_200_videos():
    # The uploads playlist of a channel with thousands of videos.
    playlist = Playlist(
        "https://www.youtube.com/playlist?list=UUXuqSBlHAE6Xw-yeJA0Tunw")
    urls = list(itertools.islice(playlist.url_generator(), 250))
    assert len(urls) == 250
    assert len(set(urls)) == 250
    assert playlist.thumbnail_url.startswith("http")


def test_playlist_of_shorts():
    playlist = Playlist(
        "https://www.youtube.com/playlist?list=UUSHXuqSBlHAE6Xw-yeJA0Tunw")
    assert len(list(itertools.islice(playlist.url_generator(), 120))) == 120


def test_channel_tabs_and_details():
    channel = Channel("https://www.youtube.com/@LinusTechTips")
    assert channel.title == channel.channel_name
    assert channel.description
    assert channel.thumbnail_url.startswith("http")
    assert channel.views > 0
    assert channel.length > 0
    assert channel.last_updated.endswith("ago")
    assert len(channel.shorts) > 50  # more than one page
    assert len(channel.live) > 0
    assert len(channel.playlists) > 0
    assert channel.releases == []
    assert len(channel.home) > 0


def test_channel_releases():
    assert len(Channel("https://www.youtube.com/@TaylorSwift").releases) > 0


def test_search_filters_and_typed_results():
    filters = (
        Filter.create()
        .type(Filter.Type.VIDEO)
        .duration(Filter.Duration.UNDER_4_MINUTES)
        .feature(Filter.Features._4K)
    )
    search = Search("nature", filters=filters)
    assert len(search.results) > 0
    search.get_next_results()
    assert len(search.results) > 20

    # A query whose first pages mix videos and Shorts ("minecraft shorts"
    # now comes back as Shorts only, or nearly).
    search = Search("funny cats")
    assert len(search.videos) > 0
    assert len(search.shorts) > 0
    assert len(search.all) >= len(search.videos) + len(search.shorts)


def test_sabr_download_through_the_ios_client(tmp_path):
    # YouTube serves this one video's SABR streams in full without a PO
    # token; for nearly every other video they stop after about a minute.
    yt = YouTube(SAMPLE_VIDEO_URL, client="IOS")
    audio = yt.streams.get_audio_only()
    assert audio.is_sabr
    output_path = audio.download(output_path=str(tmp_path), atomic=True)
    assert os.path.getsize(output_path) == audio.filesize


@pytest.mark.skipif(not js.available(), reason="needs pytube[js] and a runtime")
def test_js_solver_answers_for_the_current_player():
    yt = YouTube(SAMPLE_VIDEO_URL)
    n_answers, _ = js.solve(yt.js, n=["abcdefghijkl"], js_url=yt.js_url)
    assert n_answers["abcdefghijkl"] != "abcdefghijkl"
    assert yt.signature_timestamp > 0


def test_signature_clients_return_streams_and_sabr_details():
    for client in ("TV_SIMPLY", "WEB_SAFARI"):
        yt = YouTube(SAMPLE_VIDEO_URL, client=client)
        assert len(yt.streams) > 0
        assert yt.server_abr_streaming_url
        assert yt.video_playback_ustreamer_config


def _dash_streams():
    """A small video-only and a small audio-only stream of a real video."""
    streams = YouTube(SAMPLE_VIDEO_URL).streams
    video = streams.filter(only_video=True, subtype="mp4").order_by(
        "resolution").first()
    return video, streams.get_audio_only("webm")


def _hide_size(monkeypatch):
    """Make real stream urls ones whose size can't be learned."""
    real = request._execute_request

    def unprobed(url, *args, **kwargs):
        response = real(url, *args, **kwargs)
        if url.endswith("&range=0-99999999999"):
            response.info = lambda: {}
        return response

    monkeypatch.setattr("pytube.request._execute_request", unprobed)
    monkeypatch.setattr("pytube.request._declared_length", lambda url: 0)


def test_dash_video_and_audio_downloads_are_whole(tmp_path):
    for stream in _dash_streams():
        path = stream.download(output_path=str(tmp_path))
        assert os.path.getsize(path) == stream.filesize > 0


@pytest.mark.skipif(
    not (shutil.which("ffmpeg") and shutil.which("ffprobe")),
    reason="needs ffmpeg",
)
def test_dash_streams_merge_into_one_file(tmp_path):
    merged = YouTube(SAMPLE_VIDEO_URL).streams.get_by_resolution("144p")
    path = merged.download(output_path=str(tmp_path))
    found = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "stream=codec_type",
         "-of", "csv=p=0", path],
        capture_output=True, text=True, check=True,
    )
    assert sorted(found.stdout.split()) == ["audio", "video"]


@pytest.mark.parametrize("range_size", [None, 1 << 19])
def test_dash_download_of_unknown_size_finishes(
    tmp_path, monkeypatch, range_size
):
    streams = _dash_streams()
    _hide_size(monkeypatch)
    if range_size:
        monkeypatch.setattr("pytube.request.default_range_size", range_size)
    for stream in streams:
        expected = stream.filesize  # from the manifest, not the url
        path = stream.download(output_path=str(tmp_path))
        assert os.path.getsize(path) == expected > 0


def test_dash_download_of_unknown_size_cut_off_is_an_error(
    tmp_path, monkeypatch
):
    video, _ = _dash_streams()
    _hide_size(monkeypatch)
    hidden = request._execute_request

    def dropping(url, *args, **kwargs):
        response = hidden(url, *args, **kwargs)
        pieces = [response.read(100_000)]

        def read(*_):
            if pieces:
                return pieces.pop()
            raise ConnectionResetError("connection dropped by the test")

        response.read = read
        return response

    monkeypatch.setattr("pytube.request._execute_request", dropping)

    with pytest.raises(UnconfirmedDownload):
        video.download(output_path=str(tmp_path))
    assert os.listdir(tmp_path) == []


def test_sabr_download_of_unknown_size_finishes(tmp_path):
    yt = YouTube(SAMPLE_VIDEO_URL, client="IOS")
    sizes = {}
    for fmt in yt.vid_info["streamingData"]["adaptiveFormats"]:
        sizes[fmt["itag"]] = int(fmt.pop("contentLength", 0))
    audio = yt.streams.get_audio_only()
    assert audio.is_sabr
    path = audio.download(output_path=str(tmp_path))
    assert os.path.getsize(path) == sizes[audio.itag] > 0
