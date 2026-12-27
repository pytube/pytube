#!/usr/bin/env python3
"""A simple command line application to download youtube videos."""
import argparse
import datetime as dt
import gzip
import json
import logging
import os
import re
import shutil
import signal
import subprocess  # nosec
import sys
import tempfile
import threading
from contextlib import contextmanager, nullcontext
from dataclasses import dataclass
from itertools import islice

import pytube.exceptions as exceptions
from pytube import (
    CaptionQuery,
    Channel,
    MergedStream,
    Playlist,
    Search,
    Stream,
    YouTube,
    __version__,
)
from pytube.helpers import (
    keeping_existing_files,
    move_into_place,
    safe_filename,
    setup_logger,
    target_directory,
)

logger = logging.getLogger(__name__)


def main():
    """Command line application to download youtube videos."""
    # A command word (``pytube info URL``) runs the subcommands below; anything
    # else is the original flag-based command line.
    if len(sys.argv) > 1 and sys.argv[1] in _COMMANDS:
        _install_signal_handlers()
        sys.exit(run(sys.argv[1:]))

    # noinspection PyTypeChecker
    parser = argparse.ArgumentParser(description=main.__doc__)
    args = _parse_args(parser)
    if args.verbose:
        log_filename = None
        if args.logfile:
            log_filename = args.logfile
        setup_logger(logging.DEBUG, log_filename=log_filename)
        logger.debug(f'Pytube version: {__version__}')

    if not args.url or "youtu" not in args.url:
        parser.print_help()
        sys.exit(1)

    if "/playlist" in args.url:
        print("Loading playlist...")
        playlist = Playlist(args.url)
        if not args.target:
            args.target = safe_filename(playlist.title)
        for youtube_video in playlist.videos:
            try:
                _perform_args_on_youtube(youtube_video, args)
            except exceptions.PytubeError as e:
                # Merge errors included: one video failing to merge doesn't
                # stop the rest of the playlist.
                print(f"There was an error with video: {youtube_video}")
                print(e)
    else:
        print("Loading video...")
        youtube = YouTube(args.url)
        try:
            _perform_args_on_youtube(youtube, args)
        except _MERGE_ERRORS as err:
            _print_merge_error(err)
            sys.exit(1)


_ACTION_ARGS = (
    "list_captions",
    "list",
    "build_playback_report",
    "itag",
    "caption_code",
    "resolution",
    "audio",
    "ffmpeg",
)


def _perform_args_on_youtube(
    youtube: YouTube, args: argparse.Namespace
) -> None:
    if not any(getattr(args, name, None) for name in _ACTION_ARGS):
        # Only a URL (and maybe options like --target) was given:
        # download the highest resolution progressive stream.
        download_highest_resolution_progressive(
            youtube=youtube, resolution="highest", target=args.target
        )
    if args.list_captions:
        _print_available_captions(youtube.captions)
    if args.list:
        display_streams(youtube)
    if args.build_playback_report:
        build_playback_report(youtube)
    if args.itag:
        download_by_itag(youtube=youtube, itag=args.itag, target=args.target)
    if args.caption_code:
        download_caption(
            youtube=youtube, lang_code=args.caption_code, target=args.target
        )
    if args.resolution:
        download_by_resolution(
            youtube=youtube, resolution=args.resolution, target=args.target
        )
    if args.audio:
        download_audio(
            youtube=youtube, filetype=args.audio, target=args.target
        )
    if args.ffmpeg:
        ffmpeg_process(
            youtube=youtube, resolution=args.ffmpeg, target=args.target
        )


def _parse_args(
    parser: argparse.ArgumentParser, args: list | None = None
) -> argparse.Namespace:
    parser.add_argument(
        "url", help="The YouTube /watch or /playlist url", nargs="?"
    )
    parser.add_argument(
        "--version", action="version", version="%(prog)s " + __version__,
    )
    parser.add_argument(
        "--itag", type=int, help="The itag for the desired stream",
    )
    parser.add_argument(
        "-r",
        "--resolution",
        type=str,
        help="The resolution for the desired stream",
    )
    parser.add_argument(
        "-l",
        "--list",
        action="store_true",
        help=(
            "The list option causes pytube cli to return a list of streams "
            "available to download"
        ),
    )
    parser.add_argument(
        "-v",
        "--verbose",
        action="store_true",
        dest="verbose",
        help="Set logger output to verbose output.",
    )
    parser.add_argument(
        "--logfile",
        action="store",
        help="logging debug and error messages into a log file",
    )
    parser.add_argument(
        "--build-playback-report",
        action="store_true",
        help="Save the html and js to disk",
    )
    parser.add_argument(
        "-c",
        "--caption-code",
        type=str,
        help=(
            "Download srt captions for given language code. "
            "Prints available language codes if no argument given"
        ),
    )
    parser.add_argument(
        '-lc',
        '--list-captions',
        action='store_true',
        help=(
            "List available caption codes for a video"
        )
    )
    parser.add_argument(
        "-t",
        "--target",
        help=(
            "The output directory for the downloaded stream. "
            "Default is current working directory"
        ),
    )
    parser.add_argument(
        "-a",
        "--audio",
        const="mp4",
        nargs="?",
        help=(
            "Download the audio for a given URL at the highest bitrate available. "
            "Defaults to mp4 format if none is specified"
        ),
    )
    parser.add_argument(
        "-f",
        "--ffmpeg",
        const="best",
        nargs="?",
        help=(
            "Downloads the audio and video stream for resolution provided. "
            "If no resolution is provided, downloads the best resolution. "
            "Runs the command line program ffmpeg to combine the audio and video"
        ),
    )

    return parser.parse_args(args)


