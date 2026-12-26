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


class UnconfirmedDownload(MaxRetriesExceeded):
    """A stream of unknown size stopped, and nothing shows that all of it
    arrived, so what did arrive must not be taken for the whole."""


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


class JSSolverUnavailable(ExtractError):
    """The optional JavaScript solver, or a JavaScript runtime, is missing.

    Deciphering signatures and ``n`` parameters of current players needs
    ``pip install "pytube[js]"`` and node, deno, bun or quickjs on the PATH.
    """

    def __init__(self, reason: str):
        super().__init__(
            f'{reason}. Install it with pip install "pytube[js]" and make '
            'sure node, deno, bun or quickjs is on the PATH.'
        )


class InterpretationError(ExtractError):
    """The player JavaScript could not be interpreted."""

    def __init__(self, js_url: str, reason: str | None = None):
        """
        :param str js_url:
            Url of the player JavaScript.
        :param str reason:
            (optional) Why it failed.
        """
        message = f'Error interpreting the player JavaScript {js_url}'
        if reason:
            message += f': {reason}'
        super().__init__(message)
        self.js_url = js_url
        self.reason = reason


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
    def __init__(self, video_id: str, reason: str | None = None):
        """
        :param str video_id:
            A YouTube video identifier.
        :param str reason:
            (optional) The reason YouTube gave.
        """
        self.video_id = video_id
        self.reason = reason
        super().__init__(self.video_id)

    @property
    def error_string(self):
        return f'{self.video_id} is not available in your region'


class _VideoUnavailableWithReason(VideoUnavailable):
    """A :class:`VideoUnavailable` that keeps the reason YouTube gave."""

    #: What the error string says about the video, after its id.
    description = 'is unavailable'

    def __init__(self, video_id: str, reason: str | None = None):
        """
        :param str video_id:
            A YouTube video identifier.
        :param str reason:
            (optional) The reason YouTube gave.
        """
        self.video_id = video_id
        self.reason = reason
        super().__init__(self.video_id)

    @property
    def error_string(self):
        message = f'{self.video_id} {self.description}'
        if self.reason:
            message += f': {self.reason}'
        return message


class VideoRemovedByYouTubeForViolatingTOS(_VideoUnavailableWithReason):
    """YouTube removed the video for violating its Terms of Service."""
    description = 'was removed by YouTube for violating its Terms of Service'


class VideoRemovedByUploader(_VideoUnavailableWithReason):
    """The uploader removed the video."""
    description = 'was removed by the uploader'


class VideoBlockedByCopyright(_VideoUnavailableWithReason):
    """A copyright claim blocks the video."""
    description = 'is blocked on copyright grounds'


class AccountTerminated(_VideoUnavailableWithReason):
    """The account that uploaded the video was terminated."""
    description = 'is unavailable because the uploader\'s account was terminated'


class LiveStreamEnded(_VideoUnavailableWithReason):
    """The live stream or premiere has ended and has no recording to load."""
    description = 'was a live event that has ended'


class LiveStreamOffline(_VideoUnavailableWithReason):
    """The live stream or premiere hasn't started yet."""
    description = 'is a live event that is not streaming now'


class LoginRequired(_VideoUnavailableWithReason):
    """YouTube asks to sign in, for a reason that isn't a more specific error."""
    description = 'requires signing in'


class BotDetection(VideoUnavailable):
    """YouTube asks to confirm "you're not a bot" instead of serving the video.

    It is decided by the network, the client and the PO token the request
    came with, not by the video. Another network, a different ``client`` or a
    PO token from ``po_token_verifier`` may get past it.
    """

    @property
    def error_string(self):
        return (
            f'{self.video_id} could not be loaded: YouTube is asking to '
            'confirm you are not a bot. Try another network or client, or '
            'pass a po_token_verifier to YouTube().'
        )


class PoTokenRequired(VideoUnavailable):
    """The client needs a PO token that was not supplied."""

    def __init__(self, video_id: str, client_name: str):
        """
        :param str video_id:
            A YouTube video identifier.
        :param str client_name:
            The InnerTube client that needs the token.
        """
        self.client_name = client_name
        super().__init__(video_id)

    @property
    def error_string(self):
        return (
            f'{self.video_id} needs a PO token with the {self.client_name} '
            'client; pass po_token_verifier to YouTube().'
        )


class AgeCheckRequiredError(AgeRestrictedError):
    """YouTube asks the viewer to confirm their age first."""

    @property
    def error_string(self):
        return f'{self.video_id} needs an age check, which pytube cannot pass'


class AgeCheckRequiredAccountError(AgeRestrictedError):
    """The age check can only be passed by a signed in adult account."""

    @property
    def error_string(self):
        return (
            f'{self.video_id} needs an age check that only a signed in '
            'adult account can pass'
        )


class InnerTubeResponseError(VideoUnavailable):
    """An InnerTube client answered without the data the video needs."""

    def __init__(self, video_id: str, client: str):
        """
        :param str video_id:
            A YouTube video identifier.
        :param str client:
            The InnerTube client that answered.
        """
        self.client = client
        super().__init__(video_id)

    @property
    def error_string(self):
        return f'{self.video_id}: the {self.client} client returned no streams'


class UnknownVideoError(VideoUnavailable):
    """YouTube gave a status or reason pytube has no specific error for."""

    def __init__(
        self,
        video_id: str,
        status: str | None = None,
        reason: str | None = None,
        developer_message: str | None = None,
    ):
        """
        :param str video_id:
            A YouTube video identifier.
        :param str status:
            The playabilityStatus status.
        :param str reason:
            The reason YouTube gave.
        :param str developer_message:
            (optional) Any developer message that came with it.
        """
        self.status = status
        self.reason = reason
        self.developer_message = developer_message
        super().__init__(video_id)

    @property
    def error_string(self):
        message = f'{self.video_id} is unavailable (status {self.status})'
        if self.reason:
            message += f': {self.reason}'
        if self.developer_message:
            message += f' [{self.developer_message}]'
        return message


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

    def __init__(
        self, token_sent: bool = False, reached_ms: int = 0, duration_ms: int = 0
    ):
        """
        :param bool token_sent:
            Whether the requests carried a PO token, which YouTube then did
            not accept.
        :param int reached_ms:
            How much of the stream arrived, in milliseconds of media.
        :param int duration_ms:
            How long the whole stream is, or 0 if unknown.
        """
        self.token_sent = token_sent
        self.reached_ms = reached_ms
        self.duration_ms = duration_ms
        where = ''
        if reached_ms:
            where = f' after {reached_ms // 1000}'
            where += f' of {duration_ms // 1000}' if duration_ms else ''
            where += ' seconds'
        if token_sent:
            why = (
                'and did not accept the one sent (a token is tied to the kind '
                'of client, and often the video, it was made for). Use'
            )
        else:
            why = 'and none was sent. Pass po_token_verifier to YouTube(), or use'
        super().__init__(
            f'The SABR server stopped streaming{where}: it requires a valid PO '
            f'token for this video {why} a client that gives direct urls, '
            'such as the default one.'
        )


class SABRStalled(SABRError):
    """The server stopped sending new media."""

    def __init__(self, requests: int = 0):
        self.requests = requests
        super().__init__(
            f'The SABR server stopped delivering new media '
            f'(after {requests} requests)'
        )
