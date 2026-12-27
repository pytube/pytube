"""Tests for InnerTube client selection, visitorData and client fallback."""
import json
from unittest import mock

import pytest

from pytube import YouTube, extract, innertube
from pytube.exceptions import (
    AgeRestrictedError,
    RegexMatchError,
    VideoPrivate,
    VideoUnavailable,
)
from pytube.innertube import InnerTube
from tests.conftest import load_playback_file

ANDROID_VR = '28'
VISION_OS = '101'
WEB = '1'
VIDEO_URL = 'https://www.youtube.com/watch?v=QRS8MkLhQmM'
VISITOR_DATA = 'CgtWSVNJVE9SREFUQQ%3D%3D'


def _response(body):
    response = mock.Mock()
    response.read.return_value = json.dumps(body).encode('utf-8')
    return response


def _web_response(visitor_data=VISITOR_DATA):
    """A WEB player response, which YouTube now answers as unplayable."""
    context = {'visitorData': visitor_data} if visitor_data else {}
    return {
        'responseContext': context,
        'playabilityStatus': {
            'status': 'UNPLAYABLE', 'reason': 'The page needs to be reloaded.'
        },
    }


def _status(status, reason=None):
    body = {'playabilityStatus': {'status': status}}
    if reason:
        body['playabilityStatus']['reason'] = reason
    return body


def _unplayable(reason):
    return _status('UNPLAYABLE', reason)


def _sent(execute):
    """(client name header, request body) for each innertube call made."""
    return [
        (c[1]['headers'].get('X-Youtube-Client-Name'), c[1]['data'])
        for c in execute.call_args_list
    ]


@pytest.fixture
def recorded_player_response():
    """A recorded player response with presigned stream urls."""
    return load_playback_file('yt-video-QRS8MkLhQmM-html.json.gz')['vid_info']


# InnerTube


def test_default_client_needs_no_js_player():
    it = InnerTube()
    assert it.client_name == 'VISION_OS'
    assert it.context['client']['clientName'] == 'VISIONOS'
    assert it.require_js_player is False
    assert InnerTube(client='ANDROID_VR').require_js_player is False
    assert InnerTube(client='IOS').require_js_player is False


def test_clients_without_flag_need_js_player():
    assert InnerTube(client='WEB').require_js_player is True
    assert InnerTube(client='ANDROID_MUSIC').require_js_player is True


def test_fallback_clients_need_no_js_player():
    for client in innertube.FALLBACK_CLIENTS:
        assert InnerTube(client=client).require_js_player is False


def test_insert_visitor_data_does_not_leak_between_instances():
    first = InnerTube()
    first.insert_visitor_data('abc123')
    assert first.context['client']['visitorData'] == 'abc123'
    assert 'visitorData' not in InnerTube().context['client']
    assert 'visitorData' not in (
        innertube._default_clients['VISION_OS']['context']['client']
    )


def test_insert_visitor_data_ignores_empty_value():
    it = InnerTube()
    it.insert_visitor_data(None)
    assert 'visitorData' not in it.context['client']


@mock.patch('pytube.innertube.request._execute_request')
def test_player_request_shape(execute):
    execute.return_value = _response(_status('OK'))
    it = InnerTube()
    it.insert_visitor_data('vd')
    it.player('2lAe1cqCOXo')

    url, method = execute.call_args[0][:2]
    headers = execute.call_args[1]['headers']
    data = execute.call_args[1]['data']
    assert url == 'https://www.youtube.com/youtubei/v1/player?prettyPrint=false'
    assert method == 'POST'
    assert headers['X-Youtube-Client-Name'] == VISION_OS
    assert headers['User-Agent'].startswith('Mozilla/5.0 (Macintosh')
    assert data['videoId'] == '2lAe1cqCOXo'
    assert data['contentCheckOk'] is True
    assert data['context']['client']['clientName'] == 'VISIONOS'
    assert data['context']['client']['visitorData'] == 'vd'


# extract


def test_extract_visitor_data_top_level_key():
    assert extract.visitor_data({'visitorData': 'Cgt4eHh4'}) == 'Cgt4eHh4'