def build_playback_report(youtube: YouTube) -> None:
    """Serialize the request data to json for offline debugging.

    :param YouTube youtube:
        A YouTube object.
    """
    ts = int(dt.datetime.utcnow().timestamp())
    fp = os.path.join(os.getcwd(), f"yt-video-{youtube.video_id}-{ts}.json.gz")

    js = youtube.js
    watch_html = youtube.watch_html
    vid_info = youtube.vid_info

    with gzip.open(fp, "wb") as fh:
        fh.write(
            json.dumps(
                {
                    "url": youtube.watch_url,
                    "js": js,
                    "watch_html": watch_html,
                    "video_info": vid_info,
                }
            ).encode("utf8"),
        )


def display_progress_bar(
    bytes_received: int,
    filesize: int,
    ch: str = "█",
    scale: float = 0.55,
    file=None,
) -> None:
    """Display a simple, pretty progress bar.

    Example:
    ~~~~~~~~
    PSY - GANGNAM STYLE(강남스타일) MV.mp4
    ↳ |███████████████████████████████████████| 100.0%

    :param int bytes_received:
        The delta between the total file size (bytes) and bytes already
        written to disk.
    :param int filesize:
        File size of the media stream in bytes.
    :param str ch:
        Character to use for presenting progress segment.
    :param float scale:
        Scale multiplier to reduce progress bar size.
    :param file:
        Where to draw the bar. Defaults to the standard output.

    """
    file = file or sys.stdout
    columns = shutil.get_terminal_size().columns
    max_width = int(columns * scale)

    filled = int(round(max_width * bytes_received / float(filesize)))
    remaining = max_width - filled
    progress_bar = ch * filled + " " * remaining
    percent = round(100.0 * bytes_received / float(filesize), 1)
    text = f" ↳ |{progress_bar}| {percent}%\r"
    file.write(text)
    file.flush()


# noinspection PyUnusedLocal
def on_progress(
    stream: Stream, chunk: bytes, bytes_remaining: int
) -> None:  # pylint: disable=W0613
    filesize = stream.filesize
    if not filesize:  # a SABR stream YouTube gave no size for: no bar to draw
        return
    bytes_received = filesize - bytes_remaining
    display_progress_bar(bytes_received, filesize)


def _download(
    stream: Stream,
    target: str | None = None,
    filename: str | None = None,
) -> None:
    filesize = stream.filesize
    # 0 is a SABR stream YouTube gave no size for, alone or in a merge.
    parts = (
        (stream.video_stream, stream.audio_stream)
        if isinstance(stream, MergedStream) else (stream,)
    )
    known = all(part.filesize for part in parts)
    size = f"{filesize // 1048576} MB" if known else "unknown size"
    print(f"{filename or stream.default_filename} | {size}")
    file_path = stream.get_file_path(filename=filename, output_path=target)
    if stream.exists_at_path(file_path):
        print(f"Already downloaded at:\n{file_path}")
        return

    stream.download(output_path=target, filename=filename)
    sys.stdout.write("\n")


def _unique_name(base: str, subtype: str, media_type: str, target: str) -> str:
    """
    Given a base name, the file format, and the target directory, will generate
    a filename unique for that directory and file format.
    :param str base:
        The given base-name.
    :param str subtype:
        The filetype of the video which will be downloaded.
    :param str media_type:
        The media_type of the file, ie. "audio" or "video"
    :param Path target:
        Target directory for download.
    """
    counter = 0
    while True:
        file_name = f"{base}_{media_type}_{counter}"
        file_path = os.path.join(target, f"{file_name}.{subtype}")
        if not os.path.exists(file_path):
            return file_name
        counter += 1


def ffmpeg_process(
    youtube: YouTube, resolution: str, target: str | None = None
) -> None:
    """
    Decides the correct video stream to download, then calls _ffmpeg_downloader.

    :param YouTube youtube:
        A valid YouTube object.
    :param str resolution:
        YouTube video resolution.
    :param str target:
        Target directory for download
    """
    youtube.register_on_progress_callback(on_progress)
    target = target or os.getcwd()

    if resolution == "best":
        highest_quality_stream = (
            youtube.streams.filter(progressive=False)
            .order_by("resolution")
            .last()
        )
        mp4_stream = (
            youtube.streams.filter(progressive=False, subtype="mp4")
            .order_by("resolution")
            .last()
        )
        if highest_quality_stream.resolution == mp4_stream.resolution:
            video_stream = mp4_stream
        else:
            video_stream = highest_quality_stream
    else:
        mp4 = youtube.streams.filter(
            progressive=False, resolution=resolution, subtype="mp4"
        )
        # H.264, which plays almost everywhere, if the resolution has it.
        video_stream = next(
            (s for s in mp4 if (s.video_codec or "").startswith("avc1")),
            mp4.first(),
        )
        if not video_stream:
            video_stream = youtube.streams.filter(
                progressive=False, resolution=resolution
            ).first()
    if video_stream is None:
        print(f"Could not find a stream with resolution: {resolution}")
        print("Try one of these:")
        display_streams(youtube)
        sys.exit()

    audio_stream = youtube.streams.get_audio_only(video_stream.subtype)
    if not audio_stream:
        audio_stream = (
            youtube.streams.filter(only_audio=True).order_by("abr").last()
        )
    if not audio_stream:
        print("Could not find an audio only stream")
        sys.exit()
    _ffmpeg_downloader(
        audio_stream=audio_stream, video_stream=video_stream, target=target
    )


