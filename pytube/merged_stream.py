"""A video stream and an audio stream downloaded together and merged.

YouTube serves most resolutions, and with some clients every resolution, as
separate video-only and audio-only ("adaptive" or DASH) streams. A
:class:`MergedStream` downloads one of each and joins them into a single
file with ffmpeg, so it can be used in place of a progressive
:class:`Stream <pytube.Stream>`.
"""
import logging
import os
import shutil
import subprocess  # nosec
from typing import Optional

from pytube import exceptions
from pytube.helpers import safe_filename, target_directory
from pytube.streams import Stream

logger = logging.getLogger(__name__)


def ffmpeg_path() -> Optional[str]:
    """Return the path of the ffmpeg executable, or None if it isn't found."""
    return shutil.which('ffmpeg')


class MergedStream:
    """A video-only stream and an audio-only stream, merged on download.

    It has the parts of the :class:`Stream <pytube.Stream>` interface that
    describe and download a video, so it can be used where a progressive
    stream would be.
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
    def resolution(self) -> Optional[str]:
        return self.video_stream.resolution

    @property
    def fps(self) -> Optional[int]:
        return self.video_stream.fps

    @property
    def abr(self) -> Optional[str]:
        return self.audio_stream.abr

    @property
    def video_codec(self) -> Optional[str]:
        return self.video_stream.video_codec

    @property
    def audio_codec(self) -> Optional[str]:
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
    def default_filename(self) -> str:
        return f'{safe_filename(self.title)}.{self.subtype}'

    def get_file_path(
        self,
        filename: Optional[str] = None,
        output_path: Optional[str] = None,
        filename_prefix: Optional[str] = None,
    ) -> str:
        if not filename:
            filename = self.default_filename
        if filename_prefix:
            filename = f'{filename_prefix}{filename}'
        return os.path.join(target_directory(output_path), filename)

    def exists_at_path(self, file_path: str) -> bool:
        # The merged size isn't known in advance, so any non-empty file counts.
        return os.path.isfile(file_path) and os.path.getsize(file_path) > 0

    def download(
        self,
        output_path: Optional[str] = None,
        filename: Optional[str] = None,
        filename_prefix: Optional[str] = None,
        skip_existing: bool = True,
        timeout: Optional[int] = None,
        max_retries: Optional[int] = 0
    ) -> str:
        """Download both streams and merge them into one file with ffmpeg.

        Takes the same arguments as :meth:`Stream.download
        <pytube.Stream.download>`. The on_progress callback is called for
        each part as it downloads, and on_complete once, with the merged
        file.

        :raises FFmpegNotFound:
            If ffmpeg isn't installed. Nothing is downloaded then.
        :returns:
            Path to the merged file
        :rtype: str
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
            self.video_stream.on_complete(file_path)
            return file_path

        directory = os.path.dirname(file_path)
        stem = os.path.splitext(os.path.basename(file_path))[0]
        parts = []
        monostate = self.video_stream._monostate
        on_complete = monostate.on_complete
        # The parts are intermediate files; on_complete is for the result.
        monostate.on_complete = None
        try:
            for kind, stream in (
                ('video', self.video_stream), ('audio', self.audio_stream)
            ):
                part = stream.download(
                    output_path=directory,
                    filename=f'{stem}.{kind}-part.{stream.subtype}',
                    skip_existing=False,
                    timeout=timeout,
                    max_retries=max_retries,
                )
                parts.append(part)

            command = [
                ffmpeg, '-y', '-loglevel', 'error',
                '-i', parts[0], '-i', parts[1],
                '-map', '0:v:0', '-map', '1:a:0',
                '-c', 'copy', file_path,
            ]
            logger.debug('merging with %s', command)
            result = subprocess.run(  # nosec
                command, capture_output=True, text=True
            )
            if result.returncode != 0:
                if os.path.exists(file_path):
                    os.unlink(file_path)
                raise exceptions.FFmpegError(
                    result.returncode, result.stderr.strip()
                )
        finally:
            monostate.on_complete = on_complete
            for part in parts:
                if os.path.exists(part):
                    os.unlink(part)

        self.video_stream.on_complete(file_path)
        return file_path

    def __repr__(self) -> str:
        return (
            f'<MergedStream: video itag="{self.video_stream.itag}" '
            f'res="{self.resolution}" audio itag="{self.audio_stream.itag}" '
            f'abr="{self.abr}" container="{self.subtype}">'
        )
