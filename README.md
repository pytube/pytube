<div align="center">
  <p>
    <a href="#"><img src="https://assets.nickficano.com/gh-pytube.min.svg" width="456" height="143" alt="pytube logo" /></a>
  </p>
  <p align="center">
	<a href="https://pypi.org/project/pytube/"><img src="https://img.shields.io/pypi/dm/pytube?style=flat-square" alt="pypi"/></a>
	<a href="https://pytube.github.io/pytube/"><img src="https://github.com/pytube/pytube/actions/workflows/docs.yml/badge.svg" alt="Documentation" /></a>
	<a href="https://pypi.org/project/pytube/"><img src="https://img.shields.io/pypi/v/pytube?style=flat-square" /></a>
  </p>
  <p align="center">
    <a href="https://www.blacksmith.sh"><img src="https://raw.githubusercontent.com/pytube/pytube/master/images/blacksmith-powered-wob.png" width="245" alt="CI powered by Blacksmith" /></a>
  </p>
</div>

Have ideas for how pytube can be improved? Feel free to open an issue or a pull request!

# pytube

*pytube* is a genuine, lightweight, dependency-free Python library (and command-line utility) for downloading YouTube videos.

## Documentation

Detailed documentation about the usage of the library can be found at [pytube.github.io/pytube](https://pytube.github.io/pytube/). This is recommended for most cases. If you want to hastily download a single video, the [quick start](#Quickstart) guide below might be what you're looking for.

## Description

YouTube is the most popular video-sharing platform in the world and as a hacker, you may encounter a situation where you want to script something to download videos. For this, I present to you: *pytube*.

*pytube* is a lightweight library written in Python. It has no third-party
dependencies and aims to be highly reliable.

*pytube* also makes pipelining easy, allowing you to specify callback functions for different download events, such as  ``on progress`` or ``on complete``.

Furthermore, *pytube* includes a command-line utility, allowing you to download videos right from the terminal.

## Features

- Support for both progressive & DASH streams, merging DASH video and audio with ffmpeg when it's installed
- Stream downloads never leave a partial file at the destination: they are moved into place only once whole (abrupt termination such as SIGTERM may still leave a temporary file)
- Dubbed audio tracks and DRC audio (`is_drc`, `audio_track_name`, `get_extra_audio_track()`), cancellable downloads (`interrupt_checker`), `Stream.iter_chunks()` and a `Buffer` for piping, and specific exceptions for bot checks, region blocks, copyright and removed videos
- Optional `pip install "pytube[js]"` (with node, deno, bun or quickjs on the PATH) to decipher signatures and `n` values for the `WEB`, `TV`, `TV_SIMPLY` and `WEB_SAFARI` clients; core pytube stays dependency-free
- Support for downloading long playlists and channels (videos, Shorts, live streams, releases, playlists, home), and searching videos, Shorts, playlists, and channels with filters
- Easily register ``on_download_progress`` & ``on_download_complete`` callbacks
- Command-line interface included
- Caption track support with `.srt`, WebVTT (`.vtt`), plain-text, and JSON export helpers
- Video metadata including likes, chapters, key moments, heatmaps, all thumbnail sizes, and storyboard sprite sheets
- Configurable OAuth token cache directory (`PYTUBE_OAUTH_CACHE_DIR` env var for `YouTube`, or `cache_dir` argument on `InnerTube`) and pluggable `po_token_verifier` hook
- Multi-language documentation (`EN` | `ES` | `PT-BR` | `中文`)
- No third-party dependencies

## Quickstart

This guide covers the most basic usage of the library. For more detailed information, please refer to [pytube.github.io/pytube](https://pytube.github.io/pytube/).

### Installation

Pytube requires an installation of Python 3.11 or greater, as well as pip. (Pip is typically bundled with Python [installations](https://python.org/downloads).)

To install from PyPI with pip:

```bash
$ python -m pip install pytube
```

Sometimes, the PyPI release becomes slightly outdated. To install from the source with pip:

```bash
$ python -m pip install git+https://github.com/pytube/pytube
```

### Using pytube in a Python script

To download a video using the library in a script, you'll need to import the YouTube class from the library and pass an argument of the video URL. From there, you can access the streams and download them.

```python
 >>> from pytube import YouTube
 >>> yt = YouTube('https://youtube.com/watch?v=2lAe1cqCOXo')
 >>> yt.streams.get_highest_resolution().download()
 >>> yt.streams.get_audio_only().download(filename_prefix='audio-')
```

YouTube now often serves a video's picture and sound as separate streams, with no stream that has both. When that happens, `get_highest_resolution()`, `get_lowest_resolution()` and `get_by_resolution()` return a `MergedStream`: its `download()` fetches the video and audio and merges them into one file with [ffmpeg](https://ffmpeg.org), which needs to be installed and on your `PATH`. Without ffmpeg it raises `FFmpegNotFound`, and you can still download the parts yourself:

```python
 >>> yt.streams.filter(only_video=True).order_by('resolution').last().download(filename_prefix='video-')
 >>> yt.streams.get_audio_only().download(filename_prefix='audio-')
```

These methods return `None` when there's no matching stream, for example when `get_by_resolution()` is asked for a resolution the video doesn't have.

### Using the command-line interface

Using the CLI is remarkably straightforward as well. To download a video at the highest quality with both video and audio, you can use the following command (it uses ffmpeg to merge separate video and audio streams):
```bash
$ pytube "https://youtube.com/watch?v=2lAe1cqCOXo"
```

You can also do the same for a playlist:
```bash
$ pytube "https://www.youtube.com/playlist?list=PLS1QulWo1RIaJECMeUT4LFwJ-ghgoSH6n"
```

Commands do more than that. Each starts with a command word (`info`, `search`, `captions`, `streams`, `playlist` or `download`); they print data on stdout and progress on stderr, so they pipe:
```bash
$ pytube info "https://youtube.com/watch?v=2lAe1cqCOXo"          # title, author, length, views, ...
$ pytube search python tutorial -n 5                             # url, title, duration
$ pytube streams "https://youtube.com/watch?v=2lAe1cqCOXo"       # itag, container, resolution, ...
$ pytube captions "https://youtube.com/watch?v=2lAe1cqCOXo" -c en > en.srt
$ pytube download "https://youtube.com/@3blue1brown" -n 3 -o videos/    # a channel's latest videos
$ pytube download URL -a --audio-track es -o - | mpv -           # audio piped to a player
```
See the [CLI documentation](https://pytube.github.io/pytube/user/cli.html) for all options.