def _ffmpeg_downloader(
    audio_stream: Stream, video_stream: Stream, target: str
) -> None:
    """
    Given a YouTube Stream object, finds the correct audio stream, downloads them both
    giving them a unique name, them uses ffmpeg to create a new file with the audio
    and video from the previously downloaded files. Then deletes the original adaptive
    streams, leaving the combination.

    :param Stream audio_stream:
        A valid Stream object representing the audio to download
    :param Stream video_stream:
        A valid Stream object representing the video to download
    :param Path target:
        A valid Path object
    """
    final_path = os.path.join(
        target, f"{safe_filename(video_stream.title)}.{video_stream.subtype}"
    )
    if os.path.exists(final_path):
        print(f"{final_path} exists; move it away to merge again")
        return

    video_unique_name = _unique_name(
        safe_filename(video_stream.title),
        video_stream.subtype,
        "video",
        target=target,
    )
    audio_unique_name = _unique_name(
        safe_filename(video_stream.title),
        audio_stream.subtype,
        "audio",
        target=target,
    )
    # download() takes the name as it is, so it has to carry the extension
    # that ffmpeg is told to read.
    video_name = f"{video_unique_name}.{video_stream.subtype}"
    audio_name = f"{audio_unique_name}.{audio_stream.subtype}"
    _download(stream=video_stream, target=target, filename=video_name)
    print("Loading audio...")
    _download(stream=audio_stream, target=target, filename=audio_name)

    video_path = os.path.join(target, video_name)
    audio_path = os.path.join(target, audio_name)
    # ffmpeg writes out of sight, so one that fails or is stopped leaves no
    # half a video, and only its own output is ever removed.
    with tempfile.TemporaryDirectory(
        prefix=".pytube-merge-", dir=target
    ) as staging:
        merged_path = os.path.join(staging, os.path.basename(final_path))
        merge = subprocess.run(  # nosec
            [
                "ffmpeg",
                "-i",
                video_path,
                "-i",
                audio_path,
                "-codec",
                "copy",
                merged_path,
            ]
        )
        if getattr(merge, "returncode", 0):
            print(f"ffmpeg failed; kept {video_path} and {audio_path}")
            # The command has to fail too, as it got no video.
            raise exceptions.FFmpegError(merge.returncode)
        try:
            with keeping_existing_files():  # one made since we looked stays
                move_into_place(merged_path, final_path)
        except FileExistsError:
            print(f"{final_path} exists; kept {video_path} and {audio_path}")
            return
    os.unlink(video_path)
    os.unlink(audio_path)


def download_by_itag(
    youtube: YouTube, itag: int, target: str | None = None
) -> None:
    """Start downloading a YouTube video.

    :param YouTube youtube:
        A valid YouTube object.
    :param int itag:
        YouTube format identifier code.
    :param str target:
        Target directory for download
    """
    stream = youtube.streams.get_by_itag(itag)
    if stream is None:
        print(f"Could not find a stream with itag: {itag}")
        print("Try one of these:")
        display_streams(youtube)
        sys.exit()

    youtube.register_on_progress_callback(on_progress)

    try:
        _download(stream, target=target)
    except KeyboardInterrupt:
        sys.exit()


def download_by_resolution(
    youtube: YouTube, resolution: str, target: str | None = None
) -> None:
    """Start downloading a YouTube video.

    :param YouTube youtube:
        A valid YouTube object.
    :param str resolution:
        YouTube video resolution.
    :param str target:
        Target directory for download
    """
    # TODO(nficano): allow dash itags to be selected
    stream = youtube.streams.get_by_resolution(resolution)
    if stream is None:
        print(f"Could not find a stream with resolution: {resolution}")
        print("Try one of these:")
        display_streams(youtube)
        sys.exit()

    youtube.register_on_progress_callback(on_progress)

    try:
        _download(stream, target=target)
    except KeyboardInterrupt:
        sys.exit()


def _print_merge_error(err: exceptions.PytubeError) -> None:
    """Explain a failed merge of separate video and audio streams."""
    print(f"\n{err}")
    print(
        "You can still download the parts: list them with --list and pick "
        "one with --itag, or use -a for audio only."
    )


_MERGE_ERRORS = (exceptions.FFmpegNotFound, exceptions.FFmpegError)