def test_extract_visitor_data_tracking_params():
    context = {
        'serviceTrackingParams': [{
            'service': 'GFEEDBACK',
            'params': [{'key': 'visitor_data', 'value': 'Cgt5eXl5%3D%3D'}],
        }]
    }
    assert extract.visitor_data(context) == 'Cgt5eXl5%3D%3D'


def test_extract_visitor_data_missing():
    with pytest.raises(RegexMatchError):
        extract.visitor_data({'serviceTrackingParams': []})


def test_playability_status_from_player_response():
    # A status with no reason reads as no status, as it did for the watch page
    assert extract.playability_status(_status('OK')) == (None, [None])
    assert extract.playability_status(
        _status('LOGIN_REQUIRED', 'Sign in to confirm your age')
    ) == ('LOGIN_REQUIRED', ['Sign in to confirm your age'])
    live = dict(_status('OK'), videoDetails={'isLive': True})
    assert extract.playability_status(live)[0] == 'LIVE_STREAM'
    # liveStreamability alone doesn't make a player response live
    not_live = {'playabilityStatus': {'status': 'OK', 'liveStreamability': {}}}
    assert extract.playability_status(not_live)[0] != 'LIVE_STREAM'


# YouTube.vid_info


@mock.patch.object(YouTube, 'visitor_data', new_callable=mock.PropertyMock)
@mock.patch('pytube.innertube.InnerTube.player')
def test_vid_info_tries_fallback_clients(player, visitor_data):
    visitor_data.return_value = 'vd'
    ok = {'playabilityStatus': {'status': 'OK'}, 'streamingData': {}}
    player.side_effect = [_unplayable('This video is not available'), ok]

    yt = YouTube('https://www.youtube.com/watch?v=2lAe1cqCOXo')
    yt.fallback_clients = ['ANDROID_VR']
    assert yt.vid_info is ok
    assert yt._vid_info_client == 'ANDROID_VR'
    assert player.call_count == 2


@mock.patch.object(YouTube, 'visitor_data', new_callable=mock.PropertyMock)
@mock.patch('pytube.innertube.InnerTube.player')
def test_vid_info_keeps_other_unplayable_reasons(player, visitor_data):
    visitor_data.return_value = 'vd'
    members_only = _unplayable('Join this channel to get access.')
    player.return_value = members_only

    yt = YouTube('https://www.youtube.com/watch?v=2lAe1cqCOXo')
    assert yt.vid_info is members_only
    assert yt._vid_info_client == 'VISION_OS'
    assert player.call_count == 1


# YouTube.visitor_data


@mock.patch('pytube.innertube.InnerTube.player')
def test_visitor_data_from_web_player_response(player):
    player.return_value = _web_response('from-web')
    yt = YouTube('https://www.youtube.com/watch?v=2lAe1cqCOXo')
    assert yt.visitor_data == 'from-web'


@mock.patch('pytube.innertube.InnerTube.player')
def test_visitor_data_from_watch_page_when_web_has_none(player):
    player.return_value = _web_response(None)
    yt = YouTube('https://www.youtube.com/watch?v=2lAe1cqCOXo')
    yt._initial_data = {'responseContext': {'visitorData': 'from-page'}}
    assert yt.visitor_data == 'from-page'


@mock.patch('pytube.request.get')
@mock.patch('pytube.innertube.InnerTube.player')
def test_visitor_data_none_when_both_fail(player, get):
    player.side_effect = OSError('connection reset')
    get.side_effect = OSError('blocked')
    yt = YouTube('https://www.youtube.com/watch?v=2lAe1cqCOXo')
    assert yt.visitor_data is None


# YouTube.fmt_streams


@mock.patch('pytube.request.get')
@mock.patch.object(YouTube, 'check_availability')
def test_fmt_streams_skips_js_for_clients_without_js_player(
    check, get, recorded_player_response
):
    get.side_effect = AssertionError('base.js should not be fetched')
    yt = YouTube(VIDEO_URL)
    yt._vid_info = recorded_player_response
    yt._vid_info_client = 'VISION_OS'

    streams = yt.fmt_streams
    assert streams
    assert all(s.url.startswith('https://') for s in streams)
    get.assert_not_called()


