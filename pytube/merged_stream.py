"""A video stream and an audio stream downloaded together and merged.

YouTube serves most resolutions, and with some clients every resolution, as
separate video-only and audio-only ("adaptive" or DASH) streams. A
:class:`MergedStream` downloads one of each and joins them into a single
file with ffmpeg, so it can be used in place of a progressive
:class:`Stream <pytube.Stream>`.
"""
import copy
import errno
import hashlib
import logging
import os
import shutil
import subprocess  # nosec
import tempfile
from collections.abc import Callable
from datetime import datetime
from typing import BinaryIO

from pytube import exceptions
from pytube.helpers import move_into_place, safe_filename, target_directory
from pytube.streams import Stream, _size_in_units

logger = logging.getLogger(__name__)


# ffmpeg muxer for each container, so the output name needn't have an extension
_MUXERS = {'mkv': 'matroska'}


class _PartMonostate:
    """A stream's shared state, but with no on_complete callback.

    Progress is reported through the YouTube object's current on_progress
    callback; completion is reported once, for the merged file.
    """

    on_complete = None

    def __init__(self, monostate):
        self._monostate = monostate

    def __getattr__(self, name):
        return getattr(self._monostate, name)


def _part(stream: Stream) -> Stream:
    """A copy of the stream that doesn't report completion when downloaded."""
    part = copy.copy(stream)
    part._monostate = _PartMonostate(stream._monostate)
    return part


def _check_replaceable(file_path: str) -> None:
    """Refuse to replace an existing file that isn't writable.

    Stream.download writes into the file, which a read-only file refuses;
    a merge replaces it, which only the directory's permissions govern, so
    the check is made here. Files with no write bit count as read-only even
    for root, which os.access lets through.
    """
    if not os.path.exists(file_path):
        return
    if (
        not os.access(file_path, os.W_OK)
        or not os.stat(file_path).st_mode & 0o222
    ):
        raise PermissionError(errno.EACCES, os.strerror(errno.EACCES), file_path)


def ffmpeg_path() -> str | None:
    """Return the path of the ffmpeg executable, or None if it isn't found."""
    return shutil.which('ffmpeg')


def ffprobe_path() -> str | None:
    """Return the path of the ffprobe executable, or None if it isn't found."""
    return shutil.which('ffprobe')


# Written into the merged file's comment tag, so a later download can tell
# whether an existing file is this exact merge.
_TAG_PREFIX = 'pytube-merge '


