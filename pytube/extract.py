"""This module contains all non-cipher related data extraction logic."""
import logging
import re
import urllib.parse
from collections import OrderedDict
from datetime import datetime
from typing import Any
from urllib.parse import parse_qs, quote, urlencode, urlparse

from pytube import js as player_js
from pytube.chapters import (
    Chapter,
    ChapterThumbnail,
    HeatmapMarker,
    KeyMoment,
    StoryboardLevel,
)
from pytube.cipher import Cipher
from pytube.exceptions import (
    ExtractError,
    HTMLParseError,
    JSSolverUnavailable,
    LiveStreamError,
    RegexMatchError,
)
from pytube.helpers import regex_search
from pytube.metadata import YouTubeMetadata
from pytube.parser import parse_for_all_objects, parse_for_object

logger = logging.getLogger(__name__)


def publish_date(watch_html: str):
    """Extract publish date
    :param str watch_html:
        The html contents of the watch page.
    :rtype: str
    :returns:
        Publish date of the video.
    """
    try:
        result = regex_search(
            r"(?<=itemprop=\"datePublished\" content=\")\d{4}-\d{2}-\d{2}",
            watch_html, group=0
        )
    except RegexMatchError:
        return None
    return datetime.strptime(result, '%Y-%m-%d')


def recording_available(watch_html):
    """Check if live stream recording is available.

    :param str watch_html:
        The html contents of the watch page.
    :rtype: bool
    :returns:
        Whether or not the content is private.
    """
    unavailable_strings = [
        'This live stream recording is not available.'
    ]
    for string in unavailable_strings:
        if string in watch_html:
            return False
    return True


def is_private(watch_html):
    """Check if content is private.

    :param str watch_html:
        The html contents of the watch page.
    :rtype: bool
    :returns:
        Whether or not the content is private.
    """
    private_strings = [
        "This is a private video. Please sign in to verify that you may see it.",
        "\"simpleText\":\"Private video\"",
        "This video is private."
    ]
    for string in private_strings:
        if string in watch_html:
            return True
    return False


def is_age_restricted(watch_html: str) -> bool:
    """Check if content is age restricted.

    :param str watch_html:
        The html contents of the watch page.
    :rtype: bool
    :returns:
        Whether or not the content is age restricted.
    """
    try:
        regex_search(r"og:restrictions:age", watch_html, group=0)
    except RegexMatchError:
        return False
    return True


def playability_status(watch_html) -> (str, str):
    """Return the playability status and status explanation of a video.

    For example, a video may have a status of LOGIN_REQUIRED, and an explanation
    of "This is a private video. Please sign in to verify that you may see it."

    This explanation is what gets incorporated into the media player overlay.

    :param watch_html:
        The html contents of the watch page, or an innertube player response.
    :rtype: bool
    :returns:
        Playability status and reason of the video.
    """
    if isinstance(watch_html, dict):
        player_response = watch_html
        # Some clients send liveStreamability for videos that aren't live,
        # so a player response is checked with videoDetails.isLive.
        if player_response.get('videoDetails', {}).get('isLive'):
            return 'LIVE_STREAM', ['Video is a live stream.']
    else:
        player_response = initial_player_response(watch_html)
    status_dict = player_response.get('playabilityStatus', {})
    if 'liveStreamability' in status_dict and not isinstance(watch_html, dict):
        return 'LIVE_STREAM', 'Video is a live stream.'
    if 'status' in status_dict:
        if 'reason' in status_dict:
            return status_dict['status'], [status_dict['reason']]
        if 'messages' in status_dict:
            return status_dict['status'], status_dict['messages']
    return None, [None]


def video_id(url: str) -> str:
    """Extract the ``video_id`` from a YouTube url.

    This function supports the following patterns:

    - :samp:`https://youtube.com/watch?v={video_id}`
    - :samp:`https://youtube.com/embed/{video_id}`
    - :samp:`https://youtu.be/{video_id}`

    :param str url:
        A YouTube url containing a video id.
    :rtype: str
    :returns:
        YouTube video id.
    """
    parsed = urlparse(url)
    host = (parsed.hostname or "").lower()
    if host and not re.search(
        r"(?:^|\.)(?:youtube\.com|youtu\.be|youtube-nocookie\.com)$", host
    ):
        raise RegexMatchError(
            caller="video_id",
            pattern=r"(?:^|\.)(?:youtube\.com|youtu\.be|youtube-nocookie\.com)$",
        )
    return regex_search(r"(?:v=|\/)([0-9A-Za-z_-]{11}).*", url, group=1)