@mock.patch.object(YouTube, 'check_availability')
def test_fmt_streams_skips_formats_without_url(check):
    yt = YouTube(VIDEO_URL)
    yt._vid_info = {
        'videoDetails': {'title': 't', 'lengthSeconds': '1'},
        'streamingData': {
            'serverAbrStreamingUrl': 'https://example.invalid/sabr',
            'adaptiveFormats': [
                {'itag': 140, 'mimeType': 'audio/mp4; codecs="mp4a.40.2"',
                 'bitrate': 1},
                {'itag': 251, 'mimeType': 'audio/webm; codecs="opus"',
                 'bitrate': 1, 'url': 'https://example.invalid/251'},
            ],
        },
    }
    yt._vid_info_client = 'VISION_OS'
    assert [s.itag for s in yt.fmt_streams] == [251]


# End to end: the innertube responses are mocked at the network layer, and
# the player response is a recorded one with presigned urls.


@mock.patch('pytube.request.get')
@mock.patch('pytube.innertube.request._execute_request')
def test_streams_end_to_end(execute, get, recorded_player_response):
    execute.side_effect = [
        _response(_web_response()),
        _response(recorded_player_response),
    ]

    yt = YouTube(VIDEO_URL)
    streams = yt.streams

    data = recorded_player_response['streamingData']
    assert len(streams) == len(data['formats'] + data['adaptiveFormats'])
    assert streams.get_highest_resolution() is not None
    assert yt.title == recorded_player_response['videoDetails']['title']
    # Neither the watch page nor base.js is fetched
    get.assert_not_called()
    sent = _sent(execute)
    assert [c for c, _ in sent] == [WEB, VISION_OS]
    assert sent[1][1]['videoId'] == 'QRS8MkLhQmM'
    assert sent[1][1]['context']['client']['visitorData'] == VISITOR_DATA


@mock.patch('pytube.request.get')
@mock.patch('pytube.innertube.request._execute_request')
def test_streams_end_to_end_with_fallback_client(
    execute, get, recorded_player_response
):
    execute.side_effect = [
        _response(_web_response()),
        _response(_unplayable('This video is not available')),
        _response(recorded_player_response),
    ]

    yt = YouTube(VIDEO_URL)
    yt.fallback_clients = ['ANDROID_VR']
    assert len(yt.streams) > 0
    sent = _sent(execute)
    assert [c for c, _ in sent] == [WEB, VISION_OS, ANDROID_VR]
    # The fallback request carries the same visitorData
    assert sent[2][1]['context']['client']['visitorData'] == VISITOR_DATA


@mock.patch('pytube.request.get')
@mock.patch('pytube.innertube.request._execute_request')
def test_streams_unavailable_to_every_client(execute, get):
    execute.side_effect = [
        _response(_web_response()),
        _response(_unplayable('The page needs to be reloaded.')),
        _response(_unplayable('The page needs to be reloaded.')),
    ]

    yt = YouTube(VIDEO_URL)
    yt.fallback_clients = ['ANDROID_VR']
    with pytest.raises(VideoUnavailable):
        yt.streams
    # No age-gate client after the fallback
    assert [c for c, _ in _sent(execute)] == [WEB, VISION_OS, ANDROID_VR]


@mock.patch('pytube.request.get')
@mock.patch('pytube.innertube.request._execute_request')
def test_player_request_sent_without_visitor_data_if_none_found(
    execute, get, recorded_player_response
):
    get.return_value = '<html>no initial data</html>'
    execute.side_effect = [
        _response(_web_response(None)),
        _response(recorded_player_response),
    ]

    yt = YouTube(VIDEO_URL)
    assert len(yt.streams) > 0
    client_name, body = _sent(execute)[1]
    assert client_name == VISION_OS
    assert 'visitorData' not in body['context']['client']


