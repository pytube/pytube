"""Tests for mapping YouTube's playability status to exceptions."""
from unittest import mock
from urllib.error import HTTPError

import pytest

from pytube import YouTube, exceptions
from pytube.playability import playability_error, reason_text

VIDEO_ID = 'QRS8MkLhQmM'


def _yt(player_status, **kwargs):
    yt = YouTube(f'https://www.youtube.com/watch?v={VIDEO_ID}', **kwargs)
    yt._vid_info = {'playabilityStatus': player_status}
    yt._vid_info_client = 'VISION_OS'
    return yt


# The statuses of the first four cases were recorded from YouTube. The others
# have the reasons YouTube gives, but were not seen live.
CASES = [
    # Recorded: the bot check, with a typographic apostrophe
    (
        {'status': 'LOGIN_REQUIRED', 'reason': 'Sign in to confirm you\u2019re not a bot'},
        exceptions.BotDetection,
    ),
    # Recorded: a private video, whose reason is only "Please sign in"
    (
        {
            'status': 'LOGIN_REQUIRED',
            'reason': 'Please sign in',
            'messages': [
                'This is a private video. Please sign in to verify that you may see it.'
            ],
        },
        exceptions.VideoPrivate,
    ),
    # Recorded
    (
        {'status': 'ERROR', 'reason': 'This video is unavailable'},
        exceptions.VideoUnavailable,
    ),
    # Recorded: a recording that isn't available
    (
        {'status': 'UNPLAYABLE', 'reason': 'This live stream recording is not available.'},
        exceptions.RecordingUnavailable,
    ),
    (
        {'status': 'LOGIN_REQUIRED', 'reason': "Sign in to confirm you're not a bot"},
        exceptions.BotDetection,
    ),
    (
        {'status': 'LOGIN_REQUIRED', 'reason': 'Sign in to confirm your age'},
        exceptions.AgeRestrictedError,
    ),
    (
        {
            'status': 'LOGIN_REQUIRED',
            'reason': 'This video may be inappropriate for some users.',
        },
        exceptions.AgeRestrictedError,
    ),
    ({'status': 'AGE_CHECK_REQUIRED', 'reason': 'x'}, exceptions.AgeCheckRequiredError),
    (
        {
            'status': 'UNPLAYABLE',
            'reason': 'Join this channel to get access to members-only content',
        },
        exceptions.MembersOnly,
    ),
    (
        {
            'status': 'UNPLAYABLE',
            'reason': 'The uploader has not made this video available in your country.',
        },
        exceptions.VideoRegionBlocked,
    ),
    (
        {'status': 'ERROR', 'reason': 'This video is not available in your country'},
        exceptions.VideoRegionBlocked,
    ),
    # The sub-reason of the error screen says it
    (
        {
            'status': 'UNPLAYABLE',
            'reason': 'Video unavailable',
            'errorScreen': {'playerErrorMessageRenderer': {'subreason': {'runs': [
                {'text': 'The uploader has not made this video available in your country'}
            ]}}},
        },
        exceptions.VideoRegionBlocked,
    ),
    (
        {
            'status': 'UNPLAYABLE',
            'reason': 'This video contains content from Example Records, who has blocked it '
            'on copyright grounds.',
        },
        exceptions.VideoBlockedByCopyright,
    ),
    # Blocked in the country, and for copyright: the region is what can be changed
    (
        {
            'status': 'UNPLAYABLE',
            'reason': 'This video contains content from Example Records, who has blocked it '
            'in your country on copyright grounds.',
        },
        exceptions.VideoRegionBlocked,
    ),
    (
        {
            'status': 'ERROR',
            'reason': "This video has been removed for violating YouTube's Terms of Service.",
        },
        exceptions.VideoRemovedByYouTubeForViolatingTOS,
    ),
    (
        {
            'status': 'ERROR',
            'reason': 'This video has been removed for violating YouTube\u2019s '
            'Terms of Service.',
        },
        exceptions.VideoRemovedByYouTubeForViolatingTOS,
    ),
    (
        {'status': 'ERROR', 'reason': 'This video has been removed by the uploader'},
        exceptions.VideoRemovedByUploader,
    ),
    (
        {
            'status': 'ERROR',
            'reason': 'This video is no longer available because the YouTube account '
            'associated with this video has been terminated.',
        },
        exceptions.AccountTerminated,
    ),
    (
        {'status': 'LIVE_STREAM_OFFLINE', 'reason': 'This live event will begin in 2 hours.'},
        exceptions.LiveStreamOffline,
    ),
    (
        {'status': 'UNPLAYABLE', 'reason': 'This live event has ended.'},
        exceptions.LiveStreamEnded,
    ),
    # A playable status that says the live event ended
    (
        {'status': 'OK', 'reason': 'This live event has ended.'},
        exceptions.LiveStreamEnded,
    ),
    ({'status': 'LOGIN_REQUIRED', 'reason': 'Please sign in'}, exceptions.LoginRequired),
    ({'status': 'LOGIN_REQUIRED'}, exceptions.LoginRequired),
    # Anything else says what it was
    ({'status': 'UNPLAYABLE', 'reason': 'Something new'}, exceptions.UnknownVideoError),
    ({'status': 'UNPLAYABLE'}, exceptions.UnknownVideoError),
    ({'status': 'ERROR'}, exceptions.UnknownVideoError),
]


@pytest.mark.parametrize(('player_status', 'expected'), CASES)
def test_check_availability_raises_the_matching_error(player_status, expected):
    with pytest.raises(exceptions.VideoUnavailable) as raised:
        _yt(player_status).check_availability()
    assert type(raised.value) is expected
    assert raised.value.video_id == VIDEO_ID


