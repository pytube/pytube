"""Tests for the Buffer class."""
import io
import sys
from unittest import mock

import pytest

from pytube import Buffer, MergedStream
from tests.stream_factory import make_stream


def test_download_in_buffer_takes_a_stream():
    stream = make_stream(140)
    stream._filesize = 6
    buffer = Buffer()
    with mock.patch('pytube.streams.request.stream', return_value=iter([b'abc', b'def'])):
        buffer.download_in_buffer(stream)
    assert buffer.read() == b'abcdef'
    # Reading leaves it in, and a second download adds to it
    assert buffer.read() == b'abcdef'
    with mock.patch('pytube.streams.request.stream', return_value=iter([b'abc', b'def'])):
        buffer.download_in_buffer(stream)
    assert buffer.read() == b'abcdefabcdef'


def test_download_in_buffer_takes_anything_with_stream_to_buffer():
    merged = mock.Mock(spec=MergedStream)
    merged.stream_to_buffer.side_effect = lambda target: target.write(b'merged')
    buffer = Buffer()
    buffer.download_in_buffer(merged)
    assert buffer.read() == b'merged'
    merged.stream_to_buffer.assert_called_once_with(buffer.buffer)


def test_download_in_buffer_takes_text():
    buffer = Buffer()
    buffer.download_in_buffer('1\n00:00 caf\u00e9')
    assert buffer.read() == '1\n00:00 caf\u00e9'.encode()


@pytest.mark.parametrize('source', [5, None, b'bytes', object()])
def test_download_in_buffer_rejects_anything_else(source):
    buffer = Buffer()
    with pytest.raises(TypeError):
        buffer.download_in_buffer(source)
    assert buffer.read() == b''


def test_clear_empties_the_same_buffer():
    buffer = Buffer()
    held = buffer.buffer
    buffer.download_in_buffer('abc')
    buffer.clear()
    assert buffer.read() == b''
    buffer.download_in_buffer('de')
    assert buffer.read() == b'de'
    assert buffer.buffer is held


def test_redirect_to_stdout_writes_bytes():
    out = io.TextIOWrapper(io.BytesIO(), encoding='utf-8')
    buffer = Buffer()
    buffer.download_in_buffer('data \u00e9')
    with mock.patch.object(sys, 'stdout', out):
        buffer.redirect_to_stdout()
    assert out.buffer.getvalue() == 'data \u00e9'.encode()
    # The buffer still has it
    assert buffer.read() == 'data \u00e9'.encode()