def visitor_data(response_context: dict) -> str:
    """Extract the ``visitorData`` value from an innertube ``responseContext``.

    It is either a top level ``visitorData`` key or a ``visitor_data`` entry
    in ``serviceTrackingParams``.

    :param dict response_context:
        The ``responseContext`` of a player response or of ytInitialData.
    :rtype: str
    :returns:
        The visitorData value.
    """
    if isinstance(response_context, dict) and response_context.get('visitorData'):
        return response_context['visitorData']
    return regex_search(
        r"visitor_data[',\"\s]+value['\"]:\s?['\"]([a-zA-Z0-9_%-]+)['\"]",
        str(response_context),
        group=1,
    )


def playlist_id(url: str) -> str:
    """Extract the ``playlist_id`` from a YouTube url.

    This function supports the following patterns:

    - :samp:`https://youtube.com/playlist?list={playlist_id}`
    - :samp:`https://youtube.com/watch?v={video_id}&list={playlist_id}`

    :param str url:
        A YouTube url containing a playlist id.
    :rtype: str
    :returns:
        YouTube playlist id.
    """
    parsed = urllib.parse.urlparse(url)
    return parse_qs(parsed.query)['list'][0]


def channel_name(url: str) -> str:
    """Extract the ``channel_name`` or ``channel_id`` from a YouTube url.

    This function supports the following patterns:

    - :samp:`https://youtube.com/c/{channel_name}/*`
    - :samp:`https://youtube.com/channel/{channel_id}/*
    - :samp:`https://youtube.com/u/{channel_name}/*`
    - :samp:`https://youtube.com/user/{channel_id}/*
    - :samp:`https://youtube.com/@{handle}/*`

    :param str url:
        A YouTube url containing a channel name.
    :rtype: str
    :returns:
        YouTube channel name.
    """
    patterns = [
        r"(?:\/(c)\/([%\d\w_\-]+)(\/.*)?)",
        r"(?:\/(channel)\/([%\w\d_\-]+)(\/.*)?)",
        r"(?:\/(u)\/([%\d\w_\-]+)(\/.*)?)",
        r"(?:\/(user)\/([%\w\d_\-]+)(\/.*)?)",
        r"(?:\/(@)([%\w\d_\-\.]+)(\/.*)?)",
    ]
    for pattern in patterns:
        regex = re.compile(pattern)
        function_match = regex.search(url)
        if function_match:
            logger.debug("finished regex search, matched: %s", pattern)
            uri_style = function_match.group(1)
            uri_identifier = function_match.group(2)
            if uri_style == '@':
                return f'/@{uri_identifier}'
            return f'/{uri_style}/{uri_identifier}'

    raise RegexMatchError(
        caller="channel_name", pattern="patterns"
    )


def video_info_url(video_id: str, watch_url: str) -> str:
    """Construct the video_info url.

    :param str video_id:
        A YouTube video identifier.
    :param str watch_url:
        A YouTube watch url.
    :rtype: str
    :returns:
        :samp:`https://youtube.com/get_video_info` with necessary GET
        parameters.
    """
    params = OrderedDict(
        [
            ("video_id", video_id),
            ("ps", "default"),
            ("eurl", quote(watch_url)),
            ("hl", "en_US"),
            ("html5", "1"),
            ("c", "TVHTML5"),
            ("cver", "7.20201028"),
        ]
    )
    return _video_info_url(params)


def video_info_url_age_restricted(video_id: str, embed_html: str) -> str:
    """Construct the video_info url.

    :param str video_id:
        A YouTube video identifier.
    :param str embed_html:
        The html contents of the embed page (for age restricted videos).
    :rtype: str
    :returns:
        :samp:`https://youtube.com/get_video_info` with necessary GET
        parameters.
    """
    try:
        sts = regex_search(r'"sts"\s*:\s*(\d+)', embed_html, group=1)
    except RegexMatchError:
        sts = ""
    # Here we use ``OrderedDict`` so that the output is consistent between
    # Python 2.7+.
    eurl = f"https://youtube.googleapis.com/v/{video_id}"
    params = OrderedDict(
        [
            ("video_id", video_id),
            ("eurl", eurl),
            ("sts", sts),
            ("html5", "1"),
            ("c", "TVHTML5"),
            ("cver", "7.20201028"),
        ]
    )
    return _video_info_url(params)


def _video_info_url(params: OrderedDict) -> str:
    return "https://www.youtube.com/get_video_info?" + urlencode(params)


def js_url(html: str) -> str:
    """Get the base JavaScript url.

    Construct the base JavaScript url, which contains the decipher
    "transforms".

    :param str html:
        The html contents of the watch page.
    """
    try:
        base_js = get_ytplayer_config(html)['assets']['js']
    except (KeyError, RegexMatchError):
        base_js = get_ytplayer_js(html)
    return "https://youtube.com" + base_js