def test_unknown_error_says_status_and_reason():
    with pytest.raises(exceptions.UnknownVideoError) as raised:
        _yt({'status': 'UNPLAYABLE', 'reason': 'Something new'}).check_availability()
    assert raised.value.status == 'UNPLAYABLE'
    assert raised.value.reason == 'Something new'
    assert 'UNPLAYABLE' in str(raised.value)
    assert 'Something new' in str(raised.value)


def test_playable_status_raises_nothing():
    _yt({'status': 'OK'}).check_availability()
    _yt({}).check_availability()


def test_unknown_status_with_streams_is_playable():
    yt = _yt({'status': 'CONDITIONAL_PLAYABLE'})
    yt._vid_info['streamingData'] = {'formats': []}
    yt.check_availability()
    # ...but without streams it is reported
    with pytest.raises(exceptions.UnknownVideoError):
        _yt({'status': 'CONDITIONAL_PLAYABLE'}).check_availability()


def test_age_restricted_passes_with_oauth():
    # With OAuth the age check is passed, as before.
    yt = _yt({'status': 'LOGIN_REQUIRED', 'reason': 'Sign in to confirm your age'},
             use_oauth=True)
    yt.check_availability()
    # but the bot check still stops it
    with pytest.raises(exceptions.BotDetection):
        _yt({'status': 'LOGIN_REQUIRED', 'reason': 'Sign in to confirm you\u2019re not a bot'},
            use_oauth=True).check_availability()


def test_bot_check_error_text_in_interstitial_of_web_clients():
    status = {
        'status': 'LOGIN_REQUIRED',
        'reason': 'Please sign in',
        'errorScreen': {'playerInterstitialRenderer': {'content': {'interstitialViewModel': {
            'title': {'content': "Sign in to confirm you're not a bot"},
            'description': {'content': 'This helps protect our community.'},
        }}}},
    }
    with pytest.raises(exceptions.BotDetection):
        _yt(status).check_availability()


# Existing exception types stay catchable.


@pytest.mark.parametrize(('player_status', 'expected'), CASES)
def test_every_error_is_a_video_unavailable_and_pytube_error(player_status, expected):
    error = playability_error(VIDEO_ID, player_status['status'], reason_text(player_status, [
        player_status.get('reason')
    ]))
    assert isinstance(error, exceptions.VideoUnavailable)
    assert isinstance(error, exceptions.PytubeError)


def test_age_errors_are_still_age_restricted_errors():
    assert issubclass(exceptions.AgeCheckRequiredError, exceptions.AgeRestrictedError)
    assert issubclass(exceptions.AgeCheckRequiredAccountError, exceptions.AgeRestrictedError)


def test_error_strings():
    assert 'not a bot' in str(exceptions.BotDetection(VIDEO_ID))
    assert str(exceptions.VideoUnavailable(VIDEO_ID)) == f'{VIDEO_ID} is unavailable'
    blocked = exceptions.VideoBlockedByCopyright(VIDEO_ID, 'Because')
    assert blocked.reason == 'Because'
    assert str(blocked).endswith(': Because')
    assert exceptions.PoTokenRequired(VIDEO_ID, 'WEB').client_name == 'WEB'
    assert exceptions.InnerTubeResponseError(VIDEO_ID, 'WEB').client == 'WEB'
    error = exceptions.InterpretationError('https://x/base.js', 'bad')
    assert error.js_url == 'https://x/base.js'
    assert isinstance(error, exceptions.ExtractError)
    assert str(exceptions.SABRError('boom')) == 'boom'
    assert exceptions.VideoRegionBlocked(VIDEO_ID).reason is None


# The age-gate client is not asked about a video it can't help with.


@mock.patch('pytube.innertube.InnerTube.player')
def test_bot_walled_video_raises_bot_detection_without_the_age_gate_client(player):
    yt = _yt({
        'status': 'LOGIN_REQUIRED', 'reason': 'Sign in to confirm you\u2019re not a bot',
    })
    with pytest.raises(exceptions.BotDetection):
        yt.streaming_data
    with pytest.raises(exceptions.BotDetection):
        yt.fmt_streams
    with pytest.raises(exceptions.BotDetection):
        yt.streams
    player.assert_not_called()


@mock.patch('pytube.innertube.InnerTube.player')
def test_age_gate_client_turned_away_is_not_a_raw_http_error(player):
    player.side_effect = HTTPError('https://x', 404, 'Not Found', None, None)
    yt = _yt({'status': 'OK'})
    with pytest.raises(exceptions.InnerTubeResponseError) as raised:
        yt.streaming_data
    assert raised.value.client == 'ANDROID_EMBED'
    assert isinstance(raised.value.__cause__, HTTPError)


@mock.patch('pytube.innertube.InnerTube.player')
def test_no_streams_after_the_age_gate_client_is_a_clear_error(player):
    player.return_value = {'playabilityStatus': {'status': 'OK'}}
    with pytest.raises(exceptions.InnerTubeResponseError):
        _yt({'status': 'OK'}).streaming_data


@mock.patch('pytube.innertube.InnerTube.player')
def test_age_gate_client_unplayable_is_still_age_restricted(player):
    player.return_value = {'playabilityStatus': {'status': 'UNPLAYABLE'}}
    with pytest.raises(exceptions.AgeRestrictedError):
        _yt({'status': 'OK'}).streaming_data


@pytest.mark.parametrize('reason, expected', [
    ('This video contains content from Bot Music, who has blocked it on '
     'copyright grounds.', exceptions.VideoBlockedByCopyright),
    ('This video is no longer available because the YouTube account '
     'associated with this video has been terminated due to copyright '
     'infringement.', exceptions.AccountTerminated),
])
def test_reasons_that_mention_other_rules(reason, expected):
    error = playability_error(VIDEO_ID, 'UNPLAYABLE', reason)
    assert type(error) is expected
