"""
This module contains a container for stream manifest data.

A container object for the media stream (video only / audio only / video+audio
combined). This was referred to as ``Video`` in the legacy pytube version, but
has been renamed to accommodate DASH (which serves the audio and video
separately).
"""
import base64
import contextlib
import errno
import logging
import os
import stat
import tempfile
import uuid
from collections.abc import Callable, Iterator
from datetime import UTC, datetime
from math import ceil
from typing import BinaryIO
from urllib.error import HTTPError
from urllib.parse import parse_qs

from pytube import extract, request, sabr
from pytube.helpers import move_into_place, safe_filename, target_directory
from pytube.itags import get_format_profile
from pytube.monostate import Monostate

logger = logging.getLogger(__name__)

# Bytes asked for at a time by a download that can be interrupted.
_INTERRUPTIBLE_RANGE_SIZE = 1024 * 1024


def _split(chunks: Iterator[bytes], size: int) -> Iterator[bytes]:
    """The bytes of ``chunks``, in pieces of at most ``size``."""
    for chunk in chunks:
        for start in range(0, len(chunk), size):
            yield chunk[start:start + size]


def _new_file_mode(directory: str) -> int:
    """The mode a new file in ``directory`` gets from the umask.

    Reading the umask means changing it, for every thread of the process, so
    an empty file is made and looked at instead.
    """
    path = os.path.join(directory, f".pytube-{uuid.uuid4().hex}.part")
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o666)
    try:
        return stat.S_IMODE(os.fstat(fd).st_mode)
    finally:
        os.close(fd)
        os.remove(path)


def _check_replaceable(file_path: str) -> None:
    """Refuse to replace an existing file that isn't writable.

    Replacing a file is governed by the directory's permissions only, so a
    read-only file has to be looked for. Files with no write bit count as
    read-only even for root, which os.access lets through.
    """
    if not os.path.exists(file_path):
        return
    if (
        not os.access(file_path, os.W_OK)
        or not os.stat(file_path).st_mode & 0o222
    ):
        raise PermissionError(errno.EACCES, os.strerror(errno.EACCES), file_path)


def _copy_acl(source: str, fd: int) -> None:
    """Give the open file the POSIX access ACL of ``source``, if it has one.

    Linux keeps it in an extended attribute. It holds restrictions, such as a
    named user refused, that the mode bits don't show.
    """
    if not hasattr(os, "getxattr"):
        return
    try:
        acl = os.getxattr(source, "system.posix_acl_access")
    except OSError:  # no file yet, no ACL, or a filesystem without them
        return
    os.setxattr(fd, "system.posix_acl_access", acl)


def _size_in_units(size_bytes, power: int) -> float:
    """Convert a size in bytes to KB (power=1), MB (2) or GB (3), rounded up to 3 places."""
    return float(ceil(float(size_bytes) / 1024 ** power * 1000) / 1000)


def _to_int(value) -> int | None:
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _parse_xtags(xtags: str | None) -> dict[str, str]:
    """Read the tags of ``xtags``, which is base64 of a protobuf of them.

    Each tag is a message of field 1, holding its name (field 1) and value
    (field 2), such as ``drc=1`` or ``acont=original``. Reading stops at
    anything unexpected.
    """
    if not xtags:
        return {}
    try:
        data = base64.urlsafe_b64decode(xtags + '=' * (-len(xtags) % 4))
    except ValueError:
        return {}
    tags: dict[str, str] = {}
    pos = 0
    try:
        # Lengths here are always under 128, so one byte each.
        while pos < len(data) and data[pos] == 0x0a:
            entry = data[pos + 2:pos + 2 + data[pos + 1]]
            pos += 2 + data[pos + 1]
            name_end = 2 + entry[1]
            value_end = name_end + 2 + entry[name_end + 1]
            tags[entry[2:name_end].decode()] = entry[name_end + 2:value_end].decode()
    except (IndexError, UnicodeDecodeError):
        pass
    return tags


