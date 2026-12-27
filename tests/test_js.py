"""The pytube[js] solver, its use in extract, and the clients that need it."""
import json
from unittest import mock

import pytest

from pytube import YouTube, exceptions, extract, js
from pytube.innertube import InnerTube

PLAYER = 'var player = 1;'
URL = 'https://rr1.googlevideo.com/videoplayback?itag=18&expire=1&n=OLDN'


@pytest.fixture(autouse=True)
def clear_answers():
    js._answers.clear()


def _answer(command, script, js_url):
    request = json.loads(script.rsplit('jsc.default(', 1)[1].split('))', 1)[0])
    assert request['player'] == PLAYER
    responses = [
        {'type': 'result', 'data': {c: c[::-1] for c in r['challenges']}}
        for r in request['requests']
    ]
    return json.dumps({'type': 'result', 'responses': responses})


def _with_solver(monkeypatch, run=_answer):
    monkeypatch.setattr(js, '_bundles', lambda: ('/*lib*/', '/*core*/'))
    monkeypatch.setattr(js, 'runtime', lambda: ('node',))
    monkeypatch.setattr(js, '_run', run)


def test_solve_asks_once_for_each_challenge(monkeypatch):
    run = mock.Mock(side_effect=_answer)
    _with_solver(monkeypatch, run)
    assert js.solve(PLAYER, n=['ab', 'ab'], sig=['cd']) == (
        {'ab': 'ba'}, {'cd': 'dc'}
    )
    assert js.solve(PLAYER, n=['ab'], sig=['cd']) == ({'ab': 'ba'}, {'cd': 'dc'})
    assert run.call_count == 1  # the second call is answered from memory


def test_solve_reports_what_the_solver_could_not_do(monkeypatch):
    bad = json.dumps({'type': 'result', 'responses': [
        {'type': 'error', 'error': 'Failed to extract n function'}
    ]})
    _with_solver(monkeypatch, lambda *a: bad)
    with pytest.raises(exceptions.InterpretationError, match='extract n'):
        js.solve(PLAYER, n=['x'], js_url='https://x/base.js')


def test_missing_extra_or_runtime_say_how_to_install(monkeypatch):
    monkeypatch.setattr('importlib.util.find_spec', lambda name: None)
    with pytest.raises(exceptions.JSSolverUnavailable, match=r'pytube\[js\]'):
        js.solve(PLAYER, n=['x'])
    assert not js.available()

    monkeypatch.setattr(js, '_bundles', lambda: ('', ''))
    monkeypatch.setattr('shutil.which', lambda name: None)
    with pytest.raises(exceptions.JSSolverUnavailable, match='runtime'):
        js.solve(PLAYER, n=['x'])


def test_runtime_prefers_node_and_runs_deno_and_bun_with_run(monkeypatch):
    found = {'deno': '/bin/deno', 'bun': '/bin/bun'}
    monkeypatch.setattr('shutil.which', found.get)
    assert js.runtime() == ('/bin/deno', 'run')
    found['node'] = '/bin/node'
    assert js.runtime() == ('/bin/node',)


def test_apply_signature_deciphers_sig_and_n(monkeypatch):
    _with_solver(monkeypatch)
    manifest = [
        {'itag': 18, 'url': URL, 's': 'SIG', 'sp': 'sig'},
        {'itag': 22, 'url': URL + '&sig=ready'},  # signed; only n
        {'itag': 5, 'url': URL + '&ratebypass=yes'},  # n isn't throttled
        {'itag': 140},  # SABR: no url
    ]
    extract.apply_signature(manifest, {}, PLAYER)
    assert 'sig=GIS' in manifest[0]['url'] and 'n=NDLO' in manifest[0]['url']
    assert 'sig=ready' in manifest[1]['url'] and 'n=NDLO' in manifest[1]['url']
    assert 'n=OLDN' in manifest[2]['url']
    assert 'url' not in manifest[3]


def test_apply_signature_uses_the_signature_parameter_name(monkeypatch):
    _with_solver(monkeypatch)
    manifest = [{'itag': 18, 'url': URL, 's': 'SIG', 'sp': 'lsig'}]
    extract.apply_signature(manifest, {}, PLAYER)
    assert 'lsig=GIS' in manifest[0]['url']


def test_apply_signature_without_extra_says_how_to_install(monkeypatch):
    monkeypatch.setattr(js, 'available', lambda: False)
    with pytest.raises(exceptions.JSSolverUnavailable, match=r'pytube\[js\]'):
        extract.apply_signature(
            [{'itag': 18, 'url': URL, 's': 'SIG'}], {}, 'no cipher in here'
        )
    # It is still an ExtractError, as it was before.
    assert issubclass(exceptions.JSSolverUnavailable, exceptions.ExtractError)


