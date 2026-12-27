import os
from http.client import IncompleteRead
from unittest import mock
from urllib.error import HTTPError, URLError

import pytest

from pytube import request
from pytube.exceptions import (
    MaxRetriesExceeded,
    RegexMatchError,
    UnconfirmedDownload,
)


@mock.patch("pytube.request.urlopen")
def test_streaming(mock_urlopen):
    # Given
    fake_stream_binary = [
        os.urandom(8 * 1024),
        os.urandom(8 * 1024),
        os.urandom(8 * 1024),
        None,
    ]
    mock_response = mock.Mock()
    mock_response.read.side_effect = fake_stream_binary
    mock_response.info.return_value = {
        "Content-Length": "24576",
        "Content-Range": "bytes 200-1000/24576",
    }
    mock_urlopen.return_value = mock_response
    # When
    response = request.stream("http://fakeassurl.gov/streaming_test")
    # Then
    assert len(b''.join(response)) == 3 * 8 * 1024
    assert mock_response.read.call_count == 4


@mock.patch('pytube.request.urlopen')
def test_timeout(mock_urlopen):
    exc = URLError(reason=TimeoutError('timed_out'))
    mock_urlopen.side_effect = exc
    generator = request.stream('http://fakeassurl.gov/timeout_test', timeout=1)
    with pytest.raises(MaxRetriesExceeded):
        next(generator)


@mock.patch("pytube.request.urlopen")
def test_headers(mock_urlopen):
    response = mock.Mock()
    response.info.return_value = {"content-length": "16384"}
    mock_urlopen.return_value = response
    response = request.head("http://fakeassurl.gov")
    assert response == {"content-length": "16384"}


@mock.patch("pytube.request.urlopen")
def test_get(mock_urlopen):
    response = mock.Mock()
    response.read.return_value = b"<html></html>"
    mock_urlopen.return_value = response
    response = request.get("http://fakeassurl.gov")
    assert response == "<html></html>"


def test_get_non_http():
    with pytest.raises(ValueError):  # noqa: PT011
        request.get("file://bad")


# stream() resilience


def _response(*reads, length='6'):
    """A urlopen response whose read() gives each of reads (an exception is raised)."""
    response = mock.Mock()
    response.read.side_effect = list(reads)
    response.info.return_value = {'Content-Length': length}
    return response


def _ranges(mock_urlopen):
    """The ``range=`` of each request made, probe for the size excluded."""
    ranges = [
        call.args[0].full_url.rsplit('range=', 1)[1]
        for call in mock_urlopen.call_args_list
    ]
    return [r for r in ranges if r != '0-99999999999']


@mock.patch('pytube.request.urlopen')
def test_stream_retries_server_errors(mock_urlopen):
    error = HTTPError('http://x', 503, 'Service Unavailable', None, None)
    # The size probe is a request of its own, so it gets a response too.
    mock_urlopen.side_effect = [error, error, _response(b'abcdef', b''),
                                _response(b'unused')]
    chunks = list(request.stream('http://x/?a=b', max_retries=2))
    assert b''.join(chunks) == b'abcdef'


@mock.patch('pytube.request.stream')
def test_seq_stream_follows_the_segments_the_header_counts(stream):
    stream.side_effect = [
        iter([b'head', b'er\r\nSegment-Count: 2\r\n']), iter([b'a']), iter([b'b']),
    ]
    assert b''.join(request.seq_stream('http://x/?a=b')) == (
        b'header\r\nSegment-Count: 2\r\nab')
    assert [call.args[0].rsplit('sq=', 1)[1] for call in stream.call_args_list] == [
        '0', '1', '2']


@mock.patch('pytube.request.stream')
def test_seq_stream_chunks_stay_within_range_size(stream):
    stream.side_effect = [iter([b'Segment-Count: 1\r\n']), iter([b'ab'])]
    chunks = list(request.seq_stream('http://x/?a=b', range_size=4))
    assert b''.join(chunks) == b'Segment-Count: 1\r\nab'
    assert max(len(chunk) for chunk in chunks) <= 4


@mock.patch('pytube.request.stream')
def test_seq_stream_yields_nothing_when_the_header_has_no_segment_count(stream):
    stream.return_value = iter([b'some other header'])
    with pytest.raises(RegexMatchError):
        next(request.seq_stream('http://x/?a=b'))