class Stream:
    """Container for stream manifest data."""

    def __init__(
        self,
        stream: dict,
        monostate: Monostate,
        po_token: str | None = None,
        video_playback_ustreamer_config: str | None = None,
    ):
        """Construct a :class:`Stream <Stream>`.

        :param dict stream:
            The unscrambled data extracted from YouTube.
        :param dict monostate:
            Dictionary of data shared across all instances of
            :class:`Stream <Stream>`.
        :param str po_token:
            (optional) The PO token the stream's url was made with.
        :param str video_playback_ustreamer_config:
            (optional) The ``videoPlaybackUstreamerConfig`` of the player
            response the stream came from.
        """
        # A dictionary shared between all instances of :class:`Stream <Stream>`
        # (Borg pattern).
        self._monostate = monostate

        # Signed download url. A format served only through SABR has none:
        # it is downloaded by talking to the video's SABR server instead.
        self.url = stream.get("url")
        self.is_sabr: bool = "sabr" in stream
        if self.is_sabr:
            self._sabr: sabr.SabrSource = stream["sabr"]
            self._sabr_format = sabr.FormatId.from_format(stream)
        self.itag = int(
            stream["itag"]
        )  # stream format id (youtube nomenclature)

        # set type and codec info

        # 'video/webm; codecs="vp8, vorbis"' -> 'video/webm', ['vp8', 'vorbis']
        self.mime_type, self.codecs = extract.mime_type_codec(stream["mimeType"])

        # 'video/webm' -> 'video', 'webm'
        self.type, self.subtype = self.mime_type.split("/")

        # ['vp8', 'vorbis'] -> video_codec: vp8, audio_codec: vorbis. DASH
        # streams return NoneType for audio/video depending.
        self.video_codec, self.audio_codec = self.parse_codecs()

        self.is_otf: bool = stream["is_otf"]
        self.bitrate: int | None = stream.get("bitrate")

        # filesize in bytes
        self._filesize: int | None = int(stream.get('contentLength', 0))
        content_length = stream.get('contentLength', 0)
        # filesize in kilobytes, megabytes and gigabytes
        self._filesize_kb: float | None = _size_in_units(content_length, 1)
        self._filesize_mb: float | None = _size_in_units(content_length, 2)
        self._filesize_gb: float | None = _size_in_units(content_length, 3)

        # Additional information about the stream format, such as resolution,
        # frame rate, and whether the stream is live (HLS) or 3D.
        itag_profile = get_format_profile(self.itag)
        self.is_dash = itag_profile["is_dash"]
        self.abr = itag_profile["abr"]  # average bitrate (audio streams only)
        if 'fps' in stream:
            self.fps = stream['fps']  # Video streams only
        self.resolution = itag_profile[
            "resolution"
        ]  # resolution (e.g.: "480p")
        self.is_3d = itag_profile["is_3d"]
        self.is_hdr = itag_profile["is_hdr"]
        self.is_live = itag_profile["is_live"]

        self.po_token = po_token
        self.video_playback_ustreamer_config = video_playback_ustreamer_config
        self.xtags: str | None = stream.get('xtags')
        self.width: int | None = stream.get('width')  # Video streams only
        self.height: int | None = stream.get('height')  # Video streams only
        # Duration and modification time (microseconds since the epoch), as
        # YouTube gives them as strings.
        self.durationMs: int | None = _to_int(stream.get('approxDurationMs'))
        self.last_Modified: int | None = _to_int(stream.get('lastModified'))
        # Dynamic range compression: the same itag is also served with
        # louder quiet parts.
        tags = _parse_xtags(self.xtags)
        self.is_drc: bool = bool(stream.get('isDrc')) or tags.get('drc') == '1'

        # Videos dubbed into several languages have an audio stream per
        # track, all with the same itag. Only those say which track it is.
        audio_track = stream.get('audioTrack') or {}
        self.includes_multiple_audio_tracks: bool = bool(audio_track)
        display_name = audio_track.get('displayName')
        track_id = audio_track.get('id')
        # 'English (United States) original' -> 'English'
        self.audio_track_name: str | None = (
            display_name.split(' (')[0].split(' original')[0].strip()
            if display_name else None
        )
        self.audio_track_name_regionalized: str | None = display_name
        # 'en-US.4' -> 'en'
        self.audio_track_language_id_regionalized: str | None = (
            track_id.split('.')[0] if track_id else None
        )
        self.audio_track_language_id: str | None = (
            track_id.split('.')[0].split('-')[0] if track_id else None
        )
        # YouTube marks the track in the viewer's language as the default,
        # which isn't the original one: the original says so in its xtags
        # (acont=original), or else in its name.
        self._audio_is_default: bool = audio_track.get('audioIsDefault', True)
        self._audio_content: str | None = tags.get('acont')
        if 'acont' in tags:
            self.is_default_audio_track: bool = tags['acont'] == 'original'
        elif display_name:
            self.is_default_audio_track = 'original' in display_name.lower()
        else:
            self.is_default_audio_track = True

    @property
    def is_adaptive(self) -> bool:
        """Whether the stream is DASH.

        :rtype: bool
        """
        # if codecs has two elements (e.g.: ['vp8', 'vorbis']): 2 % 2 = 0
        # if codecs has one element (e.g.: ['vp8']) 1 % 2 = 1
        return bool(len(self.codecs) % 2)

    @property
    def is_progressive(self) -> bool:
        """Whether the stream is progressive.

        :rtype: bool
        """
        return not self.is_adaptive

    @property
    def includes_audio_track(self) -> bool:
        """Whether the stream only contains audio.

        :rtype: bool
        """
        return self.is_progressive or self.type == "audio"

    @property
    def includes_video_track(self) -> bool:
        """Whether the stream only contains video.

        :rtype: bool
        """
        return self.is_progressive or self.type == "video"

    def parse_codecs(self) -> tuple[str | None, str | None]:
        """Get the video/audio codecs from list of codecs.

        Parse a variable length sized list of codecs and returns a
        constant two element tuple, with the video codec as the first element
        and audio as the second. Returns None if one is not available
        (adaptive only).

        :rtype: tuple
        :returns:
            A two element tuple with audio and video codecs.

        """
        video = None
        audio = None
        if not self.is_adaptive:
            video, audio = self.codecs
        elif self.includes_video_track:
            video = self.codecs[0]
        elif self.includes_audio_track:
            audio = self.codecs[0]
        return video, audio

    @property
    def filesize(self) -> int:
        """File size of the media stream in bytes.

        :rtype: int
        :returns:
            Filesize (in bytes) of the stream.
        """
        if self._filesize == 0 and not self.is_sabr:
            try:
                self._filesize = request.filesize(self.url)
            except HTTPError as e:
                if e.code != 404:
                    raise
                self._filesize = request.seq_filesize(self.url)
        return self._filesize

    @property
    def filesize_kb(self) -> float:
        """File size of the media stream in kilobytes.

        :rtype: float
        :returns:
            Rounded filesize (in kilobytes) of the stream.
        """
        if self._filesize_kb == 0 and not self.is_sabr:
            try:
                self._filesize_kb = _size_in_units(request.filesize(self.url), 1)
            except HTTPError as e:
                if e.code != 404:
                    raise
                self._filesize_kb = _size_in_units(
                    request.seq_filesize(self.url), 1
                )
        return self._filesize_kb

    @property
    def filesize_mb(self) -> float:
        """File size of the media stream in megabytes.

        :rtype: float
        :returns:
            Rounded filesize (in megabytes) of the stream.
        """
        if self._filesize_mb == 0 and not self.is_sabr:
            try:
                self._filesize_mb = _size_in_units(request.filesize(self.url), 2)
            except HTTPError as e:
                if e.code != 404:
                    raise
                self._filesize_mb = _size_in_units(
                    request.seq_filesize(self.url), 2
                )
        return self._filesize_mb

    @property
    def filesize_gb(self) -> float:
        """File size of the media stream in gigabytes.

        :rtype: float
        :returns:
            Rounded filesize (in gigabytes) of the stream.
        """
        if self._filesize_gb == 0 and not self.is_sabr:
            try:
                self._filesize_gb = _size_in_units(request.filesize(self.url), 3)
            except HTTPError as e:
                if e.code != 404:
                    raise
                self._filesize_gb = _size_in_units(
                    request.seq_filesize(self.url), 3
                )
        return self._filesize_gb

    @property
    def title(self) -> str:
        """Get title of video

        :rtype: str
        :returns:
            Youtube video title
        """
        return self._monostate.title or "Unknown YouTube Video Title"

    @property
    def filesize_approx(self) -> int:
        """Get approximate filesize of the video

        Falls back to HTTP call if there is not sufficient information to approximate

        :rtype: int
        :returns: size of video in bytes
        """
        if self._monostate.duration and self.bitrate:
            bits_in_byte = 8
            return int(
                (self._monostate.duration * self.bitrate) / bits_in_byte
            )

        return self.filesize

    @property
    def expiration(self) -> datetime:
        url = self._sabr.url if self.is_sabr else self.url
        expire = parse_qs(url.split("?")[1])["expire"][0]
        # Naive UTC datetime, as before; utcfromtimestamp() is deprecated.
        return datetime.fromtimestamp(int(expire), UTC).replace(
            tzinfo=None
        )

    @property
    def default_filename(self) -> str:
        """Generate filename based on the video title.

        :rtype: str
        :returns:
            An os file system compatible filename.
        """
        filename = safe_filename(self.title)
        return f"{filename}.{self.subtype}"

    def _chunks(self, **kwargs) -> Iterator[bytes]:
        """The bytes of the stream's file, in order.

        Takes request.stream's ``timeout``, ``max_retries`` and
        ``range_size``; SABR picks its own request sizes.
        """
        if self.is_sabr:
            size = kwargs.pop('range_size', None) or request.default_range_size
            return _split(
                sabr.download(self._sabr, self._sabr_format, **kwargs), size
            )
        return request.stream(self.url, **kwargs)

    def download(
        self,
        output_path: str | None = None,
        filename: str | None = None,
        filename_prefix: str | None = None,
        skip_existing: bool = True,
        timeout: int | None = None,
        max_retries: int | None = 0,
        atomic: bool = False,
        interrupt_checker: Callable[[], bool] | None = None,
    ) -> str | None:
        """Write the media stream to disk.

        :param output_path:
            (optional) Output path for writing media file. If one is not
            specified, defaults to the current working directory.
        :type output_path: str or None
        :param filename:
            (optional) Output filename (stem only) for writing media file.
            If one is not specified, the default filename is used.
        :type filename: str or None
        :param filename_prefix:
            (optional) A string that will be prepended to the filename.
            For example a number in a playlist or the name of a series.
            If one is not specified, nothing will be prepended
            This is separate from filename so you can use the default
            filename but still add a prefix.
        :type filename_prefix: str or None
        :param skip_existing:
            (optional) Skip existing files, defaults to True
        :type skip_existing: bool
        :param timeout:
            (optional) Request timeout length in seconds. Uses system default.
        :type timeout: int
        :param max_retries:
            (optional) Number of retries to attempt after socket timeout. Defaults to 0.
        :type max_retries: int
        :param atomic:
            (optional) Every download is written to a temporary ``.part`` file
            and moved into place only once all of it has arrived, so one that
            fails leaves no file and an existing file is kept. With True, a
            symlink or a read-only file at the path is replaced; by default the
            link is written through and a read-only file is refused.
        :type atomic: bool
        :param interrupt_checker:
            (optional) A function called before each chunk is written. If it
            returns True the download stops, the partly written file is
            removed, ``on_complete`` is not called and None is returned.
        :type interrupt_checker: callable or None
        :returns:
            Path to the saved video, or None if the download was interrupted
        :rtype: str or None

        """
        file_path = self.get_file_path(
            filename=filename,
            output_path=output_path,
            filename_prefix=filename_prefix,
        )

        if skip_existing and self.exists_at_path(file_path):
            logger.debug(f'file {file_path} already exists, skipping')
            self.on_complete(file_path)
            return file_path

        if interrupt_checker and interrupt_checker():
            return None

        bytes_remaining = self.filesize
        logger.debug(f'downloading ({self.filesize} total bytes) file to {file_path}')
        # A chunk is a whole range request, so smaller ranges let the
        # interrupt checker be asked more often.
        range_kwargs = (
            {'range_size': _INTERRUPTIBLE_RANGE_SIZE} if interrupt_checker else {}
        )

        by_segments = False

        def _write_stream(fh: BinaryIO) -> bool:
            """Write the chunks; False if interrupt_checker stopped it."""
            nonlocal bytes_remaining, by_segments
            try:
                for chunk in self._chunks(
                    timeout=timeout,
                    max_retries=max_retries,
                    **range_kwargs,
                ):
                    if interrupt_checker and interrupt_checker():
                        return False
                    # reduce the (bytes) remainder by the length of the chunk.
                    bytes_remaining -= len(chunk)
                    # send to the on_progress callback.
                    self.on_progress(chunk, fh, bytes_remaining)
            except HTTPError as e:
                if e.code != 404:
                    raise
                # seq_stream restarts at sequence 0; discard any partial bytes.
                fh.seek(0)
                fh.truncate()
                bytes_remaining = self.filesize
                by_segments = True
                for chunk in request.seq_stream(
                    self.url,
                    timeout=timeout,
                    max_retries=max_retries,
                    **range_kwargs,
                ):
                    if interrupt_checker and interrupt_checker():
                        return False
                    # reduce the (bytes) remainder by the length of the chunk.
                    bytes_remaining -= len(chunk)
                    # send to the on_progress callback.
                    self.on_progress(chunk, fh, bytes_remaining)
            return True

        # A pipe or a device takes the bytes as they come: there is no file
        # there to leave broken, and nothing that could take its place.
        if os.path.exists(file_path) and not (
            os.path.isfile(file_path) or os.path.isdir(file_path)
        ):
            with open(file_path, "wb") as fh:
                completed = _write_stream(fh)
            if not completed:
                return None
            self.on_complete(file_path)
            return file_path

        # Otherwise nothing reaches the destination until all of it has
        # arrived: a download that fails leaves no broken file, and a file
        # already there stays as it was.
        destination = file_path
        if not atomic:
            # As writing into the file would: through a link, and not over a
            # file that refuses it.
            destination = os.path.realpath(file_path)
            _check_replaceable(destination)

        dest_dir = os.path.dirname(destination) or "."
        # mkstemp makes 0600 files, which the partial download stays. Once
        # whole, a new file gets the mode any new file there would, and an
        # existing one keeps its own.
        try:
            final_mode = stat.S_IMODE(os.stat(destination).st_mode)
        except OSError:
            final_mode = _new_file_mode(dest_dir)

        fd, write_path = tempfile.mkstemp(
            prefix=".pytube-",
            suffix=".part",
            dir=dest_dir,
        )
        try:
            with os.fdopen(fd, "wb") as fh:
                fd = None
                completed = _write_stream(fh)
                if completed and hasattr(os, "fchmod"):
                    if not atomic:
                        # Its owner may have changed it while we downloaded.
                        _check_replaceable(destination)
                        with contextlib.suppress(FileNotFoundError):
                            final_mode = stat.S_IMODE(os.stat(destination).st_mode)
                    os.fchmod(fh.fileno(), final_mode)
                    if not atomic:
                        _copy_acl(destination, fh.fileno())
            if not completed:
                os.remove(write_path)
                return None
            # Segments say how many they are, which counts for more than a size.
            if self.filesize and bytes_remaining != 0 and not by_segments:
                raise OSError(
                    f"incomplete download: {bytes_remaining} bytes remaining"
                )
            move_into_place(write_path, destination)
        except BaseException:
            if fd is not None:
                try:
                    os.close(fd)
                except OSError:
                    pass
            try:
                if os.path.exists(write_path):
                    os.remove(write_path)
            except OSError as cleanup_err:
                logger.warning(
                    "failed to remove temporary download file %s: %s",
                    write_path,
                    cleanup_err,
                )
            raise
        self.on_complete(file_path)
        return file_path

    def get_file_path(
        self,
        filename: str | None = None,
        output_path: str | None = None,
        filename_prefix: str | None = None,
    ) -> str:
        if not filename:
            filename = self.default_filename
        if filename_prefix:
            filename = f"{filename_prefix}{filename}"
        return os.path.join(target_directory(output_path), filename)

    def exists_at_path(self, file_path: str) -> bool:
        # SABR can't ask for a size YouTube didn't give, and 0 would pass an
        # empty file off as the whole stream.
        if self.is_sabr and not self.filesize:
            return False
        return (
            os.path.isfile(file_path)
            and os.path.getsize(file_path) == self.filesize
        )

    def stream_to_buffer(self, buffer: BinaryIO, max_retries: int = 0) -> None:
        """Write the media stream to buffer

        :param int max_retries:
            (optional) Times to try a failed request again. Defaults to 0.
        :rtype: io.BytesIO buffer
        """
        logger.info(
            "downloading (%s total bytes) file to buffer", self.filesize,
        )
        bytes_remaining = self.filesize
        for chunk in self._read_chunks(max_retries=max_retries):
            bytes_remaining -= len(chunk)
            # writes the chunk, then calls the on_progress callback.
            self.on_progress(chunk, buffer, bytes_remaining)
        self.on_complete(None)

    def _read_chunks(
        self, chunk_size: int | None = None, max_retries: int = 0
    ) -> Iterator[bytes]:
        """The media stream's bytes, over range requests or, for a segmented
        stream, in sequence."""
        sent = False
        retries = {'max_retries': max_retries} if max_retries else {}
        try:
            for chunk in self._chunks(range_size=chunk_size, **retries):
                sent = True
                yield chunk
        except HTTPError as e:
            # Segmented streams answer 404 to a plain range request. They
            # can only be read from the start, so not once chunks went out.
            if e.code != 404 or sent or self.is_sabr:
                raise
            yield from request.seq_stream(
                self.url, range_size=chunk_size, **retries
            )

    def iter_chunks(self, chunk_size: int | None = None) -> Iterator[bytes]:
        """Iterate over the media stream's bytes without writing a file.

        The ``on_progress`` callback is called for each chunk and
        ``on_complete`` (with no file path) once the last one is read.

        :param int chunk_size:
            (optional) Size in bytes of each request, so of each chunk at
            most. Defaults to 9 MiB.
        :rtype: Iterator[bytes]
        """
        if chunk_size is not None and chunk_size <= 0:
            raise ValueError('chunk_size must be a positive number of bytes')
        bytes_remaining = self.filesize
        for chunk in self._read_chunks(chunk_size):
            bytes_remaining -= len(chunk)
            self.on_progress_for_chunks(chunk, bytes_remaining)
            yield chunk
        self.on_complete(None)

    def on_progress_for_chunks(self, chunk: bytes, bytes_remaining: int):
        """Call the ``on_progress`` callback, if there is one, for a chunk.

        :param bytes chunk:
            Segment of media file binary data.
        :param int bytes_remaining:
            The delta between the total file size in bytes and amount already
            downloaded.
        """
        if self._monostate.on_progress:
            self._monostate.on_progress(self, chunk, bytes_remaining)

    def on_progress(
        self, chunk: bytes, file_handler: BinaryIO, bytes_remaining: int
    ):
        """On progress callback function.

        This function writes the binary data to the file, then checks if an
        additional callback is defined in the monostate. This is exposed to
        allow things like displaying a progress bar.

        :param bytes chunk:
            Segment of media file binary data, not yet written to disk.
        :param file_handler:
            The file handle where the media is being written to.
        :type file_handler:
            :py:class:`io.BufferedWriter`
        :param int bytes_remaining:
            The delta between the total file size in bytes and amount already
            downloaded.

        :rtype: None

        """
        file_handler.write(chunk)
        logger.debug("download remaining: %s", bytes_remaining)
        self.on_progress_for_chunks(chunk, bytes_remaining)

    def on_complete(self, file_path: str | None):
        """On download complete handler function.

        :param file_path:
            The file handle where the media is being written to.
        :type file_path: str

        :rtype: None

        """
        logger.debug("download finished")
        on_complete = self._monostate.on_complete
        if on_complete:
            logger.debug("calling on_complete callback %s", on_complete)
            on_complete(self, file_path)

    def __repr__(self) -> str:
        """Printable object representation.

        :rtype: str
        :returns:
            A string representation of a :class:`Stream <Stream>` object.
        """
        parts = ['itag="{s.itag}"', 'mime_type="{s.mime_type}"']
        if self.includes_video_track:
            parts.extend(['res="{s.resolution}"', 'fps="{s.fps}fps"'])
            if not self.is_adaptive:
                parts.extend(
                    ['vcodec="{s.video_codec}"', 'acodec="{s.audio_codec}"',]
                )
            else:
                parts.extend(['vcodec="{s.video_codec}"'])
        else:
            parts.extend(['abr="{s.abr}"', 'acodec="{s.audio_codec}"'])
        parts.extend(['progressive="{s.is_progressive}"', 'type="{s.type}"'])
        return f"<Stream: {' '.join(parts).format(s=self)}>"