def download_highest_resolution_progressive(
    youtube: YouTube, resolution: str, target: str | None = None
) -> None:
    """Start downloading the highest resolution stream with video and audio.

    That is the highest resolution progressive stream if there is one, and
    otherwise the highest resolution video and audio streams, merged with
    ffmpeg.

    :param YouTube youtube:
        A valid YouTube object.
    :param str resolution:
        YouTube video resolution.
    :param str target:
        Target directory for download
    """
    youtube.register_on_progress_callback(on_progress)
    try:
        stream = youtube.streams.get_highest_resolution()
    except exceptions.VideoUnavailable as err:
        print(f"No video streams available: {err}")
        return
    if stream is None:
        print("Could not find a video stream. Try one of these:")
        display_streams(youtube)
        return
    try:
        _download(stream, target=target)
    except KeyboardInterrupt:
        sys.exit()


def display_streams(youtube: YouTube) -> None:
    """Probe YouTube video and lists its available formats.

    :param YouTube youtube:
        A valid YouTube watch URL.

    """
    for stream in youtube.streams:
        print(stream)


def _print_available_captions(captions: CaptionQuery) -> None:
    print(
        f"Available caption codes are: {', '.join(c.code for c in captions)}"
    )


def download_caption(
    youtube: YouTube, lang_code: str | None, target: str | None = None
) -> None:
    """Download a caption for the YouTube video.

    :param YouTube youtube:
        A valid YouTube object.
    :param str lang_code:
        Language code desired for caption file.
        Prints available codes if the value is None
        or the desired code is not available.
    :param str target:
        Target directory for download
    """
    try:
        caption = youtube.captions[lang_code]
        downloaded_path = caption.download(
            title=youtube.title, output_path=target
        )
        print(f"Saved caption file to: {downloaded_path}")
    except KeyError:
        print(f"Unable to find caption with code: {lang_code}")
        _print_available_captions(youtube.captions)


def download_audio(
    youtube: YouTube, filetype: str, target: str | None = None
) -> None:
    """
    Given a filetype, downloads the highest quality available audio stream for a
    YouTube video.

    :param YouTube youtube:
        A valid YouTube object.
    :param str filetype:
        Desired file format to download.
    :param str target:
        Target directory for download
    """
    audio = (
        youtube.streams.filter(only_audio=True, subtype=filetype)
        .order_by("abr")
        .last()
    )

    if audio is None:
        print("No audio only stream found. Try one of these:")
        display_streams(youtube)
        sys.exit()

    youtube.register_on_progress_callback(on_progress)

    try:
        _download(audio, target=target)
    except KeyboardInterrupt:
        sys.exit()


# --- Subcommands -------------------------------------------------------------
# ``pytube COMMAND ...`` where COMMAND is info, search, captions, streams,
# playlist or download. Data goes to stdout; progress and messages go to stderr.
# Exit status: 0 done, 1 a URL failed (the others were still tried), 2 bad
# command line, 130 interrupted (Ctrl-C), 143 terminated (SIGTERM).

_COMMANDS = ("info", "search", "captions", "streams", "playlist", "download")
_DEFAULT_RETRIES = 3
_DEFAULT_SEARCH_LIMIT = 10
_PLAYLIST_ID = re.compile(r"^(?:PL|UU|OL|LL|FL|RD)[\w-]{10,}$")
_CHANNEL_URL = re.compile(r"youtube\.com/(?:@|channel/|c/|user/|u/)")


class _CliError(Exception):
    """One URL can't be handled; the message says why and the rest go on."""


class _UsageError(Exception):
    """The command line can't be carried out at all (exit status 2)."""


class _Session:
    """What a command reports with, and how many of its URLs failed."""

    def __init__(self, quiet: bool = False):
        self.quiet = quiet
        self.failed = 0
        self._bar_drawn = False

    @property
    def status(self) -> int:
        return 1 if self.failed else 0

    def say(self, message: str) -> None:
        if not self.quiet:
            print(message, file=sys.stderr)

    def error(self, message) -> None:
        print(f"pytube: error: {message}", file=sys.stderr)

    @contextmanager
    def attempt(self, what: str):
        """Count and report a failure of ``what`` instead of stopping."""
        try:
            yield
        except Exception as err:  # one bad URL must not stop the others
            logger.debug("%s failed", what, exc_info=True)
            self.end_progress()
            self.error(f"{what}: {str(err) or type(err).__name__}")
            self.failed += 1

    def progress(self, stream, chunk: bytes, bytes_remaining: int) -> None:
        """Progress callback: a bar on stderr, and only on a terminal."""
        if self.quiet or not sys.stderr.isatty() or not stream.filesize:
            return
        received = stream.filesize - bytes_remaining
        display_progress_bar(received, stream.filesize, file=sys.stderr)
        self._bar_drawn = True

    def end_progress(self) -> None:
        if self._bar_drawn:
            sys.stderr.write("\n")
            self._bar_drawn = False


@dataclass(frozen=True)
class _Dest:
    """Where output goes: stdout, one exact file, or a directory."""

    kind: str  # "stdout", "file" or "dir"
    path: str | None = None  # None: the current directory

    def in_folder(self, folder: str | None) -> "_Dest":
        """The default directory of a playlist or channel is named after it."""
        if folder and self.kind == "dir" and self.path is None:
            return _Dest("dir", safe_filename(folder))
        return self