@mock.patch('pytube.request.urlopen')
def test_stream_asks_for_the_size_again_when_the_probe_failed(mock_urlopen):
    error = HTTPError('http://x', 503, 'Service Unavailable', None, None)
    mock_urlopen.side_effect = [
        _response(b'abcd'), error,  # the first range, then the size probe fails
        _response(b'abcd', b''), _response(b'', length='6'),
        _response(b'ef', b''),
    ]
    chunks = list(request.stream('http://x/?a=b', range_size=4, max_retries=1))
    assert b''.join(chunks) == b'abcdef'


@mock.patch('pytube.request.urlopen')
def test_stream_gives_up_on_server_errors(mock_urlopen):
    mock_urlopen.side_effect = HTTPError('http://x', 502, 'Bad Gateway', None, None)
    with pytest.raises(MaxRetriesExceeded) as raised:
        list(request.stream('http://x/?a=b', max_retries=2))
    assert mock_urlopen.call_count == 3
    assert raised.value.__cause__.code == 502


@mock.patch('pytube.request.urlopen')
def test_stream_without_retries_raises_the_server_error(mock_urlopen):
    mock_urlopen.side_effect = HTTPError('http://x', 503, 'Unavailable', None, None)
    with pytest.raises(HTTPError):
        list(request.stream('http://x/?a=b'))
    assert mock_urlopen.call_count == 1


@pytest.mark.parametrize('code', [403, 404])
@mock.patch('pytube.request.urlopen')
def test_stream_does_not_retry_client_errors(mock_urlopen, code):
    # A 404 means a segmented stream: Stream.download falls back on it.
    mock_urlopen.side_effect = HTTPError('http://x', code, 'No', None, None)
    with pytest.raises(HTTPError):
        list(request.stream('http://x/?a=b', max_retries=3))
    assert mock_urlopen.call_count == 1


@mock.patch('pytube.request.urlopen')
def test_stream_keeps_partial_data_of_incomplete_read(mock_urlopen):
    first = _response(IncompleteRead(b'abc', 3))
    # Asks again for what is missing: bytes 3-5.
    second = _response(b'def', b'')
    mock_urlopen.side_effect = [first, _response(b''), second]
    chunks = list(request.stream('http://x/?a=b', max_retries=1))
    assert chunks == [b'abc', b'def']
    assert _ranges(mock_urlopen) == ['0-9437183', '3-5']


@mock.patch('pytube.request.urlopen')
def test_stream_incomplete_read_without_retries_still_yields_what_arrived(mock_urlopen):
    mock_urlopen.side_effect = [_response(IncompleteRead(b'abc', 3)), _response(b'')]
    generator = request.stream('http://x/?a=b')
    assert next(generator) == b'abc'
    with pytest.raises(MaxRetriesExceeded):
        next(generator)


@mock.patch('pytube.request.urlopen')
def test_stream_retries_read_timeouts(mock_urlopen):
    mock_urlopen.side_effect = [
        _response(TimeoutError('timed out')), _response(b''),
        _response(b'abcdef', b''),
    ]
    assert b''.join(request.stream('http://x/?a=b', max_retries=1)) == b'abcdef'


@mock.patch('pytube.request.urlopen')
def test_stream_range_size_sets_the_request_ranges_without_global_change(mock_urlopen):
    before = request.default_range_size
    mock_urlopen.side_effect = [
        _response(b'abcd', b''), _response(b'', length='6'),
        _response(b'ef', b''),
    ]
    chunks = list(request.stream('http://x/?a=b', range_size=4))
    assert chunks == [b'abcd', b'ef']
    assert _ranges(mock_urlopen) == ['0-3', '4-5']
    assert request.default_range_size == before


@mock.patch('pytube.request.urlopen')
def test_stream_none_max_retries_means_none(mock_urlopen):
    mock_urlopen.side_effect = URLError(reason=TimeoutError('timed_out'))
    with pytest.raises(MaxRetriesExceeded):
        list(request.stream('http://x/?a=b', max_retries=None))


@mock.patch('pytube.request.urlopen')
def test_stream_retries_incomplete_read_while_opening(mock_urlopen):
    # A truncated redirect body: none of it is part of the stream.
    mock_urlopen.side_effect = [
        IncompleteRead(b'<html>', 3), _response(b'abcdef', b''), _response(b'')]
    assert list(request.stream('http://x/?a=b', max_retries=1)) == [b'abcdef']
    assert _ranges(mock_urlopen) == ['0-9437183', '0-9437183']


