"""Library specific exception definitions."""
from re import Pattern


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

    def __init__(self, caller: str, pattern: str | Pattern):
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


class SABRError(PytubeError):
    """A download through YouTube's server ABR (SABR) protocol failed."""


class SABRHTTPError(SABRError):
    """The SABR server answered a request with an HTTP error."""

    def __init__(self, status: int):
        self.status = status
        super().__init__(f'SABR server answered HTTP {status}')


class SABRServerError(SABRError):
    """The SABR server reported an error it won't recover from."""

    def __init__(self, error_type: str, action: int = 0):
        """
        :param str error_type:
            YouTube's name for the error, such as ``sabr.malformed_config``.
        :param int action:
            What YouTube's player does about it (2 is a fatal error).
        """
        self.error_type = error_type
        self.action = action
        super().__init__(f'SABR server error: {error_type}')


class SABRReloadRequired(SABRError):
    """The server wants the player response fetched again (a new url and
    config) before the download can go on."""

    def __init__(self, token: bytes = b''):
        """
        :param bytes token:
            The ``reloadPlaybackParams`` token to send with the new request.
        """
        self.token = token
        super().__init__(
            'The SABR server asked for the player response to be reloaded'
        )


class SABRAttestationRequired(SABRError):
    """The server won't go on streaming without a PO token.

    YouTube attests some videos' streams: the server serves a minute or so
    of media, reports that stream protection is pending, and then stops
    sending anything unless the client proves itself with a PO token.
    """

    def __init__(self):
        super().__init__(
            'The SABR server stopped streaming because it requires a valid '
            'PO token for this video (stream protection is not satisfied); '
            'see the po_token_verifier argument of YouTube()'
        )


class SABRStalled(SABRError):
    """The server stopped sending new media."""

    def __init__(self, requests: int = 0):
        self.requests = requests
        super().__init__(
            f'The SABR server stopped delivering new media '
            f'(after {requests} requests)'
        )
