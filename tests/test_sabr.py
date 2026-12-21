"""Unit tests for the stdlib UMP/SABR framing parser."""
import pytest

from pytube.sabr import (
    PART_MEDIA,
    PART_MEDIA_END,
    PART_MEDIA_HEADER,
    UmpPart,
    has_sabr_url,
    is_sabr_only,
    parse_ump_parts,
    read_varint,
    write_varint,
)


@pytest.mark.parametrize(
    "value",
    [0, 1, 127, 128, 16383, 16384, 2097151, 2097152, 268435455, 268435456, 0xFFFFFFFF],
)
def test_varint_round_trip(value):
    encoded = write_varint(value)
    decoded, new_offset = read_varint(encoded, 0)
    assert decoded == value
    assert new_offset == len(encoded)


def test_varint_rejects_out_of_range():
    with pytest.raises(ValueError):
        write_varint(-1)
    with pytest.raises(ValueError):
        write_varint(0x1_0000_0000)


def test_read_varint_truncated_raises():
    with pytest.raises(ValueError):
        read_varint(b"")
    with pytest.raises(ValueError):
        read_varint(bytes([0x80]))
    with pytest.raises(ValueError):
        read_varint(bytes([0xF0, 1, 2]))


def test_parse_ump_parts_round_trip():
    def frame(part_id: int, payload: bytes) -> bytes:
        return write_varint(part_id) + write_varint(len(payload)) + payload

    raw = (
        frame(PART_MEDIA_HEADER, b"\x08\x01")
        + frame(PART_MEDIA, b"hello-bytes")
        + frame(PART_MEDIA_END, b"")
    )
    parts = parse_ump_parts(raw)
    assert parts == [
        UmpPart(part_id=PART_MEDIA_HEADER, data=b"\x08\x01"),
        UmpPart(part_id=PART_MEDIA, data=b"hello-bytes"),
        UmpPart(part_id=PART_MEDIA_END, data=b""),
    ]


def test_parse_ump_parts_truncated_payload_raises():
    raw = write_varint(PART_MEDIA) + write_varint(10) + b"short"
    with pytest.raises(ValueError, match="Truncated UMP part"):
        parse_ump_parts(raw)


def test_has_sabr_url_and_is_sabr_only():
    sabr_only = {
        "serverAbrStreamingUrl": "https://rr1.googlevideo.com/videoplayback?sabr=1",
        "adaptiveFormats": [{"itag": 140}],
    }
    assert has_sabr_url(sabr_only) is True
    assert is_sabr_only(sabr_only) is True

    with_direct = {
        "serverAbrStreamingUrl": "https://rr1.googlevideo.com/videoplayback?sabr=1",
        "adaptiveFormats": [{"itag": 140, "url": "https://example.com/a"}],
    }
    assert has_sabr_url(with_direct) is True
    assert is_sabr_only(with_direct) is False

    no_sabr = {"adaptiveFormats": [{"itag": 140, "url": "https://example.com/a"}]}
    assert has_sabr_url(no_sabr) is False
    assert is_sabr_only(no_sabr) is False
    assert has_sabr_url({}) is False
    assert is_sabr_only(None) is False