def test_apply_n_to_url_leaves_urls_alone_without_solver(monkeypatch):
    monkeypatch.setattr(js, 'available', lambda: False)
    assert extract.apply_n_to_url(URL, PLAYER) == URL


def test_signature_timestamp_is_read_from_the_player():
    assert extract.signature_timestamp('a,signatureTimestamp:20802,b') == 20802
    assert extract.signature_timestamp('sts=19999;') == 19999
    assert extract.signature_timestamp('nothing') is None


def test_new_clients_decipher_and_send_the_timestamp():
    for client in ('TV', 'TV_SIMPLY', 'WEB_SAFARI'):
        assert InnerTube(client=client).require_js_player is True


@mock.patch('pytube.innertube.InnerTube._call_api')
def test_player_sends_signature_timestamp_and_reload_token(call_api):
    tube = InnerTube(client='TV')
    tube.insert_signature_timestamp(20802)
    tube.player('vid')
    assert call_api.call_args[0][2]['playbackContext'] == {
        'contentPlaybackContext': {'signatureTimestamp': 20802}
    }
    tube.player('vid', reload_token='tok')
    context = call_api.call_args[0][2]['playbackContext']
    assert context['contentPlaybackContext']['signatureTimestamp'] == 20802
    assert context['reloadPlaybackContext']['reloadPlaybackParams'] == {
        'token': 'tok'
    }
    plain = InnerTube()
    plain.player('vid')
    assert 'playbackContext' not in call_api.call_args[0][2]


# YouTube


def _yt():
    return YouTube('https://www.youtube.com/watch?v=2lAe1cqCOXo')


@mock.patch.object(YouTube, 'js', new_callable=mock.PropertyMock)
@mock.patch.object(YouTube, 'visitor_data', new_callable=mock.PropertyMock)
@mock.patch('pytube.innertube.InnerTube.player')
def test_only_deciphering_clients_get_the_signature_timestamp(
    player, visitor_data, player_js
):
    player_js.return_value = 'signatureTimestamp:20802'
    visitor_data.return_value = 'vd'
    player.return_value = {}
    yt = _yt()
    yt.client = 'TV'
    yt.vid_info
    # InnerTube.player is patched, so look at what the client was given.
    assert yt.signature_timestamp == 20802
    with mock.patch(
        'pytube.innertube.InnerTube.insert_signature_timestamp'
    ) as insert:
        yt = _yt()
        yt.vid_info  # VISION_OS
        insert.assert_not_called()
        yt = _yt()
        yt.client = 'WEB_SAFARI'
        yt.vid_info
        insert.assert_called_once_with(20802)


def test_sabr_properties_read_the_player_response():
    yt = _yt()
    yt._vid_info = {
        'streamingData': {'serverAbrStreamingUrl': 'https://sabr/x'},
        'playerConfig': {'mediaCommonConfig': {'mediaUstreamerRequestConfig': {
            'videoPlaybackUstreamerConfig': 'CFG'}}},
    }
    assert yt.server_abr_streaming_url == 'https://sabr/x'
    assert yt.video_playback_ustreamer_config == 'CFG'
    yt._vid_info = {'playabilityStatus': {'status': 'OK'}}
    assert yt.server_abr_streaming_url is None
    assert yt.video_playback_ustreamer_config is None


@mock.patch.object(YouTube, 'visitor_data', new_callable=mock.PropertyMock)
@mock.patch('pytube.innertube.InnerTube.player')
def test_vid_info_tries_next_client_when_streaming_data_is_missing(
    player, visitor_data
):
    visitor_data.return_value = 'vd'
    bot = {'playabilityStatus': {
        'status': 'LOGIN_REQUIRED', 'reason': "Sign in to confirm you're not a bot"
    }}
    ok = {'playabilityStatus': {'status': 'OK'}, 'streamingData': {}}
    player.side_effect = [bot, ok]
    yt = _yt()
    yt.fallback_clients = ['ANDROID_VR']
    assert yt.vid_info is ok
    assert yt._vid_info_client == 'ANDROID_VR'


@mock.patch.object(YouTube, 'visitor_data', new_callable=mock.PropertyMock)
@mock.patch('pytube.innertube.InnerTube.player')
def test_vid_info_keeps_first_answer_if_no_client_has_streams(
    player, visitor_data
):
    visitor_data.return_value = 'vd'
    bot = {'playabilityStatus': {'status': 'LOGIN_REQUIRED', 'reason': 'x'}}
    player.side_effect = [bot, OSError('down'), {'playabilityStatus': {}}]
    yt = _yt()
    yt.fallback_clients = ['ANDROID_VR', 'IOS']
    assert yt.vid_info is bot
    assert yt._vid_info_client == 'VISION_OS'
