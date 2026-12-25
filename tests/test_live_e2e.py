"""Opt-in live end-to-end tests against YouTube.

Run explicitly with:
    pytest -m live
"""
import os

import pytest

from pytube import Channel, Playlist, Search, YouTube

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


def test_sabr_download_through_the_ios_client(tmp_path):
    # YouTube serves this one video's SABR streams in full without a PO
    # token; for nearly every other video they stop after about a minute.
    yt = YouTube(SAMPLE_VIDEO_URL, client="IOS")
    audio = yt.streams.get_audio_only()
    assert audio.is_sabr
    output_path = audio.download(output_path=str(tmp_path), atomic=True)
    assert os.path.getsize(output_path) == audio.filesize