@mock.patch('pytube.request.urlopen')
def test_stream_asks_for_the_size_again_after_an_unreadable_one(mock_urlopen):
    mock_urlopen.side_effect = [
        _response(b'ab', b''), _response(b'', length='?'),  # a short range
        _response(b'cd', b''), _response(b'', length='6'),
        _response(b'ef', b''),
    ]
    # Without the second probe the download would stop at the provisional size.
    chunks = list(request.stream('http://x/?a=b', range_size=4))
    assert b''.join(chunks) == b'abcdef'


@mock.patch('pytube.request.urlopen')
def test_stream_gives_up_when_nothing_more_arrives(mock_urlopen):
    mock_urlopen.side_effect = [_response(b'abc', b''), _response(b'')] + [
        _response(b'') for _ in range(5)]
    generator = request.stream('http://x/?a=b', max_retries=1)
    assert next(generator) == b'abc'
    with pytest.raises(MaxRetriesExceeded):
        next(generator)
    assert _ranges(mock_urlopen) == ['0-9437183', '3-5', '3-5', '3-5']


def _unprobed(*reads):
    """Answers to ranges, each followed by a size probe that says nothing."""
    answers = []
    for read in reads:
        answers += [_response(*read), _response(b'', length='?')]
    return answers


@mock.patch('pytube.request.urlopen')
def test_stream_of_unknown_size_errors_when_nothing_more_comes(mock_urlopen):
    mock_urlopen.side_effect = _unprobed(
        (b'abcd', b''), (b'ef', b''), (b'',), (b'',), (b'',))
    generator = request.stream('http://x/?a=b', range_size=4)
    assert [next(generator), next(generator)] == [b'abcd', b'ef']
    with pytest.raises(UnconfirmedDownload, match='size is unknown'):
        next(generator)


@mock.patch('pytube.request.urlopen')
def test_stream_partial_bytes_restart_the_empty_count(mock_urlopen):
    mock_urlopen.side_effect = [
        _response(b''), _response(b'', length='4'), _response(b''),
        _response(IncompleteRead(b'ab', 2)), _response(b''),
        _response(b'cd', b''),
    ]
    chunks = list(request.stream('http://x/?a=b', max_retries=1))
    assert chunks == [b'ab', b'cd']


@pytest.mark.parametrize('failure', [
    HTTPError('http://x', 416, 'Range Not Satisfiable', None, None),
    HTTPError('http://x', 403, 'Forbidden', None, None),
    URLError('reset'),
    ConnectionResetError(),
])
@pytest.mark.parametrize('url', ['http://x/?a=b', 'http://x/?clen=6'])
@mock.patch('pytube.request.urlopen')
def test_stream_of_unknown_size_that_fails_is_unconfirmed(
    mock_urlopen, url, failure
):
    mock_urlopen.side_effect = _unprobed((b'ab', b'')) + [failure]
    generator = request.stream(url, range_size=4)
    assert next(generator) == b'ab'
    with pytest.raises(UnconfirmedDownload):
        next(generator)


@mock.patch('pytube.request.urlopen')
def test_stream_ends_at_the_clen_of_the_url_when_no_probe_says(mock_urlopen):
    mock_urlopen.side_effect = _unprobed((b'abcd', b''), (b'ef', b''))
    chunks = list(request.stream('http://x/?clen=6', range_size=4))
    assert chunks == [b'abcd', b'ef']
    assert _ranges(mock_urlopen) == ['0-3', '4-7']


@mock.patch('pytube.request.urlopen')
def test_stream_of_unknown_size_keeps_a_404_for_the_segment_fallback(mock_urlopen):
    mock_urlopen.side_effect = _unprobed((b'ab', b'')) + [
        HTTPError('http://x', 404, 'Not Found', None, None)]
    generator = request.stream('http://x/?a=b', range_size=4)
    assert next(generator) == b'ab'
    with pytest.raises(HTTPError):
        next(generator)


@mock.patch('pytube.request.urlopen')
def test_stream_reads_on_when_the_probe_has_no_length(mock_urlopen):
    no_length = _response(b'')
    no_length.info.return_value = {'Content-Length': None}
    mock_urlopen.side_effect = [_response(b'ab', b''), no_length,
                                _response(b'cd', b''), _response(b'', length='4')]
    assert list(request.stream('http://x/?a=b', range_size=4)) == [b'ab', b'cd']