def _destination(output: str | None, sources: list[str]) -> _Dest:
    """What ``-o`` means for these sources.

    A path is the exact file for one video, and a directory otherwise: for
    several videos, for a playlist or channel, and for anything that is, or
    ends like, a directory. ``-`` is stdout, which holds one video.
    """
    if output is None:
        return _Dest("dir")
    single = len(sources) == 1 and _kind_of(sources[0]) == "video"
    if output == "-":
        if not single:
            raise _UsageError("-o - writes one video: give exactly one video URL")
        return _Dest("stdout")
    as_dir = output.endswith(("/", os.sep)) or os.path.isdir(output) or not single
    return _Dest("dir" if as_dir else "file", output)


def _kind_of(source: str) -> str | None:
    """"video", "playlist" or "channel"; None when it isn't a YouTube URL."""
    if _PLAYLIST_ID.match(source):
        return "playlist"
    if "youtu" not in source:
        return None
    if _CHANNEL_URL.search(source):
        return "channel"
    if "/playlist" in source:
        return "playlist"
    return "video"


def _collect_urls(arguments: list[str]) -> list[str]:
    """The URLs given, with ``-`` replaced by those on stdin.

    On stdin there is one per line; blank lines and ``#`` comments are skipped.
    """
    urls = []
    for argument in arguments:
        if argument != "-":
            urls.append(argument)
            continue
        for line in sys.stdin:
            line = line.strip()
            if line and not line.startswith("#"):
                urls.append(line)
    return urls


def _sources(args: argparse.Namespace) -> list[str]:
    sources = _collect_urls(args.urls)
    if not sources:
        raise _UsageError("no URLs given")
    return sources


def _resolve(source: str, limit: int | None):
    """The videos behind a URL, and the name of the playlist or channel.

    A video is itself. The videos of a playlist or channel are loaded as they
    are read, and at most ``limit`` of them.
    """
    kind = _kind_of(source)
    if kind == "video":
        return None, [YouTube(source)]
    if kind == "playlist":
        url = source if "/" in source else f"https://www.youtube.com/playlist?list={source}"
        container = Playlist(url)
    elif kind == "channel":
        container = Channel(source)
    else:
        raise _CliError("not a YouTube URL")
    return container.title or kind, islice(container.videos, limit)


def _each_video(session: _Session, sources: list[str], limit: int | None, action) -> None:
    """Run ``action(video, folder)`` on every video; failures are counted."""
    for source in sources:
        with session.attempt(source):
            folder, videos = _resolve(source, limit)
            for video in videos:
                with session.attempt(video.watch_url):
                    action(video, folder)


def _track_names(stream: Stream) -> set[str]:
    names = (
        stream.audio_track_name,
        stream.audio_track_name_regionalized,
        stream.audio_track_language_id,
        stream.audio_track_language_id_regionalized,
    )
    return {name.lower() for name in names if name}


def _best_audio(streams, subtype: str, track: str | None, strict: bool) -> Stream:
    """The best audio stream: of the named track (a language or its name), or
    else of the original one. Of another container if ``strict`` is False and
    there is none of ``subtype``."""
    audio = streams.filter(only_audio=True)
    if track:
        wanted = track.lower()
        audio = audio.filter(custom_filter_functions=[lambda s: wanted in _track_names(s)])
        if not audio:
            tracks = sorted(
                {
                    f"{s.audio_track_name} ({s.audio_track_language_id})"
                    for s in streams
                    if s.includes_multiple_audio_tracks
                }
            )
            raise _CliError(
                f"no audio track {track!r}; "
                f"available: {', '.join(tracks) or 'only the original'}"
            )
    else:
        audio = audio.get_default_audio_track()
    found = audio.get_audio_only(subtype)
    if found is None and not strict:
        found = audio.order_by("abr").last()
    if found is None:
        raise _CliError(f"no {subtype} audio stream")
    return found


def _pick_stream(streams, args: argparse.Namespace) -> Stream | MergedStream:
    """The stream the download options ask for; the best video by default."""
    if args.itag:
        stream = streams.get_by_itag(args.itag)
        if stream is None:
            raise _CliError(
                f"no stream with itag {args.itag}; "
                "`pytube streams URL` lists them"
            )
        return stream
    if args.audio or args.audio_format:
        subtype = args.audio_format or "mp4"
        subtype = {"m4a": "mp4"}.get(subtype, subtype)
        return _best_audio(streams, subtype, args.audio_track, strict=True)
    if not args.audio_track:
        if args.resolution:
            stream = streams.get_by_resolution(args.resolution)
        else:
            stream = streams.get_highest_resolution()
    else:
        # Only separate video and audio streams offer a choice of track.
        if args.resolution:
            video = streams.get_by_resolution(args.resolution, progressive=False)
        else:
            video = streams.get_highest_resolution(progressive=False)
        if video is None:
            stream = None
        else:
            audio = _best_audio(streams, video.subtype, args.audio_track, strict=False)
            stream = MergedStream(video, audio)
    if stream is None:
        wanted = f"resolution {args.resolution}" if args.resolution else "a video stream"
        raise _CliError(f"no stream with {wanted}; `pytube streams URL` lists them")
    return stream


def _exists_error(path: str) -> _CliError:
    return _CliError(f"{path} exists; use --force to replace it")


