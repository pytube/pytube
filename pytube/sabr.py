"""SABR (server ABR) downloads.

Some clients (IOS, for one) get no direct stream urls from YouTube. Their
player response has a ``serverAbrStreamingUrl`` instead, and the media is
fetched from it the way YouTube's own player does: the client POSTs a
protobuf request that says what it wants and what it has already buffered,
and the server answers with a UMP stream (a sequence of framed parts) that
carries a few seconds of media for each selected track, plus instructions
for the next request. Repeating that until every segment of a format has
arrived gives the same file a direct url would.

Everything here is stdlib only. The wire formats were worked out from the
player's own JavaScript (base.js), from captured player traffic and from
experiments against the live service; see the field notes next to each
message below. The framing helpers at the top predate the downloader and
stay importable.
"""
import http.client
import logging
import time
from base64 import urlsafe_b64decode
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field, replace
from urllib.error import HTTPError, URLError
from urllib.parse import parse_qs, urlsplit

from pytube import exceptions, request

logger = logging.getLogger(__name__)

# UMP part ids, from the player's part dispatcher.
PART_MEDIA_HEADER = 20
PART_MEDIA = 21
PART_MEDIA_END = 22
PART_NEXT_REQUEST_POLICY = 35
PART_FORMAT_INIT = 42
PART_SABR_REDIRECT = 43
PART_SABR_ERROR = 44
PART_SEEK = 45
PART_RELOAD = 46
PART_CONTEXT_UPDATE = 57
PART_PROTECTION_STATUS = 58
PART_CONTEXT_POLICY = 59


@dataclass(frozen=True)
class UmpPart:
    """Single framed part inside a YouTube UMP response body."""

    part_id: int
    data: bytes


def read_varint(buf: bytes, offset: int = 0) -> tuple[int, int]:
    """Read a YouTube UMP varint from ``buf`` starting at ``offset``.

    Returns ``(value, new_offset)``. Raises ``ValueError`` if ``buf`` is
    truncated before the varint completes.
    """
    if offset >= len(buf):
        raise ValueError("Truncated UMP varint")
    first = buf[offset]
    if first < 0x80:
        return first, offset + 1
    if first < 0xC0:
        extra = 1
        value = first & 0x3F
    elif first < 0xE0:
        extra = 2
        value = first & 0x1F
    elif first < 0xF0:
        extra = 3
        value = first & 0x0F
    else:
        extra = 4
        value = 0

    end = offset + 1 + extra
    if end > len(buf):
        raise ValueError("Truncated UMP varint")

    if extra == 4:
        return int.from_bytes(buf[offset + 1:end], "little"), end

    shift = 6 if extra == 1 else (5 if extra == 2 else 4)
    return value + (int.from_bytes(buf[offset + 1:end], "little") << shift), end


def write_varint(value: int) -> bytes:
    """Encode a non-negative integer as a YouTube UMP varint."""
    if value < 0 or value > 0xFFFFFFFF:
        raise ValueError("UMP varint must be in range [0, 2^32 - 1]")
    if value < 0x80:
        return bytes([value])
    if value < 0x4000:
        return bytes([0x80 | (value & 0x3F), (value >> 6) & 0xFF])
    if value < 0x200000:
        return bytes([
            0xC0 | (value & 0x1F),
            (value >> 5) & 0xFF,
            (value >> 13) & 0xFF,
        ])
    if value < 0x10000000:
        return bytes([
            0xE0 | (value & 0x0F),
            (value >> 4) & 0xFF,
            (value >> 12) & 0xFF,
            (value >> 20) & 0xFF,
        ])
    return bytes([0xF0]) + value.to_bytes(4, "little")


def iter_ump_parts(buf: bytes) -> Iterator[UmpPart]:
    """Yield :class:`UmpPart` frames from a raw UMP binary buffer."""
    offset = 0
    total = len(buf)
    while offset < total:
        part_id, offset = read_varint(buf, offset)
        size, offset = read_varint(buf, offset)
        end = offset + size
        if end > total:
            raise ValueError(
                f"Truncated UMP part {part_id}: expected {size} bytes, "
                f"got {total - offset}"
            )
        yield UmpPart(part_id=part_id, data=buf[offset:end])
        offset = end


