"""Implements a simple wrapper around urlopen."""
import http.client
import json
import logging
import socket
from functools import lru_cache
from urllib import parse
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from pytube.exceptions import MaxRetriesExceeded, RegexMatchError, UnconfirmedDownload
from pytube.helpers import regex_search

logger = logging.getLogger(__name__)
default_range_size = 9437184  # 9MB
# Ranges in a row that may come back empty, however few retries are allowed.
_EMPTY_ANSWERS_ALLOWED = 2


def _execute_request(
    url,
    method=None,
    headers=None,
    data=None,
    timeout=socket._GLOBAL_DEFAULT_TIMEOUT
):
    base_headers = {"User-Agent": "Mozilla/5.0", "accept-language": "en-US,en"}
    if headers:
        base_headers.update(headers)
    if data:
        # encode data for request
        if not isinstance(data, bytes):
            data = bytes(json.dumps(data), encoding="utf-8")
    if url.lower().startswith("http"):
        request = Request(url, headers=base_headers, method=method, data=data)
    else:
        raise ValueError("Invalid URL")
    return urlopen(request, timeout=timeout)  # nosec


def get(url, extra_headers=None, timeout=socket._GLOBAL_DEFAULT_TIMEOUT):
    """Send an http GET request.

    :param str url:
        The URL to perform the GET request for.
    :param dict extra_headers:
        Extra headers to add to the request
    :rtype: str
    :returns:
        UTF-8 encoded string of response
    """
    if extra_headers is None:
        extra_headers = {}
    response = _execute_request(url, headers=extra_headers, timeout=timeout)
    return response.read().decode("utf-8")


def post(url, extra_headers=None, data=None, timeout=socket._GLOBAL_DEFAULT_TIMEOUT):
    """Send an http POST request.

    :param str url:
        The URL to perform the POST request for.
    :param dict extra_headers:
        Extra headers to add to the request
    :param dict data:
        The data to send on the POST request
    :rtype: str
    :returns:
        UTF-8 encoded string of response
    """
    # could technically be implemented in get,
    # but to avoid confusion implemented like this
    if extra_headers is None:
        extra_headers = {}
    if data is None:
        data = {}
    # required because the youtube servers are strict on content type
    # raises HTTPError [400]: Bad Request otherwise
    extra_headers.update({"Content-Type": "application/json"})
    response = _execute_request(
        url,
        headers=extra_headers,
        data=data,
        timeout=timeout
    )
    return response.read().decode("utf-8")


def seq_stream(
    url,
    timeout=socket._GLOBAL_DEFAULT_TIMEOUT,
    max_retries=0,
    range_size=None
):
    """Read the response in sequence.
    :param str url: The URL to perform the GET request for.
    :param int range_size: Bytes to ask for at a time. Defaults to 9 MiB.
    :rtype: Iterable[bytes]
    """
    # YouTube expects a request sequence number as part of the parameters.
    split_url = parse.urlsplit(url)
    base_url = f'{split_url.scheme}://{split_url.netloc}/{split_url.path}?'

    querys = dict(parse.parse_qsl(split_url.query))

    # The 0th sequential request provides the file headers, which tell us
    #  information about how the file is segmented.
    querys['sq'] = 0
    url = base_url + parse.urlencode(querys)

    # The header tells how many segments follow, so it is read whole first:
    #  nothing is yielded of a stream that can't be followed.
    segment_data = b''.join(stream(
        url, timeout=timeout, max_retries=max_retries, range_size=range_size
    ))
    segment_count = int(regex_search(b'Segment-Count: (\\d+)', segment_data, 1))
    size = range_size or default_range_size
    for start in range(0, len(segment_data), size):  # no chunk over range_size
        yield segment_data[start:start + size]

    # We request these segments sequentially to build the file.
    seq_num = 1
    while seq_num <= segment_count:
        # Create sequential request URL
        querys['sq'] = seq_num
        url = base_url + parse.urlencode(querys)

        yield from stream(
            url, timeout=timeout, max_retries=max_retries, range_size=range_size
        )
        seq_num += 1
    return  # pylint: disable=R1711