def _replacing(force: bool):
    """Without --force, no file is replaced, even one made since it was checked."""
    return nullcontext() if force else keeping_existing_files()


@contextmanager
def _closed_pipe_exits():
    """End on a closed pipe only after temporary files are removed."""
    previous = None
    if (
        hasattr(signal, "SIGPIPE")
        and threading.current_thread() is threading.main_thread()
    ):
        previous = signal.signal(signal.SIGPIPE, signal.SIG_IGN)
    try:
        yield
    except BrokenPipeError:
        try:  # so that the flush at exit doesn't fail on the pipe again
            os.dup2(os.open(os.devnull, os.O_WRONLY), sys.stdout.fileno())
        except (OSError, ValueError):
            pass
        raise SystemExit(141) from None
    finally:
        if previous is not None:
            signal.signal(signal.SIGPIPE, previous)


def _write_atomically(path: str, text: str, force: bool) -> None:
    """Write text to path without ever leaving half a file there."""
    if os.path.exists(path) and not force:
        raise _exists_error(path)
    directory = os.path.dirname(os.path.abspath(path))
    os.makedirs(directory, exist_ok=True)
    fd, temporary = tempfile.mkstemp(prefix=".pytube-", suffix=".part", dir=directory)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(text)
        with _replacing(force):
            move_into_place(temporary, path)
    except BaseException as err:
        if os.path.exists(temporary):
            os.remove(temporary)
        if isinstance(err, FileExistsError):
            raise _exists_error(path) from None
        raise


def _save(stream, args: argparse.Namespace, session: _Session, dest: _Dest) -> None:
    """Write the stream where ``dest`` says; never over a file without --force."""
    if dest.kind == "stdout":
        session.say(f"Downloading {stream.default_filename} to stdout")
        with _closed_pipe_exits():
            stream.stream_to_buffer(sys.stdout.buffer, max_retries=args.retries)
            sys.stdout.buffer.flush()
        session.end_progress()
        return
    if dest.kind == "file":
        directory, filename = os.path.dirname(dest.path) or None, os.path.basename(dest.path)
    else:
        directory, filename = dest.path, None
    path = stream.get_file_path(filename=filename, output_path=directory)
    if not args.force and os.path.exists(path):
        if stream.exists_at_path(path):
            session.say(f"Already downloaded: {path}")
            return
        raise _exists_error(path)
    session.say(f"Downloading {os.path.basename(path)}")
    try:
        with _replacing(args.force):
            stream.download(
                output_path=directory,
                filename=filename,
                skip_existing=False,
                max_retries=args.retries,
                atomic=True,
            )
    except FileExistsError:
        raise _exists_error(path) from None
    session.end_progress()
    session.say(f"Saved {path}")


def _cmd_download(args: argparse.Namespace, session: _Session) -> int:
    chosen = [
        name
        for name, given in (
            ("--itag", args.itag),
            ("-r", args.resolution),
            ("-a/--audio-format", args.audio or args.audio_format),
        )
        if given
    ]
    if args.itag and args.audio_track:
        chosen.append("--audio-track")
    if len(chosen) > 1:
        raise _UsageError(f"{' and '.join(chosen)} can't be used together")
    sources = _sources(args)
    dest = _destination(args.output, sources)
    if dest.kind == "stdout" and sys.stdout.isatty():
        raise _UsageError("not writing a video to a terminal: pipe it, or use -o FILE")

    def fetch(video: YouTube, folder: str | None) -> None:
        video.register_on_progress_callback(session.progress)
        stream = _pick_stream(video.streams, args)
        _save(stream, args, session, dest.in_folder(folder))

    _each_video(session, sources, args.limit, fetch)
    return session.status


def _cmd_playlist(args: argparse.Namespace, session: _Session) -> int:
    if not args.list:
        return _cmd_download(args, session)
    _each_video(
        session, _sources(args), args.limit, lambda video, folder: print(video.watch_url)
    )
    return session.status


def _cmd_info(args: argparse.Namespace, session: _Session) -> int:
    shown = 0

    def show(video: YouTube, folder: str | None) -> None:
        nonlocal shown
        published = video.publish_date
        fields = (
            ("title", video.title),
            ("author", video.author),
            ("length", video.length),
            ("views", video.views),
            ("published", published.date().isoformat() if published else None),
            ("thumbnail", video.thumbnail_url),
            ("url", video.watch_url),
            ("id", video.video_id),
        )
        lines = [f"{key}: {'-' if value is None else value}" for key, value in fields]
        print(("\n" if shown else "") + "\n".join(lines))
        shown += 1

    _each_video(session, _sources(args), args.limit, show)
    return session.status


def _stream_rows(streams) -> list[list[str]]:
    """One row per itag, container and audio track, as text."""
    streams = list(streams)
    # 'Spanish (Spain)' and 'Spanish (Latin America)' are two tracks with one
    # short name; those are listed by their full names.
    full_names: dict = {}
    for stream in streams:
        full_names.setdefault(stream.audio_track_name, set()).add(
            stream.audio_track_name_regionalized
        )
    seen = set()
    rows = []
    for stream in streams:
        key = (stream.itag, stream.mime_type, stream.audio_track_name_regionalized)
        track = stream.audio_track_name
        if len(full_names[track]) > 1:
            track = stream.audio_track_name_regionalized
        if key in seen:
            continue
        seen.add(key)
        codecs = ",".join(filter(None, (stream.video_codec, stream.audio_codec)))
        # _filesize is what the player response said: no request per stream.
        rows.append(
            [
                str(stream.itag),
                stream.mime_type,
                stream.resolution or "-",
                str(getattr(stream, "fps", None) or "-"),
                stream.abr or "-",
                codecs or "-",
                str(stream._filesize or "-"),
                track or "-",
            ]
        )
    return rows