def parse_ump_parts(buf: bytes) -> list[UmpPart]:
    """Parse all :class:`UmpPart` frames from a raw UMP binary buffer."""
    return list(iter_ump_parts(buf))


def has_sabr_url(streaming_data: dict) -> bool:
    """Return True if ``streamingData`` carries a ``serverAbrStreamingUrl``."""
    return (
        isinstance(streaming_data, dict)
        and isinstance(streaming_data.get("serverAbrStreamingUrl"), str)
        and bool(streaming_data["serverAbrStreamingUrl"])
    )


def is_sabr_only(streaming_data: dict) -> bool:
    """Return True if ``streamingData`` offers SABR without direct format URLs."""
    if not has_sabr_url(streaming_data):
        return False
    formats = (
        list(streaming_data.get("formats") or [])
        + list(streaming_data.get("adaptiveFormats") or [])
    )
    return not any(
        isinstance(fmt, dict) and fmt.get("url") for fmt in formats
    )


# --- protobuf wire format (just what SABR uses) ---------------------------

def _pb_varint(value: int) -> bytes:
    if value < 0:
        raise ValueError("protobuf varints here must be non-negative")
    out = bytearray()
    while True:
        low = value & 0x7F
        value >>= 7
        if value:
            out.append(low | 0x80)
        else:
            out.append(low)
            return bytes(out)


def encode_message(fields: list[tuple[int, object]]) -> bytes:
    """Serialize ``(field number, value)`` pairs as a protobuf message.

    ints are varints, ``str``/``bytes`` are length-delimited, and a list is
    a nested message of the same kind of pairs.

    :raises ValueError: if an int is negative.
    """
    out = bytearray()
    for number, value in fields:
        if isinstance(value, int):
            out += _pb_varint(number << 3) + _pb_varint(value)
            continue
        if isinstance(value, str):
            value = value.encode("utf-8")
        elif isinstance(value, list):
            value = encode_message(value)
        out += _pb_varint(number << 3 | 2) + _pb_varint(len(value)) + value
    return bytes(out)


def decode_message(buf: bytes) -> dict[int, list]:
    """Parse a protobuf message into ``{field number: [values]}``.

    Varints and fixed-width fields come back as ints, length-delimited
    fields as ``bytes`` (decode nested messages with another call). Unknown
    fields are kept, so messages that grow new fields still parse.

    :raises ValueError: if the buffer is not a well-formed message.
    """
    fields: dict[int, list] = {}
    pos = 0
    end = len(buf)

    def varint() -> int:
        nonlocal pos
        value = shift = 0
        while True:
            if pos >= end:
                raise ValueError("Truncated protobuf varint")
            byte = buf[pos]
            pos += 1
            value |= (byte & 0x7F) << shift
            if byte < 0x80:
                return value
            shift += 7
            if shift > 63:
                raise ValueError("Protobuf varint too long")

    while pos < end:
        key = varint()
        number, wire = key >> 3, key & 7
        if number == 0:
            raise ValueError("Invalid protobuf field number 0")
        if wire == 0:
            value = varint()
        elif wire == 2:
            size = varint()
            if pos + size > end:
                raise ValueError("Truncated protobuf field")
            value = bytes(buf[pos:pos + size])
            pos += size
        elif wire in (1, 5):
            size = 8 if wire == 1 else 4
            if pos + size > end:
                raise ValueError("Truncated protobuf field")
            value = int.from_bytes(buf[pos:pos + size], "little")
            pos += size
        else:
            raise ValueError(f"Unsupported protobuf wire type {wire}")
        fields.setdefault(number, []).append(value)
    return fields


def _first(message: dict[int, list], number: int, default=None):
    values = message.get(number)
    return values[0] if values else default


def _int(message: dict[int, list], number: int, default=None):
    """Like :func:`_first`, for a field that must be a number."""
    value = _first(message, number, default)
    if value is not default and not isinstance(value, int):
        raise ValueError(f"protobuf field {number} is not a number")
    return value