def mime_type_codec(mime_type_codec: str) -> tuple[str, list[str]]:
    """Parse the type data.

    Breaks up the data in the ``type`` key of the manifest, which contains the
    mime type and codecs serialized together, and splits them into separate
    elements.

    **Example**:

    mime_type_codec('audio/webm; codecs="opus"') -> ('audio/webm', ['opus'])

    :param str mime_type_codec:
        String containing mime type and codecs.
    :rtype: tuple
    :returns:
        The mime type and a list of codecs.

    """
    pattern = r"(\w+\/\w+)\;\scodecs=\"([a-zA-Z-0-9.,\s]*)\""
    regex = re.compile(pattern)
    results = regex.search(mime_type_codec)
    if not results:
        raise RegexMatchError(caller="mime_type_codec", pattern=pattern)
    mime_type, codecs = results.groups()
    return mime_type, [c.strip() for c in codecs.split(",")]


def get_ytplayer_js(html: str) -> Any:
    """Get the YouTube player base JavaScript path.

    :param str html
        The html contents of the watch page.
    :rtype: str
    :returns:
        Path to YouTube's base.js file.
    """
    js_url_patterns = [
        r"(/s/player/[\w\d]+/[\w\d_/.]+/base\.js)"
    ]
    for pattern in js_url_patterns:
        regex = re.compile(pattern)
        function_match = regex.search(html)
        if function_match:
            logger.debug("finished regex search, matched: %s", pattern)
            yt_player_js = function_match.group(1)
            return yt_player_js

    raise RegexMatchError(
        caller="get_ytplayer_js", pattern="js_url_patterns"
    )


def get_ytplayer_config(html: str) -> Any:
    """Get the YouTube player configuration data from the watch html.

    Extract the ``ytplayer_config``, which is json data embedded within the
    watch html and serves as the primary source of obtaining the stream
    manifest data.

    :param str html:
        The html contents of the watch page.
    :rtype: str
    :returns:
        Substring of the html containing the encoded manifest data.
    """
    logger.debug("finding initial function name")
    config_patterns = [
        r"ytplayer\.config\s*=\s*",
        r"ytInitialPlayerResponse\s*=\s*"
    ]
    for pattern in config_patterns:
        # Try each pattern consecutively if they don't find a match
        try:
            return parse_for_object(html, pattern)
        except HTMLParseError as e:
            logger.debug(f'Pattern failed: {pattern}')
            logger.debug(e)
            continue

    # setConfig() needs to be handled a little differently.
    # We want to parse the entire argument to setConfig()
    #  and use then load that as json to find PLAYER_CONFIG
    #  inside of it.
    setconfig_patterns = [
        r"yt\.setConfig\(.*['\"]PLAYER_CONFIG['\"]:\s*"
    ]
    for pattern in setconfig_patterns:
        # Try each pattern consecutively if they don't find a match
        try:
            return parse_for_object(html, pattern)
        except HTMLParseError:
            continue

    raise RegexMatchError(
        caller="get_ytplayer_config", pattern="config_patterns, setconfig_patterns"
    )


def get_ytcfg(html: str) -> str:
    """Get the entirety of the ytcfg object.

    This is built over multiple pieces, so we have to find all matches and
    combine the dicts together.

    :param str html:
        The html contents of the watch page.
    :rtype: str
    :returns:
        Substring of the html containing the encoded manifest data.
    """
    ytcfg = {}
    ytcfg_patterns = [
        r"ytcfg\s=\s",
        r"ytcfg\.set\("
    ]
    for pattern in ytcfg_patterns:
        # Try each pattern consecutively and try to build a cohesive object
        try:
            found_objects = parse_for_all_objects(html, pattern)
            for obj in found_objects:
                ytcfg.update(obj)
        except HTMLParseError:
            continue

    if len(ytcfg) > 0:
        return ytcfg

    raise RegexMatchError(
        caller="get_ytcfg", pattern="ytcfg_pattenrs"
    )


def signature_timestamp(js: str) -> int | None:
    """The ``signatureTimestamp`` (``sts``) of the player's base.js, if any."""
    found = re.search(r'(?:signatureTimestamp|sts)\s*[:=]\s*(\d{5})', js)
    return int(found.group(1)) if found else None


def apply_signature(
    stream_manifest: dict, vid_info: dict, js: str, js_url: str | None = None
) -> None:
    """Apply the decrypted signature and ``n`` value to the stream manifest.

    Uses the JavaScript solver of the ``pytube[js]`` extra when it is
    installed, with a runtime on the PATH; otherwise pytube's own cipher.

    :param dict stream_manifest:
        Details of the media streams available.
    :param str js:
        The contents of the base.js asset file.
    :param str js_url:
        (Optional) Url of base.js, named in errors.
    :raises JSSolverUnavailable:
        If pytube's own cipher can't read the player and the extra is
        missing; the message says how to install it.
    """
    if player_js.available():
        _apply_solved_signature(stream_manifest, vid_info, js, js_url)
        return
    try:
        _apply_legacy_signature(stream_manifest, vid_info, js)
    except (RegexMatchError, ExtractError, KeyError, IndexError) as e:
        raise JSSolverUnavailable(
            f'pytube\'s own cipher cannot read this player ({e})'
        ) from e