def stream(
    url,
    timeout=socket._GLOBAL_DEFAULT_TIMEOUT,
    max_retries=0,
    range_size=None
):
    """Read the response in chunks.

    A range that fails is asked for again, up to ``max_retries`` times, if
    the request timed out, if the connection closed early (the bytes that
    arrived are kept, and only the rest is asked for again), or if the server
    answered with a 5xx error. Other errors, like a 404, are raised at once.

    The stream ends at the size the server gives when asked, or else at the
    ``clen`` of the url. With neither, it ends once an answer holds less than
    was asked for, arrives in full, and the server then has nothing more.
    A stream that stops any other way raises.

    :raises UnconfirmedDownload:
        If it stops part way and its size is unknown.
    :param str url: The URL to perform the GET request for.
    :param int timeout: Seconds before a request times out.
    :param int max_retries: Times to try each range again. Defaults to 0.
    :param int range_size: Bytes to ask for at a time, so the most a chunk
        holds. Defaults to ``default_range_size``, 9 MiB.
    :rtype: Iterable[bytes]
    """
    range_size = range_size or default_range_size
    max_retries = max_retries or 0
    file_size = 0  # until a probe says
    size_known = False
    downloaded = 0
    tries = 0
    empty = 0  # answers in a row with no bytes
    # The url's clen also says where the stream ends, if no probe does. With
    #  neither, nothing can show that the end was reached.
    declared = _declared_length(url)
    # The last answer was whole and held less than was asked for, so the
    # server had nothing more to give. That only counts if it then says so.
    ran_out = False
    try:
        while True:
            end = file_size if size_known else declared
            if (size_known or declared) and downloaded >= end:
                break
            stop_pos = downloaded + range_size - 1
            if size_known:
                stop_pos = min(stop_pos, file_size - 1)
            failure = None
            start = downloaded
            response = None

            try:
                response = _execute_request(
                    url + f"&range={downloaded}-{stop_pos}",
                    method="GET",
                    timeout=timeout
                )
                if not size_known:
                    try:
                        resp = _execute_request(
                            url + f"&range={0}-{99999999999}",
                            method="GET",
                            timeout=timeout
                        )
                        content_range = resp.info()["Content-Length"]
                        file_size = int(content_range)
                        # Only now: a probe that failed must be asked again, or
                        # the first range would pass for the whole file.
                        size_known = True
                    # TypeError: the answer had no Content-Length at all.
                    except (KeyError, IndexError, TypeError, ValueError) as e:
                        logger.error(e)
                while True:
                    try:
                        chunk = response.read()
                    except http.client.IncompleteRead as e:
                        # Keep what arrived, and ask for the rest again.
                        chunk, failure = e.partial, e
                    if chunk:
                        downloaded += len(chunk)
                        yield chunk
                    if failure or not chunk:
                        break
            except HTTPError as e:
                # YouTube answers 400 to a range that starts past the end.
                if (
                    e.code in (400, 416) and response is None
                    and ran_out and not size_known
                ):
                    break
                # A server error may pass. Any other (a 404) won't.
                if e.code < 500 or not max_retries:
                    raise
                failure = e
            except URLError as e:
                # We only want to skip over timeout errors, and
                # raise any other URLError exceptions
                if not isinstance(e.reason, socket.timeout):
                    raise
                failure = e
            except TimeoutError as e:
                failure = e
            except http.client.IncompleteRead as e:
                # Raised while the request was opening (a truncated redirect
                # body), so none of these bytes belong to the stream.
                failure = e

            if downloaded > start:
                empty = 0
            if failure is None:
                tries = 0
                if downloaded > start:
                    ran_out = not (size_known or declared) and _ended_short(
                        response, downloaded - start, stop_pos - start + 1
                    )
                    continue
                if ran_out and not size_known:
                    break  # asked again, and nothing more came
                # Nothing came, though bytes are owed: don't ask forever.
                empty += 1
                if empty > max(max_retries, _EMPTY_ANSWERS_ALLOWED):
                    raise MaxRetriesExceeded()
                continue
            ran_out = False
            tries += 1
            # If the max retries is exceeded, raise an exception
            if tries > max_retries:
                raise MaxRetriesExceeded() from failure
    except (OSError, http.client.HTTPException, MaxRetriesExceeded) as e:
        # A 404 stays as it is: Stream.download reads such a stream in segments.
        if size_known or not downloaded or getattr(e, "code", None) == 404:
            raise
        raise UnconfirmedDownload(
            "the stream stopped and its size is unknown, so it can't be told "
            "whether all of it arrived"
        ) from e
    return  # pylint: disable=R1711


def _ended_short(response, received: int, asked: int) -> bool:
    """Whether an answer stated how long it was, arrived in full, and held
    less than was asked for.

    A connection closed early can't pass: http.client raises IncompleteRead
    for an answer shorter than its Content-Length or cut inside a chunk.
    """
    if received >= asked:
        return False
    headers = response.info()
    if headers.get("Transfer-Encoding") == "chunked":
        return True
    return str(headers.get("Content-Length")) == str(received)


def _declared_length(url: str) -> int:
    """The length a media url states in ``clen``, or 0."""
    values = parse.parse_qs(parse.urlsplit(url).query).get("clen")
    return int(values[0]) if values and values[0].isdigit() else 0


@lru_cache
def filesize(url):
    """Fetch size in bytes of file at given URL

    :param str url: The URL to get the size of
    :returns: int: size in bytes of remote file
    """
    return int(head(url)["content-length"])


@lru_cache
def seq_filesize(url):
    """Fetch size in bytes of file at given URL from sequential requests

    :param str url: The URL to get the size of
    :returns: int: size in bytes of remote file
    """
    total_filesize = 0
    # YouTube expects a request sequence number as part of the parameters.
    split_url = parse.urlsplit(url)
    base_url = f'{split_url.scheme}://{split_url.netloc}/{split_url.path}?'
    querys = dict(parse.parse_qsl(split_url.query))

    # The 0th sequential request provides the file headers, which tell us
    #  information about how the file is segmented.
    querys['sq'] = 0
    url = base_url + parse.urlencode(querys)
    response = _execute_request(
        url, method="GET"
    )

    response_value = response.read()
    # The file header must be added to the total filesize
    total_filesize += len(response_value)

    # We can then parse the header to find the number of segments
    segment_count = 0
    stream_info = response_value.split(b'\r\n')
    segment_regex = b'Segment-Count: (\\d+)'
    for line in stream_info:
        # One of the lines should contain the segment count, but we don't know
        #  which, so we need to iterate through the lines to find it
        try:
            segment_count = int(regex_search(segment_regex, line, 1))
        except RegexMatchError:
            pass

    if segment_count == 0:
        raise RegexMatchError('seq_filesize', segment_regex)

    # We make HEAD requests to the segments sequentially to find the total filesize.
    seq_num = 1
    while seq_num <= segment_count:
        # Create sequential request URL
        querys['sq'] = seq_num
        url = base_url + parse.urlencode(querys)

        total_filesize += int(head(url)['content-length'])
        seq_num += 1
    return total_filesize


def head(url):
    """Fetch headers returned http GET request.

    :param str url:
        The URL to perform the GET request for.
    :rtype: dict
    :returns:
        dictionary of lowercase headers
    """
    response_headers = _execute_request(url, method="HEAD").info()
    return {k.lower(): v for k, v in response_headers.items()}