def _cmd_streams(args: argparse.Namespace, session: _Session) -> int:
    header = ["itag", "mime_type", "res", "fps", "abr", "codecs", "bytes", "track"]
    shown = 0

    def show(video: YouTube, folder: str | None) -> None:
        nonlocal shown
        rows = _stream_rows(video.streams)
        if sys.stdout.isatty():
            table = [header, *rows]
            widths = [max(len(row[i]) for row in table) for i in range(len(header))]
            lines = [
                "  ".join(
                    cell.ljust(width) for cell, width in zip(row, widths, strict=True)
                ).rstrip()
                for row in table
            ]
            print(("\n" if shown else "") + "\n".join(lines))
        else:
            for row in rows:
                print("\t".join(row))
        shown += 1

    _each_video(session, _sources(args), args.limit, show)
    return session.status


def _cmd_captions(args: argparse.Namespace, session: _Session) -> int:
    sources = _sources(args)
    if args.output in (None, "-"):
        # Two SRT files run together are not SRT.
        if args.code and not (len(sources) == 1 and _kind_of(sources[0]) == "video"):
            raise _UsageError(
                "one video's captions fit on stdout: give one video URL, "
                "or use -o DIR/"
            )
        dest = _Dest("stdout")
    else:
        dest = _destination(args.output, sources)

    def work(video: YouTube, folder: str | None) -> None:
        captions = video.captions
        if not args.code:
            for caption in captions:
                print(f"{caption.code}\t{caption.name}")
            return
        try:
            caption = captions[args.code]
        except KeyError:
            codes = ", ".join(c.code for c in captions) or "none"
            raise _CliError(
                f"no captions with code {args.code!r}; available: {codes}"
            ) from None
        text = caption.generate_srt_captions()
        if dest.kind == "stdout":
            sys.stdout.write(text)
            return
        target = dest.in_folder(folder)
        if target.kind == "file":
            path = target.path
        else:
            name = f"{safe_filename(video.title)} ({caption.code}).srt"
            path = os.path.join(target_directory(target.path), name)
        _write_atomically(path, text, args.force)
        session.say(f"Saved {path}")

    _each_video(session, sources, args.limit, work)
    return session.status


def _collect_lengths(node, lengths: dict[str, str]) -> None:
    """Note the duration text ("12:34") of every video result in a response."""
    if isinstance(node, dict):
        renderer = node.get("videoRenderer")
        if isinstance(renderer, dict) and "lengthText" in renderer:
            lengths[renderer["videoId"]] = renderer["lengthText"].get("simpleText", "-")
        node = node.values()
    elif not isinstance(node, list):
        return
    for child in node:
        _collect_lengths(child, lengths)