def _apply_solved_signature(
    stream_manifest: dict, vid_info: dict, js: str, js_url: str | None
) -> None:
    streams = []
    for stream in stream_manifest:
        if 'url' not in stream:
            if vid_info.get("playabilityStatus", {}).get("liveStreamability"):
                raise LiveStreamError("UNKNOWN")
            continue  # served through SABR
        streams.append(stream)
    n_values = [
        query['n'][0] for query in (
            parse_qs(urlparse(s['url']).query) for s in streams
        ) if 'n' in query and 'ratebypass' not in query
    ]
    sigs = [s['s'] for s in streams if 's' in s]
    n_answers, sig_answers = player_js.solve(
        js, n=n_values, sig=sigs, js_url=js_url or 'the player'
    )
    for stream in streams:
        url = stream['url']
        if 's' in stream:
            url = _set_query(url, stream.get('sp', 'sig'), sig_answers[stream['s']])
        if 'ratebypass' not in parse_qs(urlparse(url).query):  # else unthrottled
            url = _decipher_n(url, n_answers)
        stream['url'] = url


def _set_query(url: str, key: str, value: str) -> str:
    parsed = urlparse(url)
    query = parse_qs(parsed.query)
    query[key] = [value]
    return parsed._replace(query=urlencode(query, doseq=True)).geturl()


def _decipher_n(url: str, answers: dict[str, str]) -> str:
    n = parse_qs(urlparse(url).query).get('n')
    return _set_query(url, 'n', answers[n[0]]) if n and n[0] in answers else url


def apply_n_to_url(url: str, js: str, js_url: str | None = None) -> str:
    """Decipher the ``n`` value of one url, e.g. the SABR server's.

    Returns the url as it is if it has no ``n``, and also if the solver
    isn't available (a ``pytube[js]`` extra that is not installed).
    """
    n = parse_qs(urlparse(url).query).get('n')
    if not n or not player_js.available():
        return url
    answers, _ = player_js.solve(js, n=n, js_url=js_url or 'the player')
    return _decipher_n(url, answers)


def _apply_legacy_signature(
    stream_manifest: dict, vid_info: dict, js: str
) -> None:
    """Decipher with pytube's own cipher, which older players work with."""
    cipher = Cipher(js=js)

    for i, stream in enumerate(stream_manifest):
        try:
            url: str = stream["url"]
        except KeyError:
            live_stream = (
                vid_info.get("playabilityStatus", {},)
                .get("liveStreamability")
            )
            if live_stream:
                raise LiveStreamError("UNKNOWN") from None
        # 403 Forbidden fix.
        if "signature" in url or (
            "s" not in stream and ("&sig=" in url or "&lsig=" in url)
        ):
            # For certain videos, YouTube will just provide them pre-signed, in
            # which case there's no real magic to download them and we can skip
            # the whole signature descrambling entirely.
            logger.debug("signature found, skip decipher")
            continue

        signature = cipher.get_signature(ciphered_signature=stream["s"])

        logger.debug(
            "finished descrambling signature for itag=%s", stream["itag"]
        )
        parsed_url = urlparse(url)

        # Convert query params off url to dict
        query_params = parse_qs(urlparse(url).query)
        query_params = {
            k: v[0] for k,v in query_params.items()
        }
        query_params['sig'] = signature
        if 'ratebypass' not in query_params.keys():
            # Cipher n to get the updated value

            initial_n = list(query_params['n'])
            new_n = cipher.calculate_n(initial_n)
            query_params['n'] = new_n

        url = f'{parsed_url.scheme}://{parsed_url.netloc}{parsed_url.path}?{urlencode(query_params)}'  # noqa:E501

        # 403 forbidden fix
        stream_manifest[i]["url"] = url


def apply_po_token(stream_manifest: list, vid_info: dict, po_token: str) -> None:
    """Add the PO token to the stream urls as the ``pot`` parameter.

    googlevideo.com refuses the streams of the clients that need a PO token
    without it. A ``pot`` the url already has is replaced; the rest of the
    url is left as it is.

    :param list stream_manifest:
        Details of the media streams available.
    :param dict vid_info:
        The player response the streams came from.
    :param str po_token:
        The PO token, as given by the PO token verifier.

    """
    pot = urlencode({'pot': po_token})
    for stream in stream_manifest:
        url = stream.get('url')
        if not url:
            # Formats served only through server ABR have no url.
            continue
        path, _, query = url.partition('?')
        params = [p for p in query.split('&') if p and not p.startswith('pot=')]
        stream['url'] = f'{path}?{"&".join([*params, pot])}'


