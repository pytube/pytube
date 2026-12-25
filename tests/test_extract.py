"""Unit tests for the :module:`extract <extract>` module."""
import re
from datetime import datetime

import pytest

from pytube import extract
from pytube.exceptions import RegexMatchError


def test_extract_video_id():
    url = "https://www.youtube.com/watch?v=2lAe1cqCOXo"
    video_id = extract.video_id(url)
    assert video_id == "2lAe1cqCOXo"


def test_info_url(age_restricted):
    video_info_url = extract.video_info_url_age_restricted(
        video_id="QRS8MkLhQmM", embed_html=age_restricted["embed_html"],
    )
    assert video_info_url.startswith('https://www.youtube.com/get_video_info')
    assert 'video_id=QRS8MkLhQmM' in video_info_url


def test_info_url_age_restricted(cipher_signature):
    video_info_url = extract.video_info_url(
        video_id=cipher_signature.video_id,
        watch_url=cipher_signature.watch_url,
    )
    assert video_info_url.startswith('https://www.youtube.com/get_video_info')
    assert 'video_id=2lAe1cqCOXo' in video_info_url


def test_js_url(cipher_signature):
    expected = (
        r"https://youtube.com/s/player/([\w\d]+)/player_ias.vflset/en_US/base.js"
    )
    result = extract.js_url(cipher_signature.watch_html)
    match = re.search(expected, result)
    assert match is not None


def test_age_restricted(age_restricted):
    assert extract.is_age_restricted(age_restricted["watch_html"])


def test_non_age_restricted(cipher_signature):
    assert not extract.is_age_restricted(cipher_signature.watch_html)


def test_is_private(private):
    assert extract.is_private(private['watch_html'])


def test_not_is_private(cipher_signature):
    assert not extract.is_private(cipher_signature.watch_html)


def test_recording_available(cipher_signature):
    assert extract.recording_available(cipher_signature.watch_html)


def test_publish_date(cipher_signature):
    expected = datetime(2019, 12, 5)
    assert cipher_signature.publish_date == expected
    assert extract.publish_date('') is None


def test_not_recording_available(missing_recording):
    assert not extract.recording_available(missing_recording['watch_html'])


def test_mime_type_codec():
    mime_type, mime_subtype = extract.mime_type_codec(
        'audio/webm; codecs="opus"'
    )
    assert mime_type == "audio/webm"
    assert mime_subtype == ["opus"]


def test_mime_type_codec_with_no_match_should_error():
    with pytest.raises(RegexMatchError):
        extract.mime_type_codec("audio/webm")


def test_get_ytplayer_config_with_no_match_should_error():
    with pytest.raises(RegexMatchError):
        extract.get_ytplayer_config("")


def test_get_ytplayer_js_with_no_match_should_error():
    with pytest.raises(RegexMatchError):
        extract.get_ytplayer_js("")


def test_initial_data_missing():
    with pytest.raises(RegexMatchError):
        extract.initial_data('')


def test_initial_data(stream_dict):
    initial_data = extract.initial_data(stream_dict)
    assert 'contents' in initial_data


def test_initial_data_element_without_content_is_a_missing_match():
    # Not an IndexError, which the callers' fallbacks would not catch.
    with pytest.raises(RegexMatchError):
        extract.initial_data('<script id="yt-initial-data" type="application/json">')


def test_initial_data_from_json_element():
    # The page's loader reads the element instead of assigning an object.
    html = (
        '<script id="yt-initial-data" type="application/json" nonce="x">'
        '{"contents": {"note": "a } in a string"}}</script>'
        '<script nonce="x">var ytDataEl = document.getElementById'
        "('yt-initial-data'); window['ytInitialData'] = "
        'JSON.parse(ytDataEl.textContent);</script>'
    )
    assert extract.initial_data(html) == {
        'contents': {'note': 'a } in a string'}
    }


@pytest.mark.parametrize(
    "url,expected",
    [
        ("https://www.youtube.com/c/ProgrammingKnowledge/videos",
         "/c/ProgrammingKnowledge"),
        ("https://www.youtube.com/channel/UCs6nmQViDpUw0nuIx9c_WvA",
         "/channel/UCs6nmQViDpUw0nuIx9c_WvA"),
        ("https://www.youtube.com/@ProgrammingKnowledge", "/@ProgrammingKnowledge"),
        ("https://www.youtube.com/@ProgrammingKnowledge/videos",
         "/@ProgrammingKnowledge"),
        ("https://youtube.com/@some.handle-name_1/streams", "/@some.handle-name_1"),
    ],
)
def test_channel_name(url, expected):
    assert extract.channel_name(url) == expected


def test_channel_name_no_match_should_error():
    with pytest.raises(RegexMatchError):
        extract.channel_name("https://www.youtube.com/watch?v=dQw4w9WgXcQ")


@pytest.mark.parametrize(
    "url",
    [
        "https://kiwico.com/veritasium50",
        "https://notyoutube.com/watch?v=dQw4w9WgXcQ",
        "https://evil-youtube.com/watch?v=dQw4w9WgXcQ",
    ],
)
def test_extract_video_id_rejects_non_youtube_host(url):
    with pytest.raises(RegexMatchError):
        extract.video_id(url)


@pytest.mark.parametrize(
    "url,expected",
    [
        ("https://www.youtube.com/watch?v=2lAe1cqCOXo", "2lAe1cqCOXo"),
        ("https://youtu.be/2lAe1cqCOXo", "2lAe1cqCOXo"),
        ("https://m.youtube.com/watch?v=2lAe1cqCOXo", "2lAe1cqCOXo"),
        ("https://www.youtube-nocookie.com/embed/2lAe1cqCOXo", "2lAe1cqCOXo"),
        ("/watch?v=2lAe1cqCOXo", "2lAe1cqCOXo"),
    ],
)
def test_extract_video_id_valid_urls(url, expected):
    assert extract.video_id(url) == expected


# apply_po_token


def test_apply_po_token_sets_pot_and_keeps_the_rest_of_the_url():
    manifest = [
        {'url': 'https://rr1.example.invalid/videoplayback?a=1&sig=AB%3D%3D&n=x'},
        {'url': 'https://rr1.example.invalid/videoplayback?a=1&pot=old&b=2'},
        {'itag': 140},  # served only through server ABR: no url
    ]
    extract.apply_po_token(manifest, {}, 'tok/+=')
    assert manifest[0]['url'] == (
        'https://rr1.example.invalid/videoplayback?a=1&sig=AB%3D%3D&n=x&pot=tok%2F%2B%3D'
    )
    assert manifest[1]['url'] == (
        'https://rr1.example.invalid/videoplayback?a=1&b=2&pot=tok%2F%2B%3D'
    )
    assert 'url' not in manifest[2]


def test_apply_po_token_to_url_without_query():
    manifest = [{'url': 'https://example.invalid/videoplayback'}]
    extract.apply_po_token(manifest, {}, 'tok')
    assert manifest[0]['url'] == 'https://example.invalid/videoplayback?pot=tok'