class MergedStream:
    """A video-only stream and an audio-only stream, merged on download.

    It has the :class:`Stream <pytube.Stream>` interface for describing and
    downloading a video, so it can be used where a progressive stream would
    be. There is no single ``url``: use ``video_stream.url`` and
    ``audio_stream.url``.
    """

    is_progressive = False
    is_adaptive = True
    includes_audio_track = True
    includes_video_track = True
    type = 'video'

    def __init__(self, video_stream: Stream, audio_stream: Stream):
        self.video_stream = video_stream
        self.audio_stream = audio_stream

    @property
    def itag(self) -> int:
        """The itag of the video stream."""
        return self.video_stream.itag

    @property
    def resolution(self) -> str | None:
        return self.video_stream.resolution

    @property
    def fps(self) -> int | None:
        return self.video_stream.fps

    @property
    def abr(self) -> str | None:
        return self.audio_stream.abr

    @property
    def video_codec(self) -> str | None:
        return self.video_stream.video_codec

    @property
    def audio_codec(self) -> str | None:
        return self.audio_stream.audio_codec

    @property
    def subtype(self) -> str:
        """Container of the merged file.

        mp4 or webm when both streams share it, otherwise mkv, which holds
        any pair of codecs without re-encoding.
        """
        if self.video_stream.subtype == self.audio_stream.subtype:
            return self.video_stream.subtype
        return 'mkv'

    @property
    def mime_type(self) -> str:
        if self.subtype == 'mkv':
            return 'video/x-matroska'
        return f'video/{self.subtype}'

    @property
    def title(self) -> str:
        return self.video_stream.title

    @property
    def filesize(self) -> int:
        """Combined size of the two streams in bytes.

        The merged file is usually a little smaller, since the containers
        are rewritten.
        """
        return self.video_stream.filesize + self.audio_stream.filesize

    @property
    def filesize_approx(self) -> int:
        return (
            self.video_stream.filesize_approx
            + self.audio_stream.filesize_approx
        )

    @property
    def filesize_kb(self) -> float:
        return _size_in_units(self.filesize, 1)

    @property
    def filesize_mb(self) -> float:
        return _size_in_units(self.filesize, 2)

    @property
    def filesize_gb(self) -> float:
        return _size_in_units(self.filesize, 3)

    @property
    def bitrate(self) -> int | None:
        """Combined bitrate of the two streams."""
        if self.video_stream.bitrate is None or self.audio_stream.bitrate is None:
            return None
        return self.video_stream.bitrate + self.audio_stream.bitrate

    @property
    def codecs(self) -> list[str]:
        return [c for c in (self.video_codec, self.audio_codec) if c]

    @property
    def expiration(self) -> datetime:
        """When the first of the two stream urls expires."""
        return min(self.video_stream.expiration, self.audio_stream.expiration)

    @property
    def _merge_tag(self) -> str:
        """Identifies this merge: the video and the two streams' itags.

        Hashed, so the file doesn't carry the video id itself.
        """
        digest = hashlib.sha256(self._merge_source.encode('utf-8')).hexdigest()
        return f'{_TAG_PREFIX}{digest[:32]}'

    @property
    def _merge_source(self) -> str:
        video = getattr(self.video_stream._monostate, 'video_id', None)
        if not video:
            video = safe_filename(self.title)
        source = f'{video}:{self.video_stream.itag}+{self.audio_stream.itag}'
        # The same itag is also served as dubbed and as DRC audio. Only the
        # original track keeps the plain source, which files already carry.
        audio = self.audio_stream
        if not audio.is_default_audio_track:
            source += ':' + (
                audio.audio_track_language_id_regionalized
                or audio.audio_track_name or 'dubbed'
            )
        if audio.is_drc:
            source += ':drc'
        return source

    @property
    def _legacy_merge_tag(self) -> str:
        """The unhashed tag pytube 15.1.0 wrote, still read for skipping."""
        return f'{_TAG_PREFIX}{self._merge_source}'

    @property
    def default_filename(self) -> str:
        return f'{safe_filename(self.title)}.{self.subtype}'

    def get_file_path(
        self,
        filename: str | None = None,
        output_path: str | None = None,
        filename_prefix: str | None = None,
    ) -> str:
        if not filename:
            filename = self.default_filename
        if filename_prefix:
            filename = f'{filename_prefix}{filename}'
        return os.path.join(target_directory(output_path), filename)

    def exists_at_path(self, file_path: str) -> bool:
        """Whether file_path is a finished download of this same merge.

        The merged size isn't known in advance, so the file's comment tag,
        written by :meth:`download`, is compared with this merge's video and
        itags. A file from another video, resolution or download method
        doesn't match, nor does any file when ffprobe isn't installed.
        """
        if not (os.path.isfile(file_path) and os.path.getsize(file_path) > 0):
            return False
        ffprobe = ffprobe_path()
        if ffprobe is None:
            return False
        result = subprocess.run(  # nosec
            [
                ffprobe, '-v', 'error', '-show_entries', 'format_tags=comment',
                '-of', 'default=noprint_wrappers=1:nokey=1', file_path,
            ],
            capture_output=True, text=True,
        )
        return result.returncode == 0 and result.stdout.strip() in (
            self._merge_tag, self._legacy_merge_tag
        )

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
        """Download both streams and merge them into one file with ffmpeg.

        Takes the same arguments as :meth:`Stream.download
        <pytube.Stream.download>`. The parts are downloaded and merged in a
        private temporary directory next to the output, and the merged file
        is moved into place only once ffmpeg succeeds, so an interrupted or
        failed merge leaves nothing at the output path. The on_progress
        callback is called for each part as it downloads, and on_complete
        once, with this MergedStream and the merged file. If
        ``interrupt_checker`` returns True the download stops, nothing is
        left behind, on_complete isn't called and None is returned.

        :raises FFmpegNotFound:
            If ffmpeg isn't installed. Nothing is downloaded then.
        :raises FFmpegError:
            If ffmpeg fails to merge the parts.
        :returns:
            Path to the merged file, or None if it was interrupted
        :rtype: str or None
        """
        ffmpeg = ffmpeg_path()
        if ffmpeg is None:
            raise exceptions.FFmpegNotFound(self.video_stream.itag)

        file_path = self.get_file_path(
            filename=filename,
            output_path=output_path,
            filename_prefix=filename_prefix,
        )
        if skip_existing and self.exists_at_path(file_path):
            logger.debug('file %s already exists, skipping', file_path)
            self._on_complete(file_path)
            return file_path

        if not self._merge(
            ffmpeg, file_path, timeout, max_retries, interrupt_checker
        ):
            return None
        self._on_complete(file_path)
        return file_path

    def _merge(
        self,
        ffmpeg: str,
        file_path: str,
        timeout: int | None = None,
        max_retries: int | None = 0,
        interrupt_checker: Callable[[], bool] | None = None,
    ) -> bool:
        """Download the parts and merge them into file_path.

        An existing file at file_path is replaced only if it is writable,
        as Stream.download would need, and the new file takes its mode.
        Returns False, with nothing written, if interrupt_checker stopped it.
        """
        _check_replaceable(file_path)
        staging = tempfile.mkdtemp(
            prefix='.pytube-merge-', dir=os.path.dirname(file_path)
        )
        try:
            # Only given when there is one, as for Stream.download.
            extra = (
                {'interrupt_checker': interrupt_checker} if interrupt_checker else {}
            )
            parts = []
            for kind, stream in (
                ('video', self.video_stream), ('audio', self.audio_stream)
            ):
                part = _part(stream).download(
                    output_path=staging,
                    filename=f'{kind}.{stream.subtype}',
                    skip_existing=False,
                    timeout=timeout,
                    max_retries=max_retries,
                    **extra,
                )
                if part is None:  # interrupted: don't start the next part
                    return False
                parts.append(part)
            if interrupt_checker and interrupt_checker():
                return False
            merged = os.path.join(staging, f'merged.{self.subtype}')
            command = [
                ffmpeg, '-y', '-loglevel', 'error',
                '-i', parts[0], '-i', parts[1],
                '-map', '0:v:0', '-map', '1:a:0',
                '-c', 'copy', '-metadata', f'comment={self._merge_tag}',
                '-f', _MUXERS.get(self.subtype, self.subtype),
                merged,
            ]
            logger.debug('merging with %s', command)
            result = subprocess.run(  # nosec
                command, capture_output=True, text=True
            )
            if result.returncode != 0:
                raise exceptions.FFmpegError(
                    result.returncode, result.stderr.strip()
                )
            if interrupt_checker and interrupt_checker():  # ffmpeg took a while
                return False
            # Checked again: the downloads can take a while.
            _check_replaceable(file_path)
            if os.path.exists(file_path):
                shutil.copymode(file_path, merged)
            move_into_place(merged, file_path)
            return True
        finally:
            shutil.rmtree(staging, ignore_errors=True)

    def stream_to_buffer(self, buffer: BinaryIO, max_retries: int = 0) -> None:
        """Write the merged media to a buffer.

        The parts are merged in a temporary directory first, since ffmpeg
        needs files to read from.
        """
        ffmpeg = ffmpeg_path()
        if ffmpeg is None:
            raise exceptions.FFmpegNotFound(self.video_stream.itag)
        with tempfile.TemporaryDirectory(prefix='pytube-merge-') as directory:
            path = os.path.join(directory, f'merged.{self.subtype}')
            self._merge(ffmpeg, path, max_retries=max_retries)
            with open(path, 'rb') as fh:
                shutil.copyfileobj(fh, buffer)
        self._on_complete(None)

    def _on_complete(self, file_path: str | None) -> None:
        on_complete = self.video_stream._monostate.on_complete
        if on_complete:
            on_complete(self, file_path)

    def __repr__(self) -> str:
        return (
            f'<MergedStream: video itag="{self.video_stream.itag}" '
            f'res="{self.resolution}" audio itag="{self.audio_stream.itag}" '
            f'abr="{self.abr}" container="{self.subtype}">'
        )
