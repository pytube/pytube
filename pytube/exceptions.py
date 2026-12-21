"""Library specific exception definitions."""
from typing import Pattern, Union


class PytubeError(Exception):
    """Base pytube exception that all others inherit.

    This is done to not pollute the built-in exceptions, which *could* result
    in unintended errors being unexpectedly and incorrectly handled within
    implementers code.
    """


class MaxRetriesExceeded(PytubeError):
    """Maximum number of retries exceeded."""


class HTMLParseError(PytubeError):
    """HTML could not be parsed"""


class ExtractError(PytubeError):
    """Data extraction based exception."""


class RegexMatchError(ExtractError):
    """Regex pattern did not return any matches."""

    def __init__(self, caller: str, pattern: Union[str, Pattern]):
        """
        :param str caller:
            Calling function
        :param str pattern:
            Pattern that failed to match
        """
        super().__init__(f"{caller}: could not find match for {pattern}")
        self.caller = caller
        self.pattern = pattern


class VideoUnavailable(PytubeError):
    """Base video unavailable error."""
    def __init__(self, video_id: str):
        """
        :param str video_id:
            A YouTube video identifier.
        """
        self.video_id = video_id
        super().__init__(self.error_string)

    @property
    def error_string(self):
        return f'{self.video_id} is unavailable'


class AgeRestrictedError(VideoUnavailable):
    """Video is age restricted, and cannot be accessed without OAuth."""
    def __init__(self, video_id: str):
        """
        :param str video_id:
            A YouTube video identifier.
        """
        self.video_id = video_id
        super().__init__(self.video_id)

    @property
    def error_string(self):
        return f"{self.video_id} is age restricted, and can't be accessed without logging in."


class LiveStreamError(VideoUnavailable):
    """Video is a live stream."""
    def __init__(self, video_id: str):
        """
        :param str video_id:
            A YouTube video identifier.
        """
        self.video_id = video_id
        super().__init__(self.video_id)

    @property
    def error_string(self):
        return f'{self.video_id} is streaming live and cannot be loaded'


class VideoPrivate(VideoUnavailable):
    def __init__(self, video_id: str):
        """
        :param str video_id:
            A YouTube video identifier.
        """
        self.video_id = video_id
        super().__init__(self.video_id)

    @property
    def error_string(self):
        return f'{self.video_id} is a private video'


class RecordingUnavailable(VideoUnavailable):
    def __init__(self, video_id: str):
        """
        :param str video_id:
            A YouTube video identifier.
        """
        self.video_id = video_id
        super().__init__(self.video_id)

    @property
    def error_string(self):
        return f'{self.video_id} does not have a live stream recording available'


class MembersOnly(VideoUnavailable):
    """Video is members-only.

    YouTube has special videos that are only viewable to users who have
    subscribed to a content creator.
    ref: https://support.google.com/youtube/answer/7544492?hl=en
    """
    def __init__(self, video_id: str):
        """
        :param str video_id:
            A YouTube video identifier.
        """
        self.video_id = video_id
        super().__init__(self.video_id)

    @property
    def error_string(self):
        return f'{self.video_id} is a members-only video'


class VideoRegionBlocked(VideoUnavailable):
    def __init__(self, video_id: str):
        """
        :param str video_id:
            A YouTube video identifier.
        """
        self.video_id = video_id
        super().__init__(self.video_id)

    @property
    def error_string(self):
        return f'{self.video_id} is not available in your region'


class FFmpegNotFound(PytubeError):
    """A merged download needs ffmpeg, and it isn't installed."""

    def __init__(self, itag: int = None):
        """
        :param int itag:
            The itag of the video stream that was to be merged.
        """
        self.itag = itag
        super().__init__(
            'This video has no stream with both video and audio, so pytube '
            'downloads the video and audio separately and merges them with '
            'ffmpeg, which was not found. Install ffmpeg (https://ffmpeg.org) '
            'and make sure it is on your PATH, or download the parts yourself '
            'with yt.streams.filter(only_video=True) and '
            'yt.streams.get_audio_only().'
        )


class FFmpegError(PytubeError):
    """ffmpeg failed to merge the video and audio streams."""

    def __init__(self, returncode: int, stderr: str = ''):
        """
        :param int returncode:
            ffmpeg's exit status.
        :param str stderr:
            What ffmpeg wrote to stderr.
        """
        self.returncode = returncode
        self.stderr = stderr
        message = f'ffmpeg exited with status {returncode} while merging'
        if stderr:
            message += f': {stderr[-500:]}'
        super().__init__(message)


class PlaylistUnavailable(PytubeError):
    """YouTube shows an error instead of the playlist (for example, it was
    deleted, made private, or never existed)."""

    def __init__(self, playlist_id: str, reason: str):
        self.playlist_id = playlist_id
        self.reason = reason
        super().__init__(f'{playlist_id} is unavailable: {reason}')
