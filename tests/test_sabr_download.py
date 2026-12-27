"""Tests for downloading through SABR, against a scripted fake server.

The fake speaks the protocol the way the real server was observed to (UMP
parts with media headers, media and end markers, policy, redirects and
errors), built from small synthetic files: no recorded traffic.
"""
import io
import os
from pathlib import Path
from unittest import mock
from urllib.error import HTTPError, URLError

import pytest

from pytube import MergedStream, Stream, YouTube, cli, exceptions, sabr
from pytube.innertube import InnerTube
from pytube.monostate import Monostate
from pytube.sabr import (
    FormatId,
    SabrDownload,
    SabrFormat,
    SabrSource,
    decode_message,
    encode_message,
    write_varint,
)

URL = "https://rr1.example.invalid/videoplayback?expire=2000000000&sabr=1"
CONFIG = b"ustreamer-config"
LMT = 1700000000000000


def part(part_id, payload=b""):
    return write_varint(part_id) + write_varint(len(payload)) + payload


def media_header(header_id, itag, start, length, sequence=None,
                 start_ms=0, duration_ms=0):
    fields = [
        (1, header_id), (2, "vid"), (3, itag), (4, LMT), (6, start),
        (13, [(1, itag), (2, LMT)]), (14, length),
    ]
    if sequence is None:
        fields.append((8, 1))
    else:
        fields += [
            (9, sequence),
            (15, [(1, start_ms * 90), (2, duration_ms * 90), (3, 90000)]),
        ]
    return part(sabr.PART_MEDIA_HEADER, encode_message(fields))


def policy(cookie=None, backoff=0):
    fields = [(1, 15000), (2, 15000)]
    if backoff:
        fields.append((4, backoff))
    if cookie:
        fields.append((7, cookie))
    return part(sabr.PART_NEXT_REQUEST_POLICY, encode_message(fields))


def error(error_type, action):
    return part(
        sabr.PART_SABR_ERROR, encode_message([(1, error_type), (2, action)])
    )