def apply_descrambler(stream_data: dict) -> None:
    """Apply various in-place transforms to YouTube's media stream data.

    Creates a ``list`` of dictionaries by string splitting on commas, then
    taking each list item, parsing it as a query string, converting it to a
    ``dict`` and unquoting the value.

    :param dict stream_data:
        Dictionary containing query string encoded values.

    **Example**:

    >>> d = {'foo': 'bar=1&var=test,em=5&t=url%20encoded'}
    >>> apply_descrambler(d, 'foo')
    >>> print(d)
    {'foo': [{'bar': '1', 'var': 'test'}, {'em': '5', 't': 'url encoded'}]}

    """
    if 'url' in stream_data:
        return None

    # Merge formats and adaptiveFormats into a single list
    formats = []
    if 'formats' in stream_data.keys():
        formats.extend(stream_data['formats'])
    if 'adaptiveFormats' in stream_data.keys():
        formats.extend(stream_data['adaptiveFormats'])

    # Extract url and s from signatureCiphers as necessary
    for data in formats:
        if 'url' not in data:
            if 'signatureCipher' in data:
                cipher_url = parse_qs(data['signatureCipher'])
                data['url'] = cipher_url['url'][0]
                data['s'] = cipher_url['s'][0]
                data['sp'] = cipher_url.get('sp', ['sig'])[0]
        data['is_otf'] = data.get('type') == 'FORMAT_STREAM_TYPE_OTF'

    logger.debug("applying descrambler")
    return formats


def initial_data(watch_html: str) -> str:
    """Extract the ytInitialData json from the watch_html page.

    This mostly contains metadata necessary for rendering the page on-load,
    such as video information, copyright notices, etc.

    @param watch_html: Html of the watch page
    @return:
    """
    patterns = [
        r"window\[['\"]ytInitialData['\"]]\s*=\s*",
        r"ytInitialData\s*=\s*",
        # Some pages only carry it as JSON in an element, which a script
        # copies into window.ytInitialData in the browser.
        r"<script[^>]*\bid=\"yt-initial-data\"[^>]*>\s*",
    ]
    for pattern in patterns:
        try:
            return parse_for_object(watch_html, pattern)
        except HTMLParseError:
            pass

    raise RegexMatchError(caller='initial_data', pattern='initial_data_pattern')


def initial_player_response(watch_html: str) -> str:
    """Extract the ytInitialPlayerResponse json from the watch_html page.

    This mostly contains metadata necessary for rendering the page on-load,
    such as video information, copyright notices, etc.

    @param watch_html: Html of the watch page
    @return:
    """
    patterns = [
        r"window\[['\"]ytInitialPlayerResponse['\"]]\s*=\s*",
        r"ytInitialPlayerResponse\s*=\s*"
    ]
    for pattern in patterns:
        try:
            return parse_for_object(watch_html, pattern)
        except HTMLParseError:
            pass

    raise RegexMatchError(
        caller='initial_player_response',
        pattern='initial_player_response_pattern'
    )


def metadata(initial_data) -> YouTubeMetadata | None:
    """Get the informational metadata for the video.

    e.g.:
    [
        {
            'Song': '강남스타일(Gangnam Style)',
            'Artist': 'PSY',
            'Album': 'PSY SIX RULES Pt.1',
            'Licensed to YouTube by': 'YG Entertainment Inc. [...]'
        }
    ]

    :rtype: YouTubeMetadata
    """
    try:
        metadata_rows: list = initial_data["contents"]["twoColumnWatchNextResults"][
            "results"]["results"]["contents"][1]["videoSecondaryInfoRenderer"][
            "metadataRowContainer"]["metadataRowContainerRenderer"]["rows"]
    except (KeyError, IndexError):
        # If there's an exception accessing this data, it probably doesn't exist.
        return YouTubeMetadata([])

    # Rows appear to only have "metadataRowRenderer" or "metadataRowHeaderRenderer"
    #  and we only care about the former, so we filter the others
    metadata_rows = filter(
        lambda x: "metadataRowRenderer" in x.keys(),
        metadata_rows
    )

    # We then access the metadataRowRenderer key in each element
    #  and build a metadata object from this new list
    metadata_rows = [x["metadataRowRenderer"] for x in metadata_rows]

    return YouTubeMetadata(metadata_rows)


def _extract_simple_text(node: Any) -> str:
    """Extract text from a YouTube simpleText or runs object."""
    if not isinstance(node, dict):
        return ""
    if "simpleText" in node and isinstance(node["simpleText"], str):
        return node["simpleText"]
    runs = node.get("runs")
    if isinstance(runs, list):
        return "".join(
            r.get("text", "") for r in runs if isinstance(r, dict)
        )
    return ""


