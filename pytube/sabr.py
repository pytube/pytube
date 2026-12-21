"""Minimal stdlib-only YouTube UMP (Universal Media Protocol) / SABR parser.

Provides varint encoding/decoding and UMP part framing with zero external
dependencies, so pytube can parse SABR responses if YouTube stops returning
direct ``adaptiveFormats`` URLs.
"""
from dataclasses import dataclass
from typing import Dict, Iterator, List, Tuple

# Well-known YouTube UMP part IDs.
PART_MEDIA_HEADER = 20
PART_MEDIA = 21
PART_MEDIA_END = 22
PART_NEXT_REQUEST_POLICY = 35
PART_SABR_REDIRECT = 43
PART_SABR_ERROR = 44


@dataclass(frozen=True)
class UmpPart:
    """Single framed part inside a YouTube UMP response body."""

    part_id: int
    data: bytes


def read_varint(buf: bytes, offset: int = 0) -> Tuple[int, int]:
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


def parse_ump_parts(buf: bytes) -> List[UmpPart]:
    """Parse all :class:`UmpPart` frames from a raw UMP binary buffer."""
    return list(iter_ump_parts(buf))


def has_sabr_url(streaming_data: Dict) -> bool:
    """Return True if ``streamingData`` carries a ``serverAbrStreamingUrl``."""
    return (
        isinstance(streaming_data, dict)
        and isinstance(streaming_data.get("serverAbrStreamingUrl"), str)
        and bool(streaming_data["serverAbrStreamingUrl"])
    )


def is_sabr_only(streaming_data: Dict) -> bool:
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
