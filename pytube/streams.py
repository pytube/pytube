"""
This module contains a container for stream manifest data.

A container object for the media stream (video only / audio only / video+audio
combined). This was referred to as ``Video`` in the legacy pytube version, but
has been renamed to accommodate DASH (which serves the audio and video
separately).
"""
import logging
import os
import stat
import tempfile
from collections.abc import Iterator
from datetime import UTC, datetime
from math import ceil
from typing import BinaryIO
from urllib.error import HTTPError
from urllib.parse import parse_qs

from pytube import extract, request, sabr
from pytube.helpers import safe_filename, target_directory
from pytube.itags import get_format_profile
from pytube.monostate import Monostate

logger = logging.getLogger(__name__)


def _size_in_units(size_bytes, power: int) -> float:
    """Convert a size in bytes to KB (power=1), MB (2) or GB (3), rounded up to 3 places."""
    return float(ceil(float(size_bytes) / 1024 ** power * 1000) / 1000)


class Stream:
    """Container for stream manifest data."""

    def __init__(
        self, stream: dict, monostate: Monostate
    ):
        """Construct a :class:`Stream <Stream>`.

        :param dict stream:
            The unscrambled data extracted from YouTube.
        :param dict monostate:
            Dictionary of data shared across all instances of
            :class:`Stream <Stream>`.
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

        Takes request.stream's ``timeout`` and ``max_retries``.
        """
        if self.is_sabr:
            return sabr.download(self._sabr, self._sabr_format, **kwargs)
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
    ) -> str:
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
            (optional) Download to a temporary ``.part`` file and move into place
            only after completion, removing the partial file on error. Defaults
            to False.
        :type atomic: bool
        :returns:
            Path to the saved video
        :rtype: str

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

        bytes_remaining = self.filesize
        logger.debug(f'downloading ({self.filesize} total bytes) file to {file_path}')

        def _write_stream(fh: BinaryIO) -> None:
            nonlocal bytes_remaining
            try:
                for chunk in self._chunks(
                    timeout=timeout,
                    max_retries=max_retries
                ):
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
                for chunk in request.seq_stream(
                    self.url,
                    timeout=timeout,
                    max_retries=max_retries
                ):
                    # reduce the (bytes) remainder by the length of the chunk.
                    bytes_remaining -= len(chunk)
                    # send to the on_progress callback.
                    self.on_progress(chunk, fh, bytes_remaining)

        if not atomic:
            with open(file_path, "wb") as fh:
                _write_stream(fh)
            self.on_complete(file_path)
            return file_path

        existing_mode: int | None = None
        if os.path.exists(file_path):
            try:
                existing_mode = stat.S_IMODE(os.stat(file_path).st_mode)
            except OSError:
                existing_mode = None

        dest_dir = os.path.dirname(file_path) or "."
        fd, write_path = tempfile.mkstemp(
            prefix=".pytube-",
            suffix=".part",
            dir=dest_dir,
        )
        try:
            if existing_mode is not None and hasattr(os, "fchmod"):
                os.fchmod(fd, existing_mode)
            with os.fdopen(fd, "wb") as fh:
                fd = None
                _write_stream(fh)
            if self.filesize and bytes_remaining != 0:
                raise OSError(
                    f"incomplete download: {bytes_remaining} bytes remaining"
                )
            os.replace(write_path, file_path)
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
        return (
            os.path.isfile(file_path)
            and os.path.getsize(file_path) == self.filesize
        )

    def stream_to_buffer(self, buffer: BinaryIO) -> None:
        """Write the media stream to buffer

        :rtype: io.BytesIO buffer
        """
        bytes_remaining = self.filesize
        logger.info(
            "downloading (%s total bytes) file to buffer", self.filesize,
        )

        for chunk in self._chunks():
            # reduce the (bytes) remainder by the length of the chunk.
            bytes_remaining -= len(chunk)
            # send to the on_progress callback.
            self.on_progress(chunk, buffer, bytes_remaining)
        self.on_complete(None)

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
        if self._monostate.on_progress:
            self._monostate.on_progress(self, chunk, bytes_remaining)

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