def _parse_thumbnails(node: Any) -> list[ChapterThumbnail]:
    """Parse a YouTube thumbnail object into ChapterThumbnail instances."""
    if not isinstance(node, dict):
        return []
    thumbs = node.get("thumbnails")
    if not isinstance(thumbs, list):
        return []
    result: list[ChapterThumbnail] = []
    for thumb in thumbs:
        if not isinstance(thumb, dict) or "url" not in thumb:
            continue
        result.append(
            ChapterThumbnail(
                width=int(thumb.get("width", 0)),
                height=int(thumb.get("height", 0)),
                url=thumb["url"],
            )
        )
    return result


def _markers_map(initial_data: dict) -> list[dict]:
    """Return multiMarkersPlayerBarRenderer.markersMap from initial_data."""
    try:
        markers = (
            initial_data["playerOverlays"]["playerOverlayRenderer"]
            ["decoratedPlayerBarRenderer"]["decoratedPlayerBarRenderer"]
            ["playerBar"]["multiMarkersPlayerBarRenderer"]["markersMap"]
        )
        return markers if isinstance(markers, list) else []
    except (KeyError, TypeError):
        return []


def _parse_timestamp_label(label: str) -> int:
    """Parse a clock timestamp like '1:07' or '1:02:03' into seconds."""
    parts = [p for p in label.strip().split(":") if p.isdigit()]
    if not parts:
        return 0
    total = 0
    for part in parts:
        total = total * 60 + int(part)
    return total


def _fill_durations(starts: list[int], length_seconds: int = 0) -> list[int]:
    """Compute chapter/key-moment durations from sorted start times."""
    durations: list[int] = []
    for i, start in enumerate(starts):
        if i + 1 < len(starts):
            durations.append(max(0, starts[i + 1] - start))
        elif length_seconds:
            durations.append(max(0, length_seconds - start))
        else:
            durations.append(0)
    return durations


def chapters(initial_data: dict, length_seconds: int = 0) -> list[Chapter]:
    """Extract video chapters from ``ytInitialData``.

    Reads ``multiMarkersPlayerBarRenderer.markersMap`` first (preferring
    ``DESCRIPTION_CHAPTERS`` then ``AUTO_CHAPTERS``), and falls back to
    ``engagementPanels`` ``macroMarkersListRenderer`` if needed.

    :param dict initial_data:
        The parsed ``ytInitialData`` from a watch page.
    :param int length_seconds:
        Optional total video length in seconds, used for the last chapter's
        duration.
    :rtype: List[Chapter]
    """
    if not isinstance(initial_data, dict):
        return []

    raw_chapters: list[dict] = []
    fallback_chapters: list[dict] = []
    for entry in _markers_map(initial_data):
        if not isinstance(entry, dict):
            continue
        value = entry.get("value")
        if not isinstance(value, dict):
            continue
        items = value.get("chapters")
        if not isinstance(items, list) or not items:
            continue
        if entry.get("key") == "DESCRIPTION_CHAPTERS":
            raw_chapters = items
            break
        if not fallback_chapters:
            fallback_chapters = items

    if not raw_chapters:
        raw_chapters = fallback_chapters

    parsed: list[tuple[str, int, list[ChapterThumbnail]]] = []
    for item in raw_chapters:
        renderer = item.get("chapterRenderer") if isinstance(item, dict) else None
        if not isinstance(renderer, dict):
            continue
        if "timeRangeStartMillis" not in renderer:
            continue
        title = _extract_simple_text(renderer.get("title"))
        start_seconds = int(renderer["timeRangeStartMillis"]) // 1000
        thumbnails = _parse_thumbnails(renderer.get("thumbnail"))
        parsed.append((title, start_seconds, thumbnails))

    if not parsed:
        panels = initial_data.get("engagementPanels")
        if isinstance(panels, list):
            for panel in panels:
                pr = (
                    panel.get("engagementPanelSectionListRenderer", {})
                    if isinstance(panel, dict)
                    else {}
                )
                pid = pr.get("panelIdentifier") or pr.get("targetId") or ""
                if "chapters" not in pid:
                    continue
                items = (
                    pr.get("content", {})
                    .get("macroMarkersListRenderer", {})
                    .get("contents", [])
                )
                if not isinstance(items, list):
                    continue
                for item in items:
                    renderer = (
                        item.get("macroMarkersListItemRenderer")
                        if isinstance(item, dict)
                        else None
                    )
                    if not isinstance(renderer, dict):
                        continue
                    title = _extract_simple_text(renderer.get("title"))
                    time_label = _extract_simple_text(
                        renderer.get("timeDescription")
                    )
                    start_seconds = _parse_timestamp_label(time_label)
                    thumbnails = _parse_thumbnails(renderer.get("thumbnail"))
                    parsed.append((title, start_seconds, thumbnails))
                if parsed:
                    break

    if not parsed:
        return []

    durations = _fill_durations([p[1] for p in parsed], length_seconds)
    return [
        Chapter(
            title=title,
            start_seconds=start,
            duration=duration,
            thumbnails=thumbnails,
        )
        for (title, start, thumbnails), duration in zip(parsed, durations, strict=False)
    ]