@mock.patch('pytube.request.urlopen')
def test_a_refused_size_probe_is_not_the_end(mock_urlopen):
    mock_urlopen.side_effect = [
        _response(b'ab', b''), _response(b'', length='?'),
        _response(b'cd', b''),
        HTTPError('http://x', 416, 'Range Not Satisfiable', None, None),
    ]
    with pytest.raises(UnconfirmedDownload):
        list(request.stream('http://x/?a=b', range_size=4))


# A stream of unknown size is finished only on the server's own say-so.


def _ranged(data, length=None):
    """An answer to a range request, stating its length as YouTube does."""
    return _response(data, b'', length=str(len(data) if length is None else length))


def _no_size():
    return _response(b'', length='?')


def _refusal(code):
    return HTTPError('http://x', code, 'No', None, None)


@pytest.mark.parametrize('nothing_more', [
    lambda: [_refusal(400)],  # what YouTube answers past the end
    lambda: [_refusal(416)],
    lambda: [_response(b''), _no_size()],
])
@mock.patch('pytube.request.urlopen')
def test_unsized_stream_finishes_after_a_short_answer_and_nothing_more(
    mock_urlopen, nothing_more
):
    mock_urlopen.side_effect = [
        _ranged(b'abcd'), _no_size(), _ranged(b'ef'), _no_size(),
        *nothing_more(),
    ]
    chunks = list(request.stream('http://x/?a=b', range_size=4))
    assert chunks == [b'abcd', b'ef']
    assert _ranges(mock_urlopen)[-1] == '6-9'


@pytest.mark.parametrize('answers', [
    # a full answer, then refused: there may or may not be more
    lambda: [_ranged(b'abcd'), _no_size(), _refusal(400)],
    # short, but not the length it stated
    lambda: [_ranged(b'ab', length=4), _no_size(), _refusal(400)],
    # short and whole, then turned away for another reason
    lambda: [_ranged(b'ab'), _no_size(), _refusal(403)],
    # cut off inside an answer
    lambda: [_response(IncompleteRead(b'ab', 2)), _no_size(), _refusal(400)],
])
@mock.patch('pytube.request.urlopen')
def test_unsized_stream_without_that_say_so_is_unconfirmed(mock_urlopen, answers):
    mock_urlopen.side_effect = answers() + [_refusal(400)]
    with pytest.raises(UnconfirmedDownload):
        list(request.stream('http://x/?a=b', range_size=4, max_retries=1))


@mock.patch('pytube.request.urlopen')
def test_a_short_answer_is_not_the_end_while_more_comes(mock_urlopen):
    mock_urlopen.side_effect = [
        _ranged(b'ab'), _no_size(), _ranged(b'cd'), _no_size(), _refusal(400)]
    assert list(request.stream('http://x/?a=b', range_size=4)) == [b'ab', b'cd']


@mock.patch('pytube.request.urlopen')
def test_a_size_learned_late_outranks_a_short_answer(mock_urlopen):
    mock_urlopen.side_effect = [
        _ranged(b'ab'), _no_size(),
        _ranged(b''), _response(b'', length='6'),  # now 6 bytes are owed
    ] + [_ranged(b'') for _ in range(3)]
    with pytest.raises(MaxRetriesExceeded):
        list(request.stream('http://x/?a=b', range_size=4))


@pytest.mark.parametrize('code', [400, 416])
@mock.patch('pytube.request.urlopen')
def test_a_refused_probe_after_a_short_answer_is_not_the_end(mock_urlopen, code):
    mock_urlopen.side_effect = [
        _ranged(b'ab'), _no_size(), _ranged(b'cd'), _refusal(code)]
    with pytest.raises(UnconfirmedDownload):
        list(request.stream('http://x/?a=b', range_size=4))


@pytest.mark.parametrize("nothing_more", [
    lambda: [_refusal(400)],
    lambda: [_refusal(416)],
    lambda: [answer for _ in range(3) for answer in (_response(b""), _no_size())],
])
@mock.patch("pytube.request.urlopen")
def test_a_stated_length_outranks_a_short_answer(mock_urlopen, nothing_more):
    """The url says 6 bytes, so 2 and then nothing more is not all of it."""
    mock_urlopen.side_effect = [_ranged(b"ab"), _no_size(), *nothing_more()]
    with pytest.raises((MaxRetriesExceeded, HTTPError)):
        list(request.stream("http://fakeassurl.gov/streaming?clen=6"))
