"""Tests for InnerTube client selection, visitorData and client fallback."""
import json
from unittest import mock

import pytest

from pytube import YouTube, extract, innertube
from pytube.exceptions import RegexMatchError
from pytube.innertube import InnerTube
from tests.conftest import load_playback_file


def _response(body):
    response = mock.Mock()
    response.read.return_value = json.dumps(body).encode('utf-8')
    return response


def test_default_client_needs_no_js_player():
    it = InnerTube()
    assert it.client_name == 'VISION_OS'
    assert it.context['client']['clientName'] == 'VISIONOS'
    assert it.require_js_player is False
    assert InnerTube(client='IOS').require_js_player is False


def test_clients_without_flag_need_js_player():
    assert InnerTube(client='WEB').require_js_player is True
    assert InnerTube(client='ANDROID_MUSIC').require_js_player is True


def test_insert_visitor_data_does_not_leak_between_instances():
    first = InnerTube(client='VISION_OS')
    first.insert_visitor_data('abc123')
    assert first.context['client']['visitorData'] == 'abc123'
    assert 'visitorData' not in InnerTube(client='VISION_OS').context['client']
    assert 'visitorData' not in (
        innertube._default_clients['VISION_OS']['context']['client']
    )


def test_insert_visitor_data_ignores_empty_value():
    it = InnerTube()
    it.insert_visitor_data(None)
    assert 'visitorData' not in it.context['client']


@mock.patch('pytube.innertube.request._execute_request')
def test_player_request_shape(execute):
    execute.return_value = _response({'playabilityStatus': {'status': 'OK'}})
    it = InnerTube(client='VISION_OS')
    it.insert_visitor_data('vd')
    it.player('2lAe1cqCOXo')

    url, method = execute.call_args[0][:2]
    headers = execute.call_args[1]['headers']
    data = execute.call_args[1]['data']
    assert url == 'https://www.youtube.com/youtubei/v1/player?prettyPrint=false'
    assert method == 'POST'
    assert headers['X-Youtube-Client-Name'] == '101'
    assert data['videoId'] == '2lAe1cqCOXo'
    assert data['contentCheckOk'] is True
    assert data['context']['client']['clientName'] == 'VISIONOS'
    assert data['context']['client']['visitorData'] == 'vd'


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


def _unplayable(reason):
    return {'playabilityStatus': {'status': 'UNPLAYABLE', 'reason': reason}}


@mock.patch.object(YouTube, 'visitor_data', new_callable=mock.PropertyMock)
@mock.patch('pytube.innertube.InnerTube.player')
def test_vid_info_falls_back_to_ios(player, visitor_data):
    visitor_data.return_value = 'vd'
    ok = {'playabilityStatus': {'status': 'OK'}, 'streamingData': {}}
    player.side_effect = [_unplayable('The page needs to be reloaded.'), ok]

    yt = YouTube('https://www.youtube.com/watch?v=2lAe1cqCOXo')
    assert yt.vid_info is ok
    assert yt._vid_info_client == 'IOS'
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


@mock.patch('pytube.innertube.InnerTube.player')
def test_visitor_data_falls_back_to_web_player(player):
    player.return_value = {'responseContext': {'visitorData': 'from-web'}}
    yt = YouTube('https://www.youtube.com/watch?v=2lAe1cqCOXo')
    yt._initial_data = {'responseContext': {}}
    assert yt.visitor_data == 'from-web'


def test_visitor_data_from_watch_page():
    yt = YouTube('https://www.youtube.com/watch?v=2lAe1cqCOXo')
    yt._initial_data = {'responseContext': {'visitorData': 'from-page'}}
    assert yt.visitor_data == 'from-page'


@mock.patch('pytube.request.get')
@mock.patch.object(YouTube, 'check_availability')
def test_fmt_streams_skips_js_for_clients_without_js_player(check, get):
    get.side_effect = AssertionError('base.js should not be fetched')
    pb = load_playback_file('yt-video-QRS8MkLhQmM-html.json.gz')
    yt = YouTube(pb['url'])
    yt._vid_info = pb['vid_info']
    yt._vid_info_client = 'VISION_OS'
    yt._title = 'title'

    streams = yt.fmt_streams
    assert streams
    assert all(s.url.startswith('https://') for s in streams)
    get.assert_not_called()