def _timestamp_markers(initial_data: dict) -> list[dict]:
    """Return the titled ``MARKER_TYPE_TIMESTAMPS`` markers of the page.

    They sit in ``frameworkUpdates`` entity mutations. Markers without a
    title are left out: YouTube also files quiz markers under this type, and a
    key moment needs a name.
    """
    mutations = (
        initial_data.get("frameworkUpdates", {})
        .get("entityBatchUpdate", {})
        .get("mutations", [])
    )
    if not isinstance(mutations, list):
        return []
    for mutation in mutations:
        if not isinstance(mutation, dict):
            continue
        markers_list = (
            mutation.get("payload", {})
            .get("macroMarkersListEntity", {})
            .get("markersList", {})
        )
        if (
            not isinstance(markers_list, dict)
            or markers_list.get("markerType") != "MARKER_TYPE_TIMESTAMPS"
        ):
            continue
        markers = [
            m for m in markers_list.get("markers") or []
            if isinstance(m, dict) and _extract_simple_text(m.get("title"))
        ]
        if markers:
            return markers
    return []


def key_moments(initial_data: dict, length_seconds: int = 0) -> list[KeyMoment]:
    """Extract video key moments from ``ytInitialData``.

    :param dict initial_data:
        The parsed ``ytInitialData`` from a watch page.
    :param int length_seconds:
        Optional total video length in seconds, used when a marker omits
        ``durationMillis``.
    :rtype: List[KeyMoment]
    """
    if not isinstance(initial_data, dict):
        return []

    raw_items: list[dict] = []
    for entry in _markers_map(initial_data):
        if not isinstance(entry, dict):
            continue
        key = entry.get("key")
        if key not in ("HEATSEEKER", "KEY_MOMENTS"):
            continue
        value = entry.get("value")
        if not isinstance(value, dict):
            continue
        markers = value.get("markers")
        if isinstance(markers, list) and markers:
            raw_items = markers
            break

    if not raw_items:
        panels = initial_data.get("engagementPanels")
        if isinstance(panels, list):
            for panel in panels:
                pr = (
                    panel.get("engagementPanelSectionListRenderer", {})
                    if isinstance(panel, dict)
                    else {}
                )
                pid = pr.get("panelIdentifier") or pr.get("targetId") or ""
                if "key-moments" not in pid and "key_moments" not in pid:
                    continue
                contents = (
                    pr.get("content", {})
                    .get("macroMarkersListRenderer", {})
                    .get("contents", [])
                )
                if isinstance(contents, list) and contents:
                    raw_items = contents
                    break

    if not raw_items:
        raw_items = _timestamp_markers(initial_data)

    parsed: list[tuple[str, int, int | None, list[ChapterThumbnail]]] = []
    for item in raw_items:
        if not isinstance(item, dict):
            continue
        renderer = item.get("macroMarkersListItemRenderer") or item
        if not isinstance(renderer, dict):
            continue
        title = _extract_simple_text(renderer.get("title"))
        if "startMillis" in renderer:
            start_seconds = int(renderer["startMillis"]) // 1000
        elif "timeRangeStartMillis" in renderer:
            start_seconds = int(renderer["timeRangeStartMillis"]) // 1000
        elif "timeDescription" in renderer:
            start_seconds = _parse_timestamp_label(
                _extract_simple_text(renderer.get("timeDescription"))
            )
        else:
            continue
        duration: int | None = None
        if "durationMillis" in renderer:
            duration = max(0, int(renderer["durationMillis"]) // 1000)
        thumbnails = _parse_thumbnails(
            renderer.get("thumbnailDetails") or renderer.get("thumbnail")
        )
        parsed.append((title, start_seconds, duration, thumbnails))

    if not parsed:
        return []

    fallback_durations = _fill_durations([p[1] for p in parsed], length_seconds)
    return [
        KeyMoment(
            title=title,
            start_seconds=start,
            duration=duration if duration is not None else fallback,
            thumbnails=thumbnails,
        )
        for (title, start, duration, thumbnails), fallback in zip(
            parsed, fallback_durations, strict=False
        )
    ]


def heatmap(initial_data: dict) -> list[HeatmapMarker]:
    """Extract YouTube 'Most Replayed' heatmap markers from ``ytInitialData``.

    :param dict initial_data:
        The parsed ``ytInitialData`` from a watch page or ``/next`` response.
    :rtype: List[HeatmapMarker]
    """
    if not isinstance(initial_data, dict):
        return []
    raw_markers: list[dict] = []
    for entry in _markers_map(initial_data):
        if not isinstance(entry, dict):
            continue
        value = entry.get("value")
        if not isinstance(value, dict):
            continue
        hm = value.get("heatmap", {})
        markers = (
            hm.get("heatmapRenderer", {}).get("heatMarkers")
            if isinstance(hm, dict)
            else None
        )
        if isinstance(markers, list) and markers:
            raw_markers = markers
            break
    result: list[HeatmapMarker] = []
    for item in raw_markers:
        renderer = item.get("heatMarkerRenderer") if isinstance(item, dict) else None
        if not isinstance(renderer, dict):
            continue
        if (
            "timeRangeStartMillis" not in renderer
            or "heatMarkerIntensityScoreNormalized" not in renderer
        ):
            continue
        result.append(
            HeatmapMarker(
                start_seconds=float(renderer["timeRangeStartMillis"]) / 1000.0,
                duration_seconds=float(renderer.get("markerDurationMillis", 0)) / 1000.0,
                value=float(renderer["heatMarkerIntensityScoreNormalized"]),
            )
        )
    if result:
        return result

    mutations = (
        initial_data.get("frameworkUpdates", {})
        .get("entityBatchUpdate", {})
        .get("mutations", [])
    )
    if not isinstance(mutations, list):
        return []
    for mutation in mutations:
        if not isinstance(mutation, dict):
            continue
        markers_list = (
            mutation.get("payload", {})
            .get("macroMarkersListEntity", {})
            .get("markersList", {})
        )
        if (
            not isinstance(markers_list, dict)
            or markers_list.get("markerType") != "MARKER_TYPE_HEATMAP"
        ):
            continue
        for marker in markers_list.get("markers") or []:
            if not isinstance(marker, dict):
                continue
            if (
                "startMillis" not in marker
                or "intensityScoreNormalized" not in marker
            ):
                continue
            try:
                entry = HeatmapMarker(
                    start_seconds=float(marker["startMillis"]) / 1000.0,
                    duration_seconds=float(marker.get("durationMillis", 0)) / 1000.0,
                    value=float(marker["intensityScoreNormalized"]),
                )
            except (TypeError, ValueError):
                continue
            result.append(entry)
        if result:
            break
    return result


def thumbnails(vid_info: dict) -> list[ChapterThumbnail]:
    """Extract all available video thumbnails from an InnerTube player response.

    :param dict vid_info:
        The InnerTube ``/player`` response dict.
    :rtype: List[ChapterThumbnail]
    """
    if not isinstance(vid_info, dict):
        return []
    node = vid_info.get("videoDetails", {}).get("thumbnail")
    return _parse_thumbnails(node)


def storyboards(vid_info: dict) -> list[StoryboardLevel]:
    """Extract scrubbing preview storyboard levels from an InnerTube player response.

    :param dict vid_info:
        The InnerTube ``/player`` response dict.
    :rtype: List[StoryboardLevel]
    """
    if not isinstance(vid_info, dict):
        return []
    spec = (
        vid_info.get("storyboards", {})
        .get("playerStoryboardSpecRenderer", {})
        .get("spec")
    )
    if not isinstance(spec, str) or "|" not in spec:
        return []
    parts = spec.split("|")
    base_url = parts[0]
    levels: list[StoryboardLevel] = []
    for level_idx, raw_level in enumerate(parts[1:]):
        fields = raw_level.split("#")
        if len(fields) < 8:
            continue
        try:
            width = int(fields[0])
            height = int(fields[1])
            count = int(fields[2])
            cols = int(fields[3])
            rows = int(fields[4])
            interval_ms = int(fields[5])
        except ValueError:
            continue
        name = fields[6]
        sigh = fields[7]
        per_sheet = max(1, cols * rows)
        num_sheets = (count + per_sheet - 1) // per_sheet
        sheet_urls: list[str] = []
        for sheet_idx in range(num_sheets):
            url = (
                base_url.replace("$L", str(level_idx))
                .replace("$N", name)
                .replace("$M", str(sheet_idx))
            )
            sep = "&" if "?" in url else "?"
            sheet_urls.append(f"{url}{sep}sigh={sigh}")
        levels.append(
            StoryboardLevel(
                level=level_idx,
                width=width,
                height=height,
                count=count,
                cols=cols,
                rows=rows,
                interval_ms=interval_ms,
                sheet_urls=sheet_urls,
            )
        )
    return levels