@mock.patch('pytube.innertube.request._execute_request')
def test_client_argument_is_used_without_repeating_it_as_fallback(execute):
    execute.side_effect = [
        _response(_web_response()),
        _response(_unplayable('This video is not available')),
    ]

    yt = YouTube(VIDEO_URL, client='ANDROID_VR')
    assert yt.fallback_clients == []
    with pytest.raises(VideoUnavailable):
        yt.streams
    assert [c for c, _ in _sent(execute)] == [WEB, ANDROID_VR]


@mock.patch('pytube.__main__.FALLBACK_CLIENTS', ('ANDROID_VR', 'VISION_OS'))
def test_fallback_clients_leave_out_the_chosen_client():
    assert YouTube(VIDEO_URL).fallback_clients == ['ANDROID_VR']
    assert YouTube(VIDEO_URL, client='IOS').fallback_clients == [
        'ANDROID_VR', 'VISION_OS'
    ]


@pytest.mark.parametrize('body, error', [
    (_status('LOGIN_REQUIRED', 'Sign in to confirm your age'), AgeRestrictedError),
    (_status('LOGIN_REQUIRED', 'This video may be inappropriate for some users.'),
     AgeRestrictedError),
    (_status('LOGIN_REQUIRED', 'This video is private.'), VideoPrivate),
    (_status('ERROR', 'Video unavailable'), VideoUnavailable),
    (_status('ERROR', 'This video is unavailable'), VideoUnavailable),
])
@mock.patch('pytube.request.get')
@mock.patch('pytube.innertube.request._execute_request')
def test_unavailable_videos_raise_from_player_response(execute, get, body, error):
    execute.side_effect = [_response(_web_response()), _response(body)]

    yt = YouTube(VIDEO_URL)
    with pytest.raises(error):
        yt.streams
    get.assert_not_called()


@mock.patch('pytube.request.stream')
@mock.patch('pytube.innertube.request._execute_request')
def test_download_end_to_end(execute, stream, tmp_path, recorded_player_response):
    execute.side_effect = [
        _response(_web_response()),
        _response(recorded_player_response),
    ]
    stream.return_value = iter([b'abc', b'def'])

    yt = YouTube(VIDEO_URL)
    video = yt.streams.get_highest_resolution()
    video._filesize = 6  # what the mocked download delivers
    path = video.download(output_path=str(tmp_path), filename='video.mp4')
    with open(path, 'rb') as fh:
        assert fh.read() == b'abcdef'
    # The stream url is the one YouTube returned, unchanged
    expected = {
        f['url'] for f in recorded_player_response['streamingData']['formats']
    }
    assert stream.call_args[0][0] in expected


@mock.patch('pytube.innertube.request._execute_request')
def test_po_token_verifier_injects_visitor_data_and_po_token_once(
    execute, recorded_player_response
):
    execute.side_effect = [
        _response(_unplayable('This video is not available')),
        _response(recorded_player_response),
    ]
    calls = []

    def verifier():
        calls.append(1)
        return ('vd-from-verifier', 'po-token-123')

    yt = YouTube(VIDEO_URL, po_token_verifier=verifier)
    yt.fallback_clients = ['ANDROID_VR']
    assert len(yt.streams) > 0
    assert len(calls) == 1
    sent = _sent(execute)
    assert [c for c, _ in sent] == [VISION_OS, ANDROID_VR]
    for _, body in sent:
        assert body['context']['client']['visitorData'] == 'vd-from-verifier'
        assert body['serviceIntegrityDimensions'] == {'poToken': 'po-token-123'}


@mock.patch('pytube.innertube.request._execute_request')
def test_player_omits_service_integrity_without_po_token(execute, recorded_player_response):
    execute.return_value = _response(recorded_player_response)
    from pytube.innertube import InnerTube

    InnerTube(client='VISION_OS').player('dQw4w9WgXcQ')
    _, body = _sent(execute)[0]
    assert 'serviceIntegrityDimensions' not in body


