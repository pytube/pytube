.. _examples:

Examples
========

Practical recipes covering ``pytube`` features from basic downloads to captions,
chapters, heatmaps, storyboards, playlists, channels, search, and error handling.

Downloading Streams
-------------------

Download the highest-resolution progressive MP4 stream::

    from pytube import YouTube

    yt = YouTube("https://www.youtube.com/watch?v=9bZkp7q19f0")
    stream = yt.streams.filter(progressive=True, file_extension="mp4").order_by("resolution").desc().first()
    if stream is not None:
        stream.download(output_path="./downloads", filename="video.mp4")

Download audio-only::

    from pytube import YouTube

    yt = YouTube("https://www.youtube.com/watch?v=9bZkp7q19f0")
    audio = yt.streams.filter(only_audio=True).order_by("abr").desc().first()
    if audio is not None:
        audio.download(output_path="./downloads")

Progress and Completion Callbacks
---------------------------------

Track download progress and run a hook when finished::

    from pytube import YouTube

    def on_progress(stream, chunk, bytes_remaining):
        total = stream.filesize or 1
        done = total - bytes_remaining
        print(f"{done / total * 100:.1f}% downloaded", end="\r")

    def on_complete(stream, file_path):
        print(f"\nSaved to {file_path}")

    yt = YouTube(
        "https://www.youtube.com/watch?v=9bZkp7q19f0",
        on_progress_callback=on_progress,
        on_complete_callback=on_complete,
    )
    yt.streams.get_highest_resolution().download()

Captions (SRT, VTT, Text, JSON)
-------------------------------

List available caption tracks and export in multiple formats::

    from pytube import YouTube

    yt = YouTube("https://www.youtube.com/watch?v=9bZkp7q19f0")
    print(yt.captions)

    caption = yt.captions.get("en") or yt.captions.get("a.en")
    if caption is not None:
        srt_text = caption.generate_srt_captions()
        vtt_text = caption.generate_vtt_captions()
        plain_text = caption.generate_txt_captions()
        json_text = caption.generate_json_captions()
        print(srt_text[:200])

Chapters, Key Moments, Heatmaps, and Storyboards
------------------------------------------------

Inspect structured video metadata when provided by YouTube::

    from pytube import YouTube

    yt = YouTube("https://www.youtube.com/watch?v=9bZkp7q19f0")

    for chapter in yt.chapters:
        print(chapter.start_seconds, chapter.title)

    for moment in yt.key_moments:
        print(moment.start_seconds, moment.title)

    for marker in yt.heatmap:
        print(marker.start_seconds, marker.intensity)

    for level in yt.storyboards:
        print(level.url)

Playlists
---------

Iterate through video URLs in a playlist::

    from pytube import Playlist

    playlist = Playlist("https://www.youtube.com/playlist?list=PL...")
    print(playlist.title, len(playlist.video_urls))

    for url in playlist.video_urls[:5]:
        print(url)

Channels
--------

List recent video URLs from a channel::

    from pytube import Channel

    channel = Channel("https://www.youtube.com/@GoogleDevelopers")
    print(channel.channel_name)

    for url in channel.video_urls[:5]:
        print(url)

Search
------

Search YouTube videos and inspect titles::

    from pytube import Search

    search = Search("python tutorial")
    for video in search.results[:5]:
        print(video.title, video.watch_url)

Error Handling
--------------

Handle common exceptions explicitly::

    from pytube import YouTube
    from pytube.exceptions import PytubeError, RegexMatchError, VideoUnavailable

    try:
        yt = YouTube("https://www.youtube.com/watch?v=9bZkp7q19f0")
        print(yt.title)
    except VideoUnavailable as err:
        print(f"Video is unavailable: {err}")
    except (RegexMatchError, PytubeError) as err:
        print(f"pytube error: {err}")

Command-Line Interface
----------------------

Common ``pytube`` CLI invocations::

    pytube "https://www.youtube.com/watch?v=9bZkp7q19f0" --list
    pytube "https://www.youtube.com/watch?v=9bZkp7q19f0" --resolution 720p
    pytube "https://www.youtube.com/watch?v=9bZkp7q19f0" --audio