# --- messages ---------------------------------------------------------------

@dataclass(frozen=True)
class FormatId:
    """Identifies a format: itag, last-modified time and ``xtags``."""

    itag: int
    lmt: int = 0
    xtags: str = ""

    @classmethod
    def from_format(cls, fmt: dict) -> "FormatId":
        """The id of a ``streamingData`` format dict."""
        return cls(
            int(fmt["itag"]),
            int(fmt.get("lastModified") or 0),
            fmt.get("xtags") or "",
        )

    @classmethod
    def decode(cls, buf: bytes) -> "FormatId":
        message = decode_message(buf)
        return cls(
            _first(message, 1, 0),
            _first(message, 2, 0),
            _first(message, 3, b"").decode("utf-8", "replace"),
        )

    def fields(self) -> list[tuple[int, object]]:
        out: list[tuple[int, object]] = [(1, self.itag)]
        if self.lmt:
            out.append((2, self.lmt))
        if self.xtags:
            out.append((3, self.xtags))
        return out


@dataclass(frozen=True)
class SabrFormat:
    """A format the server offers, as listed in ``streamingData``."""

    id: FormatId
    kind: str  # "audio" or "video"
    content_length: int = 0
    duration_ms: int = 0


@dataclass(eq=False)
class SabrSource:
    """What it takes to talk to a video's SABR server.

    :param str url:
        The ``serverAbrStreamingUrl`` of the player response.
    :param bytes ustreamer_config:
        The decoded ``videoPlaybackUstreamerConfig``, which the server
        refuses requests without.
    :param formats:
        Every format of the player response, so the formats not being
        downloaded can be told apart.
    :param dict client_info:
        ``clientName`` (YouTube's number), ``clientVersion``, ``osName``,
        ``osVersion``, ``deviceMake`` and ``deviceModel`` of the client that
        got the player response; any may be missing.
    :param bytes po_token:
        (Optional) A proof-of-origin token, as decoded bytes, for clients
        the server challenges.
    :param reload:
        (Optional) Called with the token of a reload request from the
        server. It fetches the player response again and updates this
        source in place with :meth:`update`.
    :param float timeout:
        (Optional) Seconds the request made by ``reload`` may take. A
        download sets it to its own timeout before it calls ``reload``.
    """

    url: str
    ustreamer_config: bytes
    formats: tuple[SabrFormat, ...] = ()
    client_info: dict = field(default_factory=dict)
    user_agent: str | None = None
    po_token: bytes | None = None
    reload: Callable[[str], None] | None = None
    timeout: float | None = None

    @classmethod
    def from_player_response(
        cls, response: dict, innertube=None, po_token: str | None = None
    ) -> "SabrSource | None":
        """Build a source from a player response, or None if it has no SABR.

        :param dict response:
            The ``/player`` response.
        :param innertube:
            (Optional) The :class:`InnerTube <pytube.innertube.InnerTube>`
            that got ``response``, to describe the client to the server.
        :param str po_token:
            (Optional) PO token in the urlsafe base64 form pytube is given.
        """
        streaming_data = response.get("streamingData") or {}
        config = (
            response.get("playerConfig", {})
            .get("mediaCommonConfig", {})
            .get("mediaUstreamerRequestConfig", {})
            .get("videoPlaybackUstreamerConfig")
        )
        if not (has_sabr_url(streaming_data) and config):
            return None

        formats = []
        for fmt in (
            list(streaming_data.get("formats") or [])
            + list(streaming_data.get("adaptiveFormats") or [])
        ):
            kind = fmt.get("mimeType", "").split("/")[0]
            if kind in ("audio", "video"):
                formats.append(SabrFormat(
                    FormatId.from_format(fmt),
                    kind,
                    int(fmt.get("contentLength") or 0),
                    int(fmt.get("approxDurationMs") or 0),
                ))

        client_info = {}
        user_agent = None
        if innertube is not None:
            client = innertube.context.get("client", {})
            name = innertube.header.get("X-Youtube-Client-Name")
            if name:
                client_info["clientName"] = int(name)
            for key in (
                "clientVersion", "osName", "osVersion",
                "deviceMake", "deviceModel",
            ):
                if key in client:
                    client_info[key] = str(client[key])
            user_agent = innertube.header.get("User-Agent")

        token = None
        if po_token:
            try:
                token = _b64decode(po_token)
            except ValueError:
                # Listing the streams, and direct urls, still work without it.
                logger.warning(
                    "po_token isn't base64, so SABR requests go without it"
                )

        return cls(
            url=streaming_data["serverAbrStreamingUrl"],
            ustreamer_config=_b64decode(config),
            formats=tuple(formats),
            client_info=client_info,
            user_agent=user_agent,
            po_token=token,
        )

    def update(self, fresh: "SabrSource") -> None:
        """Take the url, config and formats of a reloaded player response."""
        self.url = fresh.url
        self.ustreamer_config = fresh.ustreamer_config
        self.formats = fresh.formats

    @property
    def expire(self) -> int | None:
        """When ``url`` stops working, as epoch seconds."""
        expire = parse_qs(urlsplit(self.url).query).get("expire")
        return int(expire[0]) if expire else None

    def find(self, format_id: FormatId) -> SabrFormat | None:
        for fmt in self.formats:
            if fmt.id.itag == format_id.itag and fmt.id.xtags == format_id.xtags:
                return fmt
        return None