class _TimedSearch(Search):
    """A search that keeps the durations the result page states, so that
    listing them doesn't take a request per video."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.lengths: dict[str, str] = {}

    def fetch_query(self, continuation=None):
        raw = super().fetch_query(continuation)
        _collect_lengths(raw, self.lengths)
        return raw


# A page may hold only Shorts or channels and still lead to more videos.
_BARREN_SEARCH_PAGES = 3


def _cmd_search(args: argparse.Namespace, session: _Session) -> int:
    search = _TimedSearch(" ".join(args.query))
    found = list(search.results or [])
    barren = 0  # pages in a row without a video
    while len(found) < args.limit and barren < _BARREN_SEARCH_PAGES:
        try:
            search.get_next_results()
        except IndexError:
            break
        more = list(search.results or [])
        barren = barren + 1 if len(more) == len(found) else 0
        found = more
    if len(found) < args.limit and barren >= _BARREN_SEARCH_PAGES:
        print(
            f"Stopped after {barren} pages with no videos; there may be more.",
            file=sys.stderr,
        )
    for video in found[: args.limit]:
        with session.attempt(video.watch_url):
            title = " ".join(video.title.split())
            print(f"{video.watch_url}\t{title}\t{search.lengths.get(video.video_id, '-')}")
    return session.status


def _positive(text: str) -> int:
    number = int(text)
    if number < 1:
        raise argparse.ArgumentTypeError("must be 1 or more")
    return number


def _command_parsers() -> dict[str, argparse.ArgumentParser]:
    common = argparse.ArgumentParser(add_help=False)
    noise = common.add_mutually_exclusive_group()
    noise.add_argument(
        "-q", "--quiet", action="store_true", help="print nothing but errors"
    )
    noise.add_argument(
        "-v",
        "--verbose",
        action="count",
        default=0,
        help="log what pytube does to stderr; twice, in full detail",
    )
    common.add_argument(
        "--logfile", help="write the full log to this file, with or without -v"
    )

    parsers: dict[str, argparse.ArgumentParser] = {}

    def command(name: str, summary: str, limit: int | None = None) -> argparse.ArgumentParser:
        sub = argparse.ArgumentParser(
            prog=f"pytube {name}", description=summary, parents=[common]
        )
        sub.set_defaults(command=name)
        sub.add_argument(
            "-n", "--limit", type=_positive, default=limit, metavar="N",
            help="at most N results, or videos of a playlist or channel",
        )
        parsers[name] = sub
        return sub

    def urls(sub: argparse.ArgumentParser) -> None:
        sub.add_argument(
            "urls", nargs="+", metavar="URL",
            help="a video, playlist or channel URL; - reads URLs from stdin, "
            "one per line (# starts a comment)",
        )

    def output(sub: argparse.ArgumentParser, what: str) -> None:
        sub.add_argument(
            "-o", "--output", metavar="PATH",
            help=f"{what}: a file, a directory, or - for stdout",
        )
        sub.add_argument(
            "--force", action="store_true", help="replace a file that already exists"
        )

    def download_options(sub: argparse.ArgumentParser) -> None:
        urls(sub)
        output(sub, "where to save")
        sub.add_argument("--itag", type=int, help="the stream with this itag")
        sub.add_argument(
            "-r", "--resolution", help="the best video of this resolution, such as 720p"
        )
        sub.add_argument("-a", "--audio", action="store_true", help="the audio only")
        sub.add_argument(
            "--audio-format", metavar="EXT",
            help="the audio only, in this container (mp4, m4a or webm; default mp4)",
        )
        sub.add_argument(
            "--audio-track", metavar="LANG",
            help="the audio of this language or track name, such as es or Spanish; "
            "default is the original track",
        )
        sub.add_argument(
            "--retries", type=int, default=_DEFAULT_RETRIES, metavar="N",
            help=f"retry a download that timed out N times (default {_DEFAULT_RETRIES})",
        )

    urls(command("info", "print a video's title, author, length, views and more"))
    streams = command(
        "streams", "list a video's streams: a table on a terminal, else tab separated"
    )
    urls(streams)
    captions = command("captions", "list a video's captions, or print one as SRT")
    urls(captions)
    captions.add_argument("-c", "--code", help="the caption code to print as SRT")
    output(captions, "where to write the SRT (default stdout)")
    download_options(
        command("download", "download videos; playlists and channels are downloaded whole")
    )
    playlist = command("playlist", "download a playlist or channel, or list its videos")
    download_options(playlist)
    playlist.add_argument(
        "--list", action="store_true", help="print the video URLs, download nothing"
    )
    search = command(
        "search",
        "search YouTube: url, title and duration, tab separated",
        _DEFAULT_SEARCH_LIMIT,
    )
    search.add_argument("query", nargs="+", help="the words to search for")
    return parsers


_HANDLERS = {
    "info": _cmd_info,
    "search": _cmd_search,
    "captions": _cmd_captions,
    "streams": _cmd_streams,
    "playlist": _cmd_playlist,
    "download": _cmd_download,
}


@contextmanager
def _logging(args: argparse.Namespace):
    """Log to stderr (warnings; -v info; -vv debug; -q errors) and, with
    --logfile, everything to that file."""
    log = logging.getLogger("pytube")
    levels = {0: logging.WARNING, 1: logging.INFO}
    stderr_level = logging.ERROR if args.quiet else levels.get(args.verbose, logging.DEBUG)
    formatter = logging.Formatter(
        "[%(asctime)s] %(levelname)s in %(module)s: %(message)s", datefmt="%H:%M:%S"
    )
    handlers = [logging.StreamHandler(sys.stderr)]
    handlers[0].setLevel(stderr_level)
    if args.logfile:
        handlers.append(logging.FileHandler(args.logfile, encoding="utf-8"))
        handlers[1].setLevel(logging.DEBUG)
    previous = log.level
    log.setLevel(min(handler.level for handler in handlers))
    for handler in handlers:
        handler.setFormatter(formatter)
        log.addHandler(handler)
    try:
        yield
    finally:
        for handler in handlers:
            log.removeHandler(handler)
            handler.close()
        log.setLevel(previous)


def run(argv: list[str]) -> int:
    """Run a subcommand, ``argv`` being the command word and its arguments.

    :returns: the exit status.
    """
    try:
        # Intermixed, so that URLs may come after options: `download -o out URL URL`.
        args = _command_parsers()[argv[0]].parse_intermixed_args(argv[1:])
    except SystemExit as done:  # --help (0) or a usage error (2)
        return done.code
    session = _Session(args.quiet)
    try:
        with _logging(args):
            return _HANDLERS[args.command](args, session)
    except _UsageError as err:
        session.error(err)
        return 2
    except KeyboardInterrupt:
        session.end_progress()
        return 130


def _install_signal_handlers() -> None:
    """SIGTERM exits like Ctrl-C does, cleaning up its temporary files, and a
    closed pipe (``| head``) ends the process quietly."""
    signal.signal(signal.SIGTERM, lambda signum, frame: sys.exit(143))
    if hasattr(signal, "SIGPIPE"):
        signal.signal(signal.SIGPIPE, signal.SIG_DFL)


if __name__ == "__main__":
    main()