def test_innertube_oauth_cache_dir_override_and_env(tmp_path, monkeypatch):
    import os

    from pytube.innertube import InnerTube

    explicit_dir = tmp_path / 'explicit' / 'nested'
    it = InnerTube(client='VISION_OS', cache_dir=explicit_dir)
    it.access_token = 'tok'
    it.refresh_token = 'ref'
    it.expires = 9999999999
    it.cache_tokens()
    token_file = explicit_dir / 'tokens.json'
    assert token_file.is_file()
    if os.name == 'posix':
        import stat
        assert stat.S_IMODE(explicit_dir.stat().st_mode) == 0o700
        assert stat.S_IMODE(token_file.stat().st_mode) == 0o600

    env_dir = tmp_path / 'env-cache'
    monkeypatch.setenv('PYTUBE_OAUTH_CACHE_DIR', str(env_dir))
    it_env = InnerTube(client='VISION_OS')
    assert it_env.cache_dir == env_dir
    assert it_env.token_file == str(env_dir / 'tokens.json')

    if os.name == 'posix':
        sym_dir = tmp_path / 'sym-cache'
        sym_dir.mkdir()
        victim = tmp_path / 'victim.txt'
        victim.write_text('keep')
        (sym_dir / 'tokens.json').symlink_to(victim)
        it_sym = InnerTube(client='VISION_OS', cache_dir=sym_dir)
        it_sym.access_token = 'tok'
        it_sym.refresh_token = 'ref'
        it_sym.expires = 9999999999
        with pytest.raises(PermissionError, match='symlinked'):
            it_sym.cache_tokens()
        assert victim.read_text() == 'keep'


# next and browse


def _call(execute):
    """(endpoint path, query, request body) of the last innertube call."""
    from urllib import parse
    url = parse.urlparse(execute.call_args[0][0])
    return url.path, dict(parse.parse_qsl(url.query)), execute.call_args[1]['data']


@mock.patch('pytube.innertube.request._execute_request')
def test_next_sends_the_video_in_the_body(execute):
    execute.return_value = _response({})
    InnerTube('WEB').next('2lAe1cqCOXo')
    path, query, data = _call(execute)
    assert path == '/youtubei/v1/next'
    assert data['videoId'] == '2lAe1cqCOXo'
    assert 'videoId' not in query
    assert 'continuation' not in data and 'playlistId' not in data
    assert data['context']['client']['clientName'] == 'WEB'


@mock.patch('pytube.innertube.request._execute_request')
def test_next_passes_its_timeout_on(execute):
    execute.return_value = _response({})
    InnerTube('WEB').next('2lAe1cqCOXo', timeout=3)
    assert execute.call_args[1]['timeout'] == 3


@mock.patch('pytube.innertube.request._execute_request')
def test_next_takes_a_playlist_or_a_continuation(execute):
    execute.return_value = _response({})
    InnerTube('WEB').next(video_id='2lAe1cqCOXo', playlist_id='PLabc')
    _, _, data = _call(execute)
    assert (data['videoId'], data['playlistId']) == ('2lAe1cqCOXo', 'PLabc')

    InnerTube('WEB').next(continuation='token')
    _, _, data = _call(execute)
    assert data['continuation'] == 'token'
    assert 'videoId' not in data


@mock.patch('pytube.innertube.request._execute_request')
def test_browse_continuation_sends_visitor_data(execute):
    execute.return_value = _response({'ok': True})
    it = InnerTube('WEB')
    assert it.browse(continuation='token', visitor_data='vd') == {'ok': True}
    path, _, data = _call(execute)
    assert path == '/youtubei/v1/browse'
    assert data['continuation'] == 'token'
    assert data['context']['client']['visitorData'] == 'vd'
    assert 'browseId' not in data


@mock.patch('pytube.innertube.request._execute_request')
def test_browse_a_page(execute):
    execute.return_value = _response({})
    InnerTube('WEB').browse(browse_id='UCabc', params='EgZ2aWRlb3M%3D')
    _, _, data = _call(execute)
    assert (data['browseId'], data['params']) == ('UCabc', 'EgZ2aWRlb3M%3D')
    assert 'continuation' not in data
    assert 'visitorData' not in data['context']['client']