def _domain(url: str) -> str:
    """The last two labels of the url's host, e.g. ``googlevideo.com``."""
    return ".".join((urlsplit(url).hostname or "").split(".")[-2:])


def _b64decode(value: str) -> bytes:
    return urlsafe_b64decode(value + "=" * (-len(value) % 4))


@dataclass
class _Segment:
    """A media segment while its parts arrive."""

    format_id: FormatId
    sequence: int | None  # None for the init segment
    start: int  # byte offset in the file
    length: int
    start_ms: int
    duration_ms: int
    chunks: list[bytes] = field(default_factory=list)
    received: int = 0


def _parse_media_header(payload: bytes) -> tuple[int, _Segment]:
    message = decode_message(payload)
    format_id = (
        FormatId.decode(message[13][0])
        if 13 in message
        else FormatId(
            _first(message, 3, 0),
            _first(message, 4, 0),
            _first(message, 5, b"").decode("utf-8", "replace"),
        )
    )
    start_ms = _first(message, 11)
    duration_ms = _first(message, 12)
    if 15 in message:  # the same, in the format's own time scale
        ticks = decode_message(message[15][0])
        scale = _first(ticks, 3) or 1000
        if start_ms is None:
            start_ms = _first(ticks, 1, 0) * 1000 // scale
        if duration_ms is None:
            duration_ms = _first(ticks, 2, 0) * 1000 // scale
    init = bool(_first(message, 8, 0))
    return _first(message, 1, 0), _Segment(
        format_id=format_id,
        sequence=None if init else _first(message, 9, 0),
        start=_first(message, 6, 0),
        length=_first(message, 14, 0),
        start_ms=start_ms or 0,
        duration_ms=duration_ms or 0,
    )


# SABR error parts say what to do about them (see base.js): 2 is fatal,
# 3 asks the client to try another host, the others can be retried.
_ERROR_ACTION_FATAL = 2

# ClientAbrState field 40 value that asks for the audio track only.
_AUDIO_ONLY = 1
# What the server says when the track pytube asked it to leave out was one it
# has to send.
_SELECTION_ERRORS = ("sabr.no_audio_selected", "sabr.no_video_selected")
# Times a download follows the server's request to reload the player response.
MAX_RELOADS = 2
# How long one request may take with no timeout given.
DEFAULT_TIMEOUT = 30
# Responses in a row that bring nothing new before giving up.
MAX_EMPTY_RESPONSES = 5
# Longest pause the server may ask for between two requests, in seconds.
MAX_BACKOFF = 30
# Hard limit on requests for one format, a backstop against loops.
MAX_REQUESTS = 100_000
# Reads of a response body, in bytes.
_READ_SIZE = 64 * 1024


