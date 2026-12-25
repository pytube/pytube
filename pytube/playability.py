"""Map YouTube's ``playabilityStatus`` to pytube exceptions.

YouTube explains why a video can't be played in a status (``UNPLAYABLE``,
``LOGIN_REQUIRED``, ...) and a human readable reason that changes with the
language and over time. The reasons are matched on the phrases that identify
them, with typographic apostrophes folded to plain ones.
"""
import re

from pytube import exceptions

#: Statuses that mean the video can't be played.
FAILING_STATUSES = frozenset({
    'UNPLAYABLE',
    'ERROR',
    'LOGIN_REQUIRED',
    'AGE_CHECK_REQUIRED',
    'LIVE_STREAM_OFFLINE',
    'LIVE_STREAM',
})

_GENERIC = re.compile(r'(this )?video( is)? (not )?(un)?available\.?')

# (pattern, error class); the first pattern that matches the reason wins, so
# the specific rules come before the general ones. The region rule precedes
# the copyright one: "...blocked it in your country on copyright grounds"
# is a block a VPN can get around.
_REASON_RULES = (
    (r'members-only|join this channel', exceptions.MembersOnly),
    (r'live stream recording is not available', exceptions.RecordingUnavailable),
    (r'live (event|stream) has ended', exceptions.LiveStreamEnded),
    (r'not a bot\b', exceptions.BotDetection),
    (
        r'confirm your age|inappropriate for some users|age[- ]restricted',
        exceptions.AgeRestrictedError,
    ),
    (r'private video|video is private', exceptions.VideoPrivate),
    (
        r'(in|from|to) (your|this) (country|region|location)',
        exceptions.VideoRegionBlocked,
    ),
    # Before the copyright rule: a termination can be for copyright reasons.
    (
        r'account associated with this video has been terminated',
        exceptions.AccountTerminated,
    ),
    (r'copyright', exceptions.VideoBlockedByCopyright),
    (r'terms of service', exceptions.VideoRemovedByYouTubeForViolatingTOS),
    (r'removed by the uploader', exceptions.VideoRemovedByUploader),
)
_RULES = tuple((re.compile(p), cls) for p, cls in _REASON_RULES)

# These take the reason along, to say what YouTube said.
_WITH_REASON = (
    exceptions.VideoRegionBlocked,
    exceptions.VideoBlockedByCopyright,
    exceptions.AccountTerminated,
    exceptions.VideoRemovedByYouTubeForViolatingTOS,
    exceptions.VideoRemovedByUploader,
    exceptions.LiveStreamEnded,
)


def _fold(reason: str) -> str:
    return reason.lower().replace('\u2019', "'").replace('\u2018', "'")


def playability_error(
    video_id: str, status: str | None, reason: str | None
) -> exceptions.PytubeError | None:
    """Return the exception for a playability status and reason, if any.

    :param str video_id:
        A YouTube video identifier.
    :param str status:
        The ``playabilityStatus.status`` of a player response.
    :param str reason:
        Its reason. Several lines (for instance the reason and the sub-reason
        of the error screen) can be joined with newlines.
    :rtype: PytubeError or None
    :returns:
        An exception to raise, or None if the video is playable. Everything
        returned is a :class:`VideoUnavailable <pytube.exceptions.VideoUnavailable>`.
    """
    text = _fold(reason or '')
    # One line for the exception message.
    shown = '; '.join(
        line.strip() for line in (reason or '').splitlines() if line.strip()
    ) or None

    if status in (None, 'OK'):
        # A playable video with an explanation: only a finished live event
        # is an error.
        if re.search(r'live (event|stream) has ended', text):
            return exceptions.LiveStreamEnded(video_id, shown)
        return None
    if status == 'AGE_CHECK_REQUIRED':
        return exceptions.AgeCheckRequiredError(video_id)
    if status == 'LIVE_STREAM':
        return exceptions.LiveStreamError(video_id)

    for pattern, error in _RULES:
        if pattern.search(text):
            if error in _WITH_REASON:
                return error(video_id, shown)
            return error(video_id)

    if status == 'LIVE_STREAM_OFFLINE':
        return exceptions.LiveStreamOffline(video_id, shown)
    if status == 'LOGIN_REQUIRED':
        return exceptions.LoginRequired(video_id, shown)
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    if (
        status in ('UNPLAYABLE', 'ERROR')
        and lines
        and all(_GENERIC.fullmatch(line) for line in lines)
    ):
        return exceptions.VideoUnavailable(video_id)
    return exceptions.UnknownVideoError(video_id, status, shown)


def _text(renderer_text: dict | None) -> str:
    """The plain text of a ``simpleText`` or ``runs`` text object."""
    if not isinstance(renderer_text, dict):
        return ''
    if 'simpleText' in renderer_text:
        return renderer_text['simpleText']
    return ''.join(run.get('text', '') for run in renderer_text.get('runs', []))


def reason_text(player_status: dict, messages: list[str | None]) -> str:
    """Join everything a ``playabilityStatus`` says about why it failed.

    :param dict player_status:
        The ``playabilityStatus`` of a player response.
    :param list messages:
        The reasons :func:`pytube.extract.playability_status` found in it.
    :rtype: str
    :returns:
        The reason, extra messages and error screen texts, one per line, which
        is what :func:`playability_error` takes.
    """
    lines = list(messages) + list(player_status.get('messages', []))
    error_screen = player_status.get('errorScreen', {})
    renderer = error_screen.get('playerErrorMessageRenderer', {})
    lines += [_text(renderer.get('reason')), _text(renderer.get('subreason'))]
    # The bot check of the web clients has its text here.
    interstitial = (
        error_screen.get('playerInterstitialRenderer', {})
        .get('content', {})
        .get('interstitialViewModel', {})
    )
    for key in ('title', 'description'):
        content = interstitial.get(key)
        lines.append(content.get('content') if isinstance(content, dict) else None)
    unique = dict.fromkeys(line for line in lines if isinstance(line, str) and line)
    return '\n'.join(unique)