class Track:
    """A format's file, cut into an init segment and fixed-length segments."""

    def __init__(self, itag, kind, size, init=10, segment=100, seconds=10):
        self.itag = itag
        self.kind = kind
        self.data = bytes((itag + i) % 251 for i in range(size))
        self.cuts = [(0, init)]
        pos = init
        while pos < size:
            self.cuts.append((pos, min(pos + segment, size)))
            pos = self.cuts[-1][1]
        self.seconds = seconds

    @property
    def id(self):
        return FormatId(self.itag, LMT)

    def format(self):
        return SabrFormat(
            self.id, self.kind, len(self.data),
            (len(self.cuts) - 1) * self.seconds * 1000,
        )

    def segment(self, header_id, index, split=1):
        """UMP parts of segment ``index`` (0 is the init segment)."""
        start, end = self.cuts[index]
        sequence = index or None
        out = media_header(
            header_id, self.itag, start, end - start, sequence,
            (index - 1) * self.seconds * 1000, self.seconds * 1000,
        )
        body = self.data[start:end]
        step = max(1, len(body) // split)
        for i in range(0, len(body), step):
            out += part(sabr.PART_MEDIA, bytes([header_id]) + body[i:i + step])
        return out + part(sabr.PART_MEDIA_END, bytes([header_id]))


class FakeResponse:
    def __init__(self, body, chunk=7):
        self.body = io.BytesIO(body)
        self.chunk = chunk

    def read(self, size=-1):
        # Short reads, so parts straddle reads.
        return self.body.read(self.chunk)

    def close(self):
        self.body.close()


class FakeServer:
    """Answers SABR requests from tracks, a segment batch at a time."""

    def __init__(self, tracks, per_response=2, script=None):
        self.tracks = {t.itag: t for t in tracks}
        self.per_response = per_response
        self.script = list(script or [])  # one callable (or None) per call
        self.calls = []  # (url, decoded request)

    def __call__(self, source, url, body, timeout):
        request = decode_message(body)
        self.calls.append((url, request))
        hook = self.script.pop(0) if self.script else None
        if hook is not None:
            result = hook(self, request)
            if result is not None:
                return result
        return FakeResponse(self.respond(request))

    def have(self, request, itag):
        """Last segment of ``itag`` the request claims to hold."""
        for raw in request.get(3, []):
            claim = decode_message(raw)
            if decode_message(claim[1][0])[1][0] == itag:
                return claim[5][0]
        return 0

    def wanted(self, request):
        """The tracks a request asks media for."""
        out = []
        for number in (16, 17):
            for raw in request.get(number, []):
                itag = decode_message(raw)[1][0]
                if itag in self.tracks:
                    out.append(self.tracks[itag])
        return out

    def respond(self, request, with_policy=True):
        body = policy(cookie=b"cookie-%d" % len(self.calls)) if with_policy else b""
        for header_id, track in enumerate(self.wanted(request)):
            last = self.have(request, track.itag)
            segments = len(track.cuts) - 1
            if last >= segments:
                continue
            if last == 0 and not self._claimed(request, track):
                body += track.segment(header_id * 10, 0)
            for index in range(last + 1, min(last + 1 + self.per_response,
                                             segments + 1)):
                body += track.segment(header_id * 10 + index, index)
        return body

    @staticmethod
    def _claimed(request, track):
        return any(
            decode_message(decode_message(raw)[1][0])[1][0] == track.itag
            for raw in request.get(3, [])
        )


def make_source(*tracks, **kwargs):
    return SabrSource(
        URL, CONFIG, tuple(t.format() for t in tracks),
        client_info={"clientName": 5, "clientVersion": "1.0"}, **kwargs
    )


@pytest.fixture
def no_sleep(monkeypatch):
    sleeps = []
    monkeypatch.setattr(sabr.time, "sleep", sleeps.append)
    monkeypatch.setattr(sabr, "MAX_EMPTY_RESPONSES", 3)
    return sleeps


@pytest.fixture
def video():
    return Track(137, "video", 1010, init=10, segment=100)


@pytest.fixture
def audio():
    return Track(140, "audio", 410, init=10, segment=50)


def run(server, source, track, monkeypatch, **kwargs):
    monkeypatch.setattr(sabr, "_open", server)
    return b"".join(sabr.download(source, track.id, **kwargs))


# Protobuf and framing


def test_message_round_trip():
    message = [(1, 300), (2, "text"), (3, b"\x00\xff"), (4, [(1, 7), (1, 8)])]
    decoded = decode_message(encode_message(message))
    assert decoded[1] == [300]
    assert decoded[2] == [b"text"]
    assert decoded[3] == [b"\x00\xff"]
    assert decode_message(decoded[4][0]) == {1: [7, 8]}


def test_decode_keeps_fixed_width_and_unknown_fields():
    raw = bytes([0x0D]) + (5).to_bytes(4, "little")  # field 1, fixed32
    raw += bytes([0x11]) + (6).to_bytes(8, "little")  # field 2, fixed64
    assert decode_message(raw) == {1: [5], 2: [6]}


@pytest.mark.parametrize(
    "raw", [b"\x08", b"\x12\x05ab", b"\x00\x01", b"\x0b", b"\x80" * 11]
)
def test_decode_rejects_malformed_messages(raw):
    with pytest.raises(ValueError):
        decode_message(raw)


# Downloading


def test_downloads_the_whole_file_in_order(video, audio, monkeypatch):
    server = FakeServer([video, audio])
    source = make_source(video, audio)
    data = run(server, source, video, monkeypatch)
    assert data == video.data
    # 10 segments, two a response
    assert len(server.calls) == 5
    first = server.calls[0][1]
    # the server is told what to send: the video wanted, the audio claimed
    # as held, and who is asking
    assert decode_message(first[17][0])[1] == [137]
    assert decode_message(first[16][0])[1] == [140]
    claim = decode_message(first[3][0])
    assert decode_message(claim[1][0])[1] == [140]
    context = decode_message(first[19][0])
    assert decode_message(context[1][0])[16] == [5]
    assert first[5] == [CONFIG]


def test_requests_report_progress_to_the_server(video, audio, monkeypatch):
    server = FakeServer([video, audio])
    run(server, make_source(video, audio), video, monkeypatch)
    times, claims, cookies = [], [], []
    for _, request in server.calls:
        times.append(decode_message(request[1][0])[28][0])
        ours = [
            decode_message(raw) for raw in request.get(3, [])
            if decode_message(decode_message(raw)[1][0])[1] == [137]
        ]
        claims.append(
            (ours[0][2][0], ours[0][3][0], ours[0][5][0]) if ours else None
        )
        context = decode_message(request[19][0])
        cookies.append(context.get(3, [None])[0])
    # "played" up to the end of what is buffered, 10 s a segment
    assert times == [0, 20000, 40000, 60000, 80000]
    assert claims == [
        None, (0, 20000, 2), (0, 40000, 4), (0, 60000, 6), (0, 80000, 8),
    ]
    # the playback cookie of each response comes back in the next request
    assert cookies == [None, b"cookie-1", b"cookie-2", b"cookie-3", b"cookie-4"]


def test_po_token_is_sent_in_the_streamer_context(video, monkeypatch):
    server = FakeServer([video])
    run(server, make_source(video, po_token=b"\x01token"), video, monkeypatch)
    for _, request in server.calls:
        assert decode_message(request[19][0])[2] == [b"\x01token"]


def test_requests_do_not_describe_an_unknown_client(video, monkeypatch):
    server = FakeServer([video])
    source = SabrSource(URL, CONFIG, (video.format(),))
    run(server, source, video, monkeypatch)
    context = decode_message(server.calls[0][1][19][0])
    assert 1 not in context and 2 not in context


def test_audio_is_asked_for_in_audio_only_mode(video, audio, monkeypatch):
    server = FakeServer([video, audio])
    data = run(server, make_source(video, audio), audio, monkeypatch)
    assert data == audio.data
    for _, request in server.calls:
        assert decode_message(request[1][0])[40] == [1]
        assert 17 not in request
        assert 3 not in request or all(
            decode_message(decode_message(raw)[1][0])[1] == [140]
            for raw in request[3]
        )


def test_media_split_across_parts_and_reads(video, monkeypatch):
    class Splitting(FakeServer):
        def respond(self, request):
            body = policy()
            last = self.have(request, 137)
            if last == 0:
                body += video.segment(0, 0, split=3)
            for index in range(last + 1, min(last + 3, len(video.cuts))):
                body += video.segment(index, index, split=4)
            return body

    data = run(Splitting([video]), make_source(video), video, monkeypatch)
    assert data == video.data


def test_other_formats_and_early_segments_are_sorted_out(video, audio, monkeypatch):
    class Shuffling(FakeServer):
        def respond(self, request):
            last = self.have(request, 137)
            body = policy()
            if last == 0:
                body += video.segment(1, 0)
            # segment 2 arrives before segment 1, with audio between
            body += video.segment(2, last + 2) if last + 2 < len(video.cuts) else b""
            body += audio.segment(3, 1)
            body += video.segment(4, last + 1)
            return body

    data = run(Shuffling([video, audio]), make_source(video, audio), video, monkeypatch)
    assert data == video.data


def test_redirect_is_followed(video, monkeypatch):
    new_url = "https://rr2.example.invalid/videoplayback?expire=2000000000"
    redirect = part(sabr.PART_SABR_REDIRECT, encode_message([(1, new_url)]))

    def with_redirect(server, request):
        return FakeResponse(redirect + server.respond(request))

    server = FakeServer([video], script=[with_redirect])
    assert run(server, make_source(video), video, monkeypatch) == video.data
    urls = [url for url, _ in server.calls]
    assert urls[0] == URL
    assert set(urls[1:]) == {new_url}


def test_backoff_is_waited_out(video, monkeypatch, no_sleep):
    def slow(server, request):
        return FakeResponse(
            policy(backoff=2500) + server.respond(request, with_policy=False)
        )

    server = FakeServer([video], script=[slow])
    run(server, make_source(video), video, monkeypatch)
    assert no_sleep[0] == 2.5


def test_context_updates_are_sent_back(video, monkeypatch):
    update = part(sabr.PART_CONTEXT_UPDATE, encode_message(
        [(1, 7), (2, 1), (3, b"ctx-value"), (4, 1)]
    ))
    quiet = part(sabr.PART_CONTEXT_UPDATE, encode_message(
        [(1, 8), (2, 1), (3, b"later"), (4, 0)]
    ))

    def first(server, request):
        return FakeResponse(update + quiet + server.respond(request))

    server = FakeServer([video], script=[first])
    run(server, make_source(video), video, monkeypatch)
    second = decode_message(server.calls[1][1][19][0])
    # one is sent, the other only announced as held back
    assert [decode_message(raw) for raw in second[5]] == [
        {1: [7], 2: [b"ctx-value"]}
    ]
    assert second[6] == [8]


def test_stall_is_reported(video, monkeypatch, no_sleep):
    server = FakeServer([video], script=[None] * 1)
    server.per_response = 0  # only policy, never media
    monkeypatch.setattr(sabr, "_open", server)
    with pytest.raises(exceptions.SABRStalled):
        list(sabr.download(make_source(video), video.id))
    assert len(server.calls) == 4  # the init segment, then three empty ones


def test_stall_while_protection_is_pending_means_attestation(
    video, monkeypatch, no_sleep
):
    pending = part(sabr.PART_PROTECTION_STATUS, encode_message([(1, 2)]))

    def with_media(server, request):
        return FakeResponse(server.respond(request) + pending)

    def quiet(server, request):
        return FakeResponse(policy() + pending)

    # media flows for a while as pending, then the server goes quiet
    monkeypatch.setattr(sabr, "_open", FakeServer(
        [video], per_response=1, script=[with_media] * 2 + [quiet] * 3
    ))
    download = SabrDownload(make_source(video), video.id)
    downloaded = []
    with pytest.raises(exceptions.SABRAttestationRequired):
        for chunk in download:
            downloaded.append(chunk)
    assert download.protection_status == 2
    assert 0 < sum(map(len, downloaded)) < len(video.data)


def test_denied_protection_is_reported(video, monkeypatch):
    denied = part(sabr.PART_PROTECTION_STATUS, encode_message([(1, 3)]))

    def hook(server, request):
        return FakeResponse(denied + server.respond(request))

    monkeypatch.setattr(sabr, "_open", FakeServer([video], script=[hook]))
    with pytest.raises(exceptions.SABRAttestationRequired):
        list(sabr.download(make_source(video), video.id))


def test_fatal_server_error(video, monkeypatch):
    monkeypatch.setattr(sabr, "_open", FakeServer(
        [video], script=[lambda s, r: FakeResponse(
            error("sabr.malformed_config", 2)
        )]
    ))
    with pytest.raises(exceptions.SABRServerError) as caught:
        list(sabr.download(make_source(video), video.id))
    assert caught.value.error_type == "sabr.malformed_config"
    assert caught.value.action == 2


def test_mild_server_error_is_retried(video, monkeypatch, no_sleep):
    server = FakeServer([video], script=[lambda s, r: FakeResponse(
        error("sabr.something", 1)
    )])
    assert run(server, make_source(video), video, monkeypatch) == video.data


def test_audio_is_sent_after_all_if_it_cannot_be_left_out(
    video, audio, monkeypatch
):
    server = FakeServer([video, audio], script=[lambda s, r: FakeResponse(
        error("sabr.no_audio_selected", 2)
    )])
    data = run(server, make_source(video, audio), video, monkeypatch)
    assert data == video.data
    assert 3 in server.calls[0][1]
    assert 3 not in server.calls[1][1]


def reload_part(token):
    return part(sabr.PART_RELOAD, encode_message([(1, [(1, token)])]))


def test_reload_request_updates_the_source_and_goes_on(video, monkeypatch):
    new_url = "https://rr3.example.invalid/videoplayback?expire=2000000000"
    tokens = []

    def reload(token):
        tokens.append(token)
        source.url = new_url

    server = FakeServer([video], script=[
        lambda s, r: FakeResponse(reload_part("reload-token")),
    ])
    source = make_source(video, reload=reload)
    assert run(server, source, video, monkeypatch) == video.data
    assert tokens == ["reload-token"]
    assert [url for url, _ in server.calls][1:] == [new_url] * (
        len(server.calls) - 1
    )


def test_reload_without_a_way_to_reload_raises(video, monkeypatch):
    monkeypatch.setattr(sabr, "_open", FakeServer(
        [video], script=[lambda s, r: FakeResponse(reload_part("tok"))]
    ))
    with pytest.raises(exceptions.SABRReloadRequired) as caught:
        list(sabr.download(make_source(video), video.id))
    assert caught.value.token == b"tok"


def test_reload_loop_is_bounded(video, monkeypatch):
    server = FakeServer([video], script=[
        lambda s, r: FakeResponse(reload_part("tok")),
    ] * 10)
    monkeypatch.setattr(sabr, "_open", server)
    source = make_source(video, reload=lambda token: None)
    with pytest.raises(exceptions.SABRReloadRequired):
        list(sabr.download(source, video.id))
    assert len(server.calls) == sabr.MAX_RELOADS + 1


def test_server_errors_are_retried_up_to_max_retries(
    video, monkeypatch, no_sleep
):
    def fail(server, request):
        raise HTTPError(URL, 503, "unavailable", {}, None)

    server = FakeServer([video], script=[fail, fail])
    assert run(
        server, make_source(video), video, monkeypatch, max_retries=2
    ) == video.data
    assert len(no_sleep) == 2


def test_errors_beyond_max_retries_are_raised(video, monkeypatch, no_sleep):
    def fail(server, request):
        raise HTTPError(URL, 503, "unavailable", {}, None)

    monkeypatch.setattr(sabr, "_open", FakeServer([video], script=[fail, fail]))
    with pytest.raises(exceptions.SABRError):
        list(sabr.download(make_source(video), video.id, max_retries=1))


def test_client_errors_are_not_retried(video, monkeypatch, no_sleep):
    def forbidden(server, request):
        raise HTTPError(URL, 403, "forbidden", {}, None)

    server = FakeServer([video], script=[forbidden])
    monkeypatch.setattr(sabr, "_open", server)
    with pytest.raises(exceptions.SABRHTTPError) as caught:
        list(sabr.download(make_source(video), video.id, max_retries=5))
    assert caught.value.status == 403
    assert len(server.calls) == 1


def test_a_response_cut_off_mid_part_is_asked_for_again(
    video, monkeypatch, no_sleep
):
    def cut(server, request):
        body = server.respond(request)
        return FakeResponse(body[:len(body) - 30])

    server = FakeServer([video], script=[cut])
    data = run(server, make_source(video), video, monkeypatch, max_retries=1)
    assert data == video.data


def test_cut_off_response_without_retries_fails(video, monkeypatch):
    def cut(server, request):
        body = server.respond(request)
        return FakeResponse(body[:len(body) - 30])

    monkeypatch.setattr(sabr, "_open", FakeServer([video], script=[cut]))
    with pytest.raises(exceptions.SABRError):
        list(sabr.download(make_source(video), video.id))


def test_short_segment_is_not_taken_for_buffered(video, monkeypatch):
    def short(server, request):
        # segment 1 arrives with 20 bytes, though its header says 100
        body = policy() + video.segment(0, 0)
        body += media_header(5, 137, 10, 100, 1, 0, 10000)
        body += part(sabr.PART_MEDIA, bytes([5]) + video.data[10:30])
        body += part(sabr.PART_MEDIA_END, bytes([5]))
        return FakeResponse(body)

    server = FakeServer([video], script=[short])
    assert run(server, make_source(video), video, monkeypatch) == video.data
    # the next request still asks for segment 1
    claim = server.calls[1][1].get(3, [])
    assert not [c for c in claim if decode_message(c)[5][0] >= 1]


def test_extra_bytes_are_an_error(video, monkeypatch):
    shrunk = SabrSource(
        URL, CONFIG, (SabrFormat(video.id, "video", 500, 100000),),
    )
    monkeypatch.setattr(sabr, "_open", FakeServer([video], per_response=20))
    with pytest.raises(exceptions.SABRError, match="expected 500"):
        list(sabr.download(shrunk, video.id))


def test_unknown_format_is_refused(video):
    with pytest.raises(exceptions.SABRError):
        SabrDownload(make_source(video), FormatId(999, LMT))


# Source from a player response


def player_response(**streaming):
    formats = [
        {"itag": 140, "mimeType": 'audio/mp4; codecs="mp4a.40.2"',
         "lastModified": str(LMT), "contentLength": "410",
         "approxDurationMs": "100000", "bitrate": 130000},
        {"itag": 251, "mimeType": 'audio/webm; codecs="opus"',
         "lastModified": str(LMT), "contentLength": "300",
         "approxDurationMs": "100000", "bitrate": 130000,
         "xtags": "CgcKBWFjb250EghvcmlnaW5hbA"},
        {"itag": 137, "mimeType": 'video/mp4; codecs="avc1.640028"',
         "lastModified": str(LMT), "contentLength": "1010",
         "approxDurationMs": "100000", "bitrate": 4000000, "fps": 25,
         "width": 1920, "height": 1080},
    ]
    return {
        "playabilityStatus": {"status": "OK"},
        "videoDetails": {
            "videoId": "aaaaaaaaaaa", "title": "A title", "lengthSeconds": "100",
        },
        "streamingData": {
            "adaptiveFormats": formats,
            "serverAbrStreamingUrl": URL, **streaming,
        },
        "playerConfig": {"mediaCommonConfig": {"mediaUstreamerRequestConfig": {
            "videoPlaybackUstreamerConfig": "dXN0cmVhbWVyLWNvbmZpZw",
        }}},
    }


def test_source_from_player_response():
    source = SabrSource.from_player_response(
        player_response(), InnerTube(client="IOS"), po_token="AQID"
    )
    assert source.url == URL
    assert source.ustreamer_config == b"ustreamer-config"
    assert source.po_token == b"\x01\x02\x03"
    assert source.expire == 2000000000
    assert source.client_info["clientName"] == 5
    assert source.client_info["osName"] == "iPhone"
    assert source.user_agent.startswith("com.google.ios.youtube/")
    assert [(f.id.itag, f.kind) for f in source.formats] == [
        (140, "audio"), (251, "audio"), (137, "video"),
    ]
    assert source.find(FormatId(251, 0, "CgcKBWFjb250EghvcmlnaW5hbA")).kind == "audio"
    assert source.find(FormatId(251)) is None  # no such track without xtags
    assert source.formats[2].content_length == 1010
    assert source.formats[2].duration_ms == 100000


@pytest.mark.parametrize("mutate", [
    lambda r: r["streamingData"].pop("serverAbrStreamingUrl"),
    lambda r: r["playerConfig"]["mediaCommonConfig"].pop(
        "mediaUstreamerRequestConfig"
    ),
    lambda r: r.pop("streamingData"),
])
def test_no_source_without_url_or_config(mutate):
    response = player_response()
    mutate(response)
    assert SabrSource.from_player_response(response) is None


def test_video_download_leaves_out_the_default_audio_track(video, monkeypatch):
    source = SabrSource.from_player_response(player_response())
    download = SabrDownload(source, FormatId(137, LMT))
    assert download.other.id == FormatId(140, LMT)  # not the xtags track


# Streams


def sabr_stream(track, source, **extra):
    fmt = {
        "itag": track.itag, "lastModified": str(LMT),
        "mimeType": 'video/mp4; codecs="avc1.640028"' if track.kind == "video"
        else 'audio/mp4; codecs="mp4a.40.2"',
        "contentLength": str(len(track.data)), "is_otf": False,
        "bitrate": 100000, "fps": 25, "sabr": source, **extra,
    }
    monostate = Monostate(on_progress=None, on_complete=None)
    monostate.title = "A title"
    monostate.duration = 100
    return Stream(fmt, monostate)


@pytest.fixture
def served(video, audio, monkeypatch):
    monkeypatch.setattr(sabr, "_open", FakeServer([video, audio]))
    return make_source(video, audio)


def test_stream_without_url_is_flagged_sabr(video, served):
    stream = sabr_stream(video, served)
    assert stream.is_sabr
    assert stream.url is None
    assert stream.filesize == 1010
    assert stream.expiration.year == 2033
    plain = Stream(
        {"itag": 137, "url": "https://x/?expire=1", "is_otf": False,
         "mimeType": 'video/mp4; codecs="avc1.640028"'},
        Monostate(None, None),
    )
    assert not plain.is_sabr


def test_stream_download_reports_progress_and_completion(
    video, served, tmp_path
):
    stream = sabr_stream(video, served)
    progress, completed = [], []
    stream._monostate.on_progress = lambda s, chunk, left: progress.append(
        (len(chunk), left)
    )
    stream._monostate.on_complete = lambda s, path: completed.append(path)
    path = stream.download(output_path=str(tmp_path), filename="v")
    assert Path(path).read_bytes() == video.data
    assert progress[-1][1] == 0
    assert sum(size for size, _ in progress) == len(video.data)
    assert completed == [path]


def test_stream_download_is_atomic(video, audio, served, tmp_path, monkeypatch):
    stream = sabr_stream(audio, served)
    path = stream.download(output_path=str(tmp_path), filename="a", atomic=True)
    assert Path(path).read_bytes() == audio.data
    assert os.listdir(tmp_path) == ["a"]


def test_failed_atomic_download_leaves_nothing(
    video, served, tmp_path, monkeypatch
):
    def forbidden(server, request):
        raise HTTPError(URL, 403, "forbidden", {}, None)

    monkeypatch.setattr(sabr, "_open", FakeServer(
        [video], script=[None, forbidden]
    ))
    stream = sabr_stream(video, served)
    completed = []
    stream._monostate.on_complete = lambda s, p: completed.append(p)
    with pytest.raises(exceptions.SABRHTTPError):
        stream.download(output_path=str(tmp_path), filename="v", atomic=True)
    assert os.listdir(tmp_path) == []
    assert completed == []


def test_stream_download_skips_a_complete_existing_file(
    video, served, tmp_path
):
    stream = sabr_stream(video, served)
    (tmp_path / "v").write_bytes(video.data)
    completed = []
    stream._monostate.on_complete = lambda s, p: completed.append(p)
    stream.download(output_path=str(tmp_path), filename="v")
    assert completed == [str(tmp_path / "v")]


def test_stream_to_buffer(audio, served):
    stream = sabr_stream(audio, served)
    completed = []
    stream._monostate.on_complete = lambda s, p: completed.append(p)
    buffer = io.BytesIO()
    stream.stream_to_buffer(buffer)
    assert buffer.getvalue() == audio.data
    assert completed == [None]


def test_merged_stream_downloads_both_sabr_parts(
    video, audio, served, tmp_path, monkeypatch
):
    seen = {}

    def fake_ffmpeg(command, **kwargs):
        # both parts are complete files by the time ffmpeg runs
        seen["video"] = Path(command[command.index("-i") + 1]).read_bytes()
        seen["audio"] = Path(command[command.index("-i", 5) + 1]).read_bytes()
        Path(command[-1]).write_bytes(b"merged")
        return type("Done", (), {"returncode": 0, "stderr": ""})()

    monkeypatch.setattr("pytube.merged_stream.subprocess.run", fake_ffmpeg)
    monkeypatch.setattr(
        "pytube.merged_stream.ffmpeg_path", lambda: "/usr/bin/ffmpeg"
    )
    merged = MergedStream(sabr_stream(video, served), sabr_stream(audio, served))
    completed = []
    merged.video_stream._monostate.on_complete = lambda s, p: completed.append(p)
    path = merged.download(output_path=str(tmp_path), filename="m")
    assert seen == {"video": video.data, "audio": audio.data}
    assert Path(path).read_bytes() == b"merged"
    assert completed == [path]  # the parts don't report completion


# YouTube


def make_youtube(response, client="IOS"):
    yt = YouTube("https://www.youtube.com/watch?v=aaaaaaaaaaa")
    yt._vid_info = response
    yt._vid_info_client = client
    return yt


def test_url_less_formats_become_sabr_streams():
    yt = make_youtube(player_response())
    streams = yt.streams
    assert len(streams) == 3
    assert all(s.is_sabr for s in streams)
    audio = streams.get_by_itag(140)
    assert audio.filesize == 410
    assert audio._sabr.client_info["clientName"] == 5
    assert audio._sabr is streams.get_by_itag(137)._sabr
    # the player response itself stays plain json data
    assert not any("sabr" in f for f in yt.vid_info["streamingData"]["adaptiveFormats"])


def test_url_less_formats_are_skipped_without_sabr():
    response = player_response()
    del response["streamingData"]["serverAbrStreamingUrl"]
    assert len(make_youtube(response).streams) == 0


def test_formats_with_urls_are_not_sabr_streams():
    response = player_response()
    for fmt in response["streamingData"]["adaptiveFormats"]:
        fmt["url"] = "https://rr1.example.invalid/videoplayback?expire=1"
    streams = make_youtube(response).streams
    assert len(streams) == 3
    assert not any(s.is_sabr for s in streams)


def test_reload_fetches_a_fresh_player_response(monkeypatch):
    yt = make_youtube(player_response())
    yt._visitor_data = "visitor"
    stream = yt.streams.get_by_itag(140)
    fresh = player_response()
    fresh["streamingData"]["serverAbrStreamingUrl"] = (
        "https://rr9.example.invalid/videoplayback?expire=2000000001"
    )
    calls = []

    def player(self, video_id, reload_token=None):
        calls.append((self.client_name, video_id, reload_token))
        return fresh

    monkeypatch.setattr(InnerTube, "player", player)
    stream._sabr.reload("the-token")
    assert calls == [("IOS", "aaaaaaaaaaa", "the-token")]
    # every stream shares the updated source
    assert yt.streams.get_by_itag(137)._sabr.url == fresh[
        "streamingData"
    ]["serverAbrStreamingUrl"]
    assert stream.expiration.year == 2033


def test_reload_request_body_has_the_token(monkeypatch):
    sent = []
    monkeypatch.setattr(
        InnerTube, "_call_api", lambda self, endpoint, query, data: sent.append(data)
    )
    InnerTube(client="IOS").player("aaaaaaaaaaa", reload_token="tok")
    assert sent[0]["playbackContext"] == {
        "reloadPlaybackContext": {"reloadPlaybackParams": {"token": "tok"}}
    }
    sent.clear()
    InnerTube(client="IOS").player("aaaaaaaaaaa")
    assert "playbackContext" not in sent[0]


# Malformed input, reloads and unknown sizes


def test_encode_message_rejects_negative_numbers():
    with pytest.raises(ValueError, match="non-negative"):
        encode_message([(1, -1)])


@pytest.mark.parametrize("bad_part", [
    part(sabr.PART_CONTEXT_POLICY, b"\x0a\x01\x80"),  # packed int cut short
    part(sabr.PART_SABR_REDIRECT, encode_message([(1, 5)])),  # url as a number
    part(sabr.PART_NEXT_REQUEST_POLICY, encode_message([(4, "soon")])),
    part(sabr.PART_RELOAD, encode_message([(1, [(1, 5)])])),
])
def test_unexpected_field_raises_sabr_error(video, monkeypatch, bad_part):
    server = FakeServer([video], script=[lambda s, r: FakeResponse(bad_part)])
    with pytest.raises(exceptions.SABRError, match="Malformed SABR response"):
        run(server, make_source(video), video, monkeypatch)


def test_redirect_must_be_https(video, monkeypatch):
    redirect = part(sabr.PART_SABR_REDIRECT, encode_message(
        [(1, "http://rr2.example.invalid/videoplayback")]
    ))
    server = FakeServer([video], script=[lambda s, r: FakeResponse(redirect)])
    with pytest.raises(exceptions.SABRError, match="https"):
        run(server, make_source(video), video, monkeypatch)
    assert len(server.calls) == 1


@pytest.mark.parametrize("failure, expected", [
    (HTTPError(URL, 404, "gone", {}, None), exceptions.SABRHTTPError),
    (URLError("offline"), exceptions.SABRError),
    (ValueError("not json"), exceptions.SABRError),
    (AttributeError("null has no get"), exceptions.SABRError),
])
def test_failed_reload_raises_sabr_error(video, monkeypatch, failure, expected):
    def reload(token):
        raise failure

    server = FakeServer([video], script=[
        lambda s, r: FakeResponse(reload_part("tok")),
    ])
    with pytest.raises(expected):
        run(server, make_source(video, reload=reload), video, monkeypatch)


def test_reload_gets_the_download_timeout(video, monkeypatch):
    seen = []
    server = FakeServer([video], script=[
        lambda s, r: FakeResponse(reload_part("tok")),
    ])
    source = make_source(video, reload=lambda t: seen.append(source.timeout))
    run(server, source, video, monkeypatch, timeout=3)
    assert seen == [3]


def test_reload_passes_the_timeout_to_the_player_request(monkeypatch):
    yt = make_youtube(player_response())
    yt._visitor_data = "visitor"
    source = yt.streams.get_by_itag(140)._sabr
    source.timeout = 3
    timeouts = []

    def call_api(self, endpoint, query, data, timeout=None):
        timeouts.append(timeout)
        return player_response()

    monkeypatch.setattr(InnerTube, "_call_api", call_api)
    source.reload("the-token")
    assert timeouts == [3]


def test_reload_of_a_shared_source_leaves_other_downloads_their_config(video):
    source = make_source(video)
    download = SabrDownload(source, video.id)
    source.ustreamer_config = b"reloaded-config"
    assert decode_message(download._build_request())[5] == [CONFIG]


def test_sabr_iter_chunks_keeps_to_the_chunk_size(video, monkeypatch):
    stream = make_youtube(player_response()).streams.get_by_itag(137)
    monkeypatch.setattr(
        sabr, "download", lambda *args, **kwargs: iter([video.data[:10]])
    )
    assert [len(c) for c in stream.iter_chunks(chunk_size=3)] == [3, 3, 3, 1]


def test_unknown_sabr_size_is_not_taken_for_an_empty_file(tmp_path):
    response = player_response()
    for fmt in response["streamingData"]["adaptiveFormats"]:
        del fmt["contentLength"]
    stream = make_youtube(response).streams.get_by_itag(140)
    empty = tmp_path / "empty.mp4"
    empty.write_bytes(b"")
    assert not stream.exists_at_path(str(empty))


def test_reload_prepares_the_url_of_a_client_that_needs_the_js_player(monkeypatch):
    monkeypatch.setattr(YouTube, "js", "player")
    monkeypatch.setattr(YouTube, "js_url", "player.js")
    monkeypatch.setattr(YouTube, "signature_timestamp", 20000)
    monkeypatch.setattr(
        "pytube.extract.apply_n_to_url", lambda url, js, js_url: url + "&n=done"
    )
    sent = []

    def call_api(self, endpoint, query, data, timeout=None):
        sent.append(data)
        return player_response()

    monkeypatch.setattr(InnerTube, "_call_api", call_api)
    yt = make_youtube(player_response(), client="WEB")
    yt._visitor_data = "visitor"
    source = yt._sabr_source()
    source.url = "stale"
    source.reload("the-token")
    assert source.url.endswith("&n=done")
    assert sent[0]["playbackContext"]["contentPlaybackContext"][
        "signatureTimestamp"] == 20000
    assert sent[0]["playbackContext"]["reloadPlaybackContext"]


def test_progress_bar_is_skipped_for_a_stream_of_unknown_size():
    response = player_response()
    for fmt in response["streamingData"]["adaptiveFormats"]:
        del fmt["contentLength"]
    stream = make_youtube(response).streams.get_by_itag(140)
    cli.on_progress(stream, b"abc", -3)  # raised ZeroDivisionError


def test_reload_does_not_sign_in_again(monkeypatch):
    tokens = []

    def call_api(self, endpoint, query, data, timeout=None):
        if not self.access_token:  # where the user would be asked
            self.access_token, self.refresh_token, self.expires = "a", "r", 2e9
            tokens.append("asked")
        return player_response()

    monkeypatch.setattr(InnerTube, "_call_api", call_api)
    yt = YouTube(
        "https://www.youtube.com/watch?v=aaaaaaaaaaa",
        client="IOS", use_oauth=True, allow_oauth_cache=False,
    )
    yt._visitor_data = "visitor"
    source = yt.streams.get_by_itag(140)._sabr
    source.reload("one")
    source.reload("two")
    assert tokens == ["asked"]


def test_reload_takes_the_companion_audio_of_the_new_response(video, audio):
    source = make_source(video, audio, reload=lambda token: None)
    download = SabrDownload(source, video.id)
    newer = SabrFormat(FormatId(140, LMT + 1), "audio", 410, 100000)
    source.formats = (video.format(), newer)
    download._reload(b"token")
    assert download.other == newer


def test_download_line_says_unknown_for_a_merge_with_an_unsized_part(capsys):
    response = player_response()
    del response["streamingData"]["adaptiveFormats"][-1]["contentLength"]
    streams = make_youtube(response).streams
    merged = MergedStream(streams.get_by_itag(137), streams.get_by_itag(140))
    with mock.patch.object(MergedStream, "exists_at_path", return_value=True):
        cli._download(merged)
    assert "unknown size" in capsys.readouterr().out


def unsized_stream():
    response = player_response()
    for fmt in response["streamingData"]["adaptiveFormats"]:
        del fmt["contentLength"]
    return make_youtube(response).streams.get_by_itag(140)


def test_a_cut_off_download_of_unknown_size_leaves_the_old_file(
    tmp_path, monkeypatch
):
    def cut_off(*args, **kwargs):
        yield b"part"
        # Nothing new may be at the destination while the download runs.
        assert target.read_bytes() == b"old copy"
        raise exceptions.SABRStalled(5)

    monkeypatch.setattr(sabr, "download", cut_off)
    target = tmp_path / "a.mp4"
    target.write_bytes(b"old copy")
    stream = unsized_stream()
    with pytest.raises(exceptions.SABRStalled):
        stream.download(str(tmp_path), "a.mp4")
    assert target.read_bytes() == b"old copy"
    with pytest.raises(exceptions.SABRStalled):
        stream.download(str(tmp_path), "new.mp4")
    assert [p.name for p in tmp_path.iterdir()] == ["a.mp4"]


def test_a_whole_download_of_unknown_size_is_saved(tmp_path, monkeypatch):
    monkeypatch.setattr(sabr, "download", lambda *a, **k: iter([b"ab", b"cd"]))
    saved = unsized_stream().download(str(tmp_path), "a.mp4")
    assert Path(saved).read_bytes() == b"abcd"
    assert [p.name for p in tmp_path.iterdir()] == ["a.mp4"]


def test_a_reload_without_a_size_keeps_the_one_known(video):
    source = make_source(video, reload=lambda token: None)
    download = SabrDownload(source, video.id)
    source.formats = (SabrFormat(video.id, "video", 0, 0),)
    download._reload(b"token")
    assert download.target.content_length == len(video.data)


@pytest.mark.parametrize("lmt, accepted", [(LMT, True), (0, True), (LMT + 1, False)])
def test_end_sequence_of_another_revision_is_ignored(video, lmt, accepted):
    download = SabrDownload(make_source(video), video.id)
    init = encode_message([(2, [(1, video.itag), (2, lmt)]), (4, 3)])
    list(download._handle_part(sabr.PART_FORMAT_INIT, init, {}))
    assert download.end_sequence == (3 if accepted else None)


@pytest.mark.parametrize("sent", [False, True])
def test_attestation_error_says_how_far_it_got(sent):
    error = exceptions.SABRAttestationRequired(
        token_sent=sent, reached_ms=69_891, duration_ms=1_120_000
    )
    assert "after 69 of 1120 seconds" in str(error)
    assert ("did not accept" in str(error)) is sent
    assert ("none was sent" in str(error)) is not sent


def test_a_token_that_is_not_base64_is_left_out(caplog):
    source = SabrSource.from_player_response(player_response(), po_token="abcde")
    assert source.po_token is None
    assert "isn't base64" in caplog.text


@pytest.mark.parametrize("po_token", [None, b"token"])
def test_a_stopped_stream_leaves_no_file(video, monkeypatch, tmp_path, po_token):
    """YouTube's size for it is known, and part of it has already arrived."""
    pending = part(sabr.PART_PROTECTION_STATUS, encode_message([(1, 2)]))

    def with_media(server, request):
        return FakeResponse(server.respond(request) + pending)

    def quiet(server, request):
        return FakeResponse(policy() + pending)

    monkeypatch.setattr(sabr, "_open", FakeServer(
        [video], per_response=1, script=[with_media] * 2 + [quiet] * 5
    ))
    stream = sabr_stream(video, make_source(video, po_token=po_token))
    existing = tmp_path / "video.mp4"
    existing.write_bytes(b"an earlier file")

    with pytest.raises(exceptions.SABRAttestationRequired) as caught:
        stream.download(str(tmp_path), "video.mp4")

    assert caught.value.token_sent is bool(po_token)
    assert caught.value.reached_ms > 0
    assert os.listdir(tmp_path) == ["video.mp4"]
    assert existing.read_bytes() == b"an earlier file"