def _open(source: SabrSource, url: str, body: bytes, timeout):
    headers = {"Content-Type": "application/x-protobuf"}
    if source.user_agent:
        headers["User-Agent"] = source.user_agent
    return request._execute_request(
        url, method="POST", headers=headers, data=body, timeout=timeout
    )


class SabrDownload:
    """Downloads one format from a SABR server, as an iterator of bytes.

    The bytes are the format's file in order, exactly what a direct url
    would serve. Segments are requested a few seconds at a time; after
    each response the client reports what it holds (buffered ranges) and
    how far it has "played", which is what makes the server send the next
    stretch. Only the wanted format's track is asked for: audio formats
    with the audio-only mode, video formats by reporting the audio as
    fully buffered.

    :param SabrSource source:
        The video's SABR source.
    :param FormatId format_id:
        The format to download.
    :param timeout:
        Seconds each request may take (default 30).
    :param int max_retries:
        Times a request that failed on the network or with a server error
        is repeated before giving up.
    :raises SABRServerError:
        The server refused the request.
    :raises SABRReloadRequired:
        The server wants the player response fetched again and the source
        can't do that (it has no ``reload``), or it keeps asking.
    :raises SABRAttestationRequired:
        The server demands a PO token, or stopped streaming because it
        wants one.
    :raises SABRStalled:
        The server stopped delivering new media.
    :raises SABRError:
        On HTTP errors and incomplete downloads.
    """

    def __init__(
        self,
        source: SabrSource,
        format_id: FormatId,
        timeout=None,
        max_retries: int | None = 0,
    ):
        self.source = source
        self.format_id = format_id
        self.timeout = DEFAULT_TIMEOUT if timeout is None else timeout
        self.max_retries = max_retries or 0

        target = source.find(format_id)
        if target is None:
            raise exceptions.SABRError(
                f"itag {format_id.itag} is not among the formats of the "
                "SABR source"
            )
        self.target = target
        # The audio of a video download is claimed as buffered, so the
        # server doesn't send it (unless it won't have that).
        self.other = self._companion()

        # Kept per download: another download of the video may reload the
        # shared source, and this one keeps talking to the url it has.
        self.url = source.url
        self.config = source.ustreamer_config
        # Whether to claim ``other`` as buffered; it stays selected either way.
        self.claim_other = True
        self.cookie: bytes | None = None
        self.backoff_ms = 0
        self.contexts: dict[int, tuple[bytes, bool]] = {}
        self.sending: set[int] = set()
        self.protection_status = 1
        self.end_sequence: int | None = None

        self._next = 0  # bytes of the file written out
        self._pending: dict[int, bytes] = {}  # segments that arrived early
        self._pending_info: dict[int, _Segment] = {}
        self._last_sequence = 0
        self._buffered_end_ms = 0
        self._buffered_start_ms: int | None = None
        self._empty = 0
        self._reloads = 0
        self.requests = 0

    def _companion(self) -> SabrFormat | None:
        """The audio format that goes with a video download, or None."""
        if self.target.kind != "video":
            return None
        audio = [f for f in self.source.formats if f.kind == "audio"]
        return next((f for f in audio if not f.id.xtags), None) or (
            audio[0] if audio else None
        )

    # -- request ----------------------------------------------------------

    def _formats_for(self, kind: str) -> FormatId | None:
        if self.target.kind == kind:
            return self.format_id
        return self.other.id if self.other else None

    def _build_request(self) -> bytes:
        abr_state = [(28, self._buffered_end_ms)]
        if self.target.kind == "audio":
            abr_state.append((40, _AUDIO_ONLY))
        fields: list[tuple[int, object]] = [(1, abr_state)]
        if self._last_sequence:
            fields.append((3, [
                (1, self.format_id.fields()),
                (2, self._buffered_start_ms or 0),
                (3, self._buffered_end_ms - (self._buffered_start_ms or 0)),
                (4, 1),
                (5, self._last_sequence),
            ]))
        if self.other and self.claim_other:
            # Claimed as buffered from start to end (the segment number is
            # only an upper bound; the server goes by time).
            fields.append((3, [
                (1, self.other.id.fields()),
                (2, 0),
                (3, self.other.duration_ms or self.target.duration_ms),
                (4, 1),
                (5, 0x7FFFFFFF),
            ]))
        fields.append((5, self.config))
        for number, kind in ((16, "audio"), (17, "video")):
            format_id = self._formats_for(kind)
            if format_id:
                fields.append((number, format_id.fields()))

        client = self.source.client_info
        context: list[tuple[int, object]] = []
        info = []
        for number, key in (
            (12, "deviceMake"), (13, "deviceModel"), (16, "clientName"),
            (17, "clientVersion"), (18, "osName"), (19, "osVersion"),
        ):
            if key in client:
                info.append((number, client[key]))
        if info:
            context.append((1, info))
        if self.source.po_token:
            context.append((2, self.source.po_token))
        if self.cookie:
            context.append((3, self.cookie))
        for kind, (value, by_default) in self.contexts.items():
            if kind in self.sending or by_default:
                context.append((5, [(1, kind), (2, value)]))
            else:
                context.append((6, kind))
        fields.append((19, context))
        return encode_message(fields)

    # -- response -----------------------------------------------------------

    def _handle_part(self, part_id: int, payload: bytes, segments: dict):
        """Apply one part; yields bytes that became ready to write."""
        if part_id == PART_MEDIA_HEADER:
            header_id, segment = _parse_media_header(payload)
            if segment.format_id.itag == self.format_id.itag and (
                segment.format_id.xtags == self.format_id.xtags
            ):
                segments[header_id] = segment
        elif part_id == PART_MEDIA:
            segment = segments.get(payload[0]) if payload else None
            if segment is not None:
                segment.chunks.append(payload[1:])
                segment.received += len(payload) - 1
        elif part_id == PART_MEDIA_END:
            segment = segments.pop(payload[0], None) if payload else None
            if segment is not None:
                yield from self._finish_segment(segment)
        elif part_id == PART_NEXT_REQUEST_POLICY:
            policy = decode_message(payload)
            self.backoff_ms = _int(policy, 4, 0)
            self.cookie = _first(policy, 7, self.cookie)
        elif part_id == PART_FORMAT_INIT:
            init = decode_message(payload)
            format_id = FormatId.decode(_first(init, 2, b""))
            if format_id.itag == self.format_id.itag and (
                format_id.xtags == self.format_id.xtags
                # Another revision ends elsewhere; 0 is one that isn't named.
                and (not format_id.lmt or not self.format_id.lmt
                     or format_id.lmt == self.format_id.lmt)
            ):
                self.end_sequence = _int(init, 4, self.end_sequence)
        elif part_id == PART_SABR_REDIRECT:
            url = _first(decode_message(payload), 1, b"").decode("utf-8")
            if url:
                # The next request carries the PO token and session cookie.
                if urlsplit(url).scheme != "https":
                    raise ValueError("redirect to a url that isn't https")
                if _domain(url) != _domain(self.source.url):
                    raise ValueError("redirect to another domain")
                logger.debug("SABR redirect to %s", urlsplit(url).netloc)
                self.url = url
        elif part_id == PART_SABR_ERROR:
            error = decode_message(payload)
            error_type = _first(error, 1, b"").decode("utf-8", "replace")
            action = _first(error, 2, 0)
            if action == _ERROR_ACTION_FATAL:
                raise exceptions.SABRServerError(error_type, action)
            logger.debug("SABR error %s (action %s)", error_type, action)
        elif part_id == PART_SEEK:
            seek = decode_message(payload)
            ticks, scale = _first(seek, 1), _first(seek, 2)
            if ticks is not None and scale:
                logger.debug("SABR seek to %s ms", ticks * 1000 // scale)
        elif part_id == PART_RELOAD:
            reload = _first(decode_message(payload), 1, b"")
            token = _first(decode_message(reload), 1, b"")
            if not isinstance(token, bytes):
                raise ValueError("reload token is not a string")
            raise exceptions.SABRReloadRequired(token)
        elif part_id == PART_CONTEXT_UPDATE:
            update = decode_message(payload)
            kind = _first(update, 1)
            if kind is not None and _first(update, 2) != 2:
                self.contexts[kind] = (
                    _first(update, 3, b""), bool(_first(update, 4, 0))
                )
        elif part_id == PART_CONTEXT_POLICY:
            policy = decode_message(payload)
            self.sending.update(_ints(policy.get(1, [])))
            self.sending.difference_update(_ints(policy.get(2, [])))
            for kind in _ints(policy.get(3, [])):
                self.contexts.pop(kind, None)
                self.sending.discard(kind)
        elif part_id == PART_PROTECTION_STATUS:
            self.protection_status = _first(decode_message(payload), 1, 1)

    def _finish_segment(self, segment: _Segment):
        if segment.length and segment.received != segment.length:
            # Cut short; it is asked for again, as it isn't marked buffered.
            logger.debug(
                "SABR segment %s truncated: %s of %s bytes",
                segment.sequence, segment.received, segment.length,
            )
            return
        data = b"".join(segment.chunks)
        if segment.start < self._next or segment.start in self._pending:
            return  # already have it
        self._pending[segment.start] = data
        if segment.sequence is not None:
            self._pending_info[segment.start] = segment
        while self._next in self._pending:
            data = self._pending.pop(self._next)
            done = self._pending_info.pop(self._next, None)
            self._next += len(data)
            if done is not None:
                self._last_sequence = done.sequence
                if self._buffered_start_ms is None:
                    self._buffered_start_ms = done.start_ms
                self._buffered_end_ms = done.start_ms + done.duration_ms
            if data:
                yield data

    def _read_response(self, response) -> Iterator[bytes]:
        segments: dict[int, _Segment] = {}
        buf = bytearray()
        while True:
            chunk = response.read(_READ_SIZE)
            if not chunk:
                break
            buf += chunk
            pos = 0
            while True:
                try:
                    part_id, after_id = read_varint(buf, pos)
                    size, start = read_varint(buf, after_id)
                except ValueError:
                    break  # header not complete yet
                if start + size > len(buf):
                    break
                try:
                    yield from self._handle_part(
                        part_id, bytes(buf[start:start + size]), segments
                    )
                except (AttributeError, IndexError, TypeError) as e:
                    # A field of another type or shape than expected.
                    raise ValueError(
                        f"unexpected field in UMP part {part_id}: {e}"
                    ) from e
                pos = start + size
            del buf[:pos]
        if buf:
            raise http.client.IncompleteRead(bytes(buf))

    def _exchange(self) -> Iterator[bytes]:
        """One request/response round trip, retried on network errors."""
        body = self._build_request()
        attempt = 0
        while True:
            try:
                response = _open(self.source, self.url, body, self.timeout)
                try:
                    yield from self._read_response(response)
                finally:
                    response.close()
                return
            except HTTPError as e:
                if e.code < 500 and e.code != 429:
                    raise exceptions.SABRHTTPError(e.code) from e
                error: Exception = e
            except (
                URLError, OSError, http.client.HTTPException
            ) as e:
                error = e
            except ValueError as e:
                raise exceptions.SABRError(
                    f"Malformed SABR response: {e}"
                ) from e
            if attempt >= self.max_retries:
                raise exceptions.SABRError(
                    f"SABR request failed: {error}"
                ) from error
            attempt += 1
            logger.debug("SABR request failed (%s), retrying", error)
            time.sleep(min(2 ** attempt, MAX_BACKOFF))
            body = self._build_request()

    # -- driver ---------------------------------------------------------------

    @property
    def complete(self) -> bool:
        if self.target.content_length:
            return self._next >= self.target.content_length
        return bool(
            self.end_sequence and self._last_sequence >= self.end_sequence
        )

    def _reload(self, token: bytes) -> None:
        """Have the source fetch a fresh player response, and switch to it."""
        if self._reloads >= MAX_RELOADS or self.source.reload is None:
            raise exceptions.SABRReloadRequired(token)
        self._reloads += 1
        logger.debug("SABR reload %s", self._reloads)
        self.source.timeout = self.timeout
        try:
            self.source.reload(token.decode("utf-8"))
        except HTTPError as e:
            raise exceptions.SABRHTTPError(e.code) from e
        except (
            OSError, http.client.HTTPException, ValueError,
            # A response of another shape than a player response has.
            AttributeError, KeyError, TypeError,
        ) as e:
            raise exceptions.SABRError(f"SABR reload failed: {e}") from e
        target = self.source.find(self.format_id)
        if target is None or target.id != self.format_id:
            raise exceptions.SABRError(
                f"itag {self.format_id.itag} changed in the reloaded "
                "player response"
            )
        if not target.content_length:  # keep the size the download began with
            target = replace(target, content_length=self.target.content_length)
        self.target = target
        self.other = self._companion()  # the old one may be gone
        self.url = self.source.url
        self.config = self.source.ustreamer_config
        self.cookie = None
        self.contexts.clear()
        self.sending.clear()

    def _unattested(self) -> exceptions.SABRAttestationRequired:
        return exceptions.SABRAttestationRequired(
            token_sent=bool(self.source.po_token),
            reached_ms=self._buffered_end_ms,
            duration_ms=self.target.duration_ms,
        )

    def __iter__(self) -> Iterator[bytes]:
        while not self.complete:
            if self.requests >= MAX_REQUESTS:
                raise exceptions.SABRStalled(self.requests)
            self.requests += 1
            before = (self._next, len(self._pending))
            try:
                yield from self._exchange()
            except exceptions.SABRReloadRequired as e:
                self._reload(e.token)
                continue
            except exceptions.SABRServerError as e:
                if (
                    e.error_type not in _SELECTION_ERRORS
                    or not self.other
                    or not self.claim_other
                ):
                    raise
                logger.debug("SABR: %s, not leaving the audio out", e.error_type)
                self.claim_other = False
                continue
            logger.debug(
                "SABR request %s: %s bytes, seq %s, buffered to %s ms, "
                "backoff %s ms, protection %s",
                self.requests, self._next, self._last_sequence,
                self._buffered_end_ms, self.backoff_ms, self.protection_status,
            )
            if self.protection_status == 3:
                raise self._unattested()
            if (self._next, len(self._pending)) == before:
                self._empty += 1
                if self._empty >= MAX_EMPTY_RESPONSES:
                    if self.protection_status != 1:
                        raise self._unattested()
                    raise exceptions.SABRStalled(self.requests)
            else:
                self._empty = 0
            if self.backoff_ms and not self.complete:
                time.sleep(min(self.backoff_ms / 1000, MAX_BACKOFF))
        expected = self.target.content_length
        if expected and self._next != expected:
            raise exceptions.SABRError(
                f"SABR download of itag {self.format_id.itag} has "
                f"{self._next} bytes, expected {expected}"
            )


def _ints(values: list) -> list[int]:
    """Repeated varints, as written either one per tag or packed."""
    out = []
    for value in values:
        if isinstance(value, bytes):
            pos = 0
            while pos < len(value):
                number = shift = 0
                while True:
                    byte = value[pos]
                    pos += 1
                    number |= (byte & 0x7F) << shift
                    shift += 7
                    if byte < 0x80:
                        break
                out.append(number)
        else:
            out.append(value)
    return out


def download(
    source: SabrSource,
    format_id: FormatId,
    timeout=None,
    max_retries: int | None = 0,
) -> Iterator[bytes]:
    """Yield the file of one format from a SABR source, in order."""
    return iter(SabrDownload(source, format_id, timeout, max_retries))


__all__ = [
    "FormatId", "SabrDownload", "SabrFormat", "SabrSource", "UmpPart",
    "decode_message", "download", "encode_message", "has_sabr_url",
    "is_sabr_only", "iter_ump_parts", "parse_ump_parts", "read_varint",
    "write_varint",
]
