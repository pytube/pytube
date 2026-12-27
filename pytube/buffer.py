"""An in-memory buffer for downloads that are piped instead of saved."""
import io
import sys


class Buffer:
    """Collects what a stream (or a text) writes, to read or pipe it on.

    **Example**::

        buffer = Buffer()
        buffer.download_in_buffer(yt.streams.get_audio_only())
        buffer.redirect_to_stdout()  # python script.py | ffplay -i -
    """

    def __init__(self):
        self.buffer = io.BytesIO()

    def download_in_buffer(self, source) -> None:
        """Add the contents of a stream, or a text, to the buffer.

        :param source:
            An object with a ``stream_to_buffer`` method, such as a
            :class:`Stream <pytube.Stream>` or :class:`MergedStream
            <pytube.MergedStream>`, or a ``str``, which is added as UTF-8.
        :raises TypeError:
            If the source is neither.
        """
        if hasattr(source, 'stream_to_buffer'):
            source.stream_to_buffer(self.buffer)
        elif isinstance(source, str):
            self.buffer.write(source.encode('utf-8'))
        else:
            raise TypeError(
                'source must have a stream_to_buffer method or be a str, '
                f'not {type(source).__name__}'
            )

    def redirect_to_stdout(self) -> None:
        """Write the contents of the buffer to the standard output, as bytes."""
        sys.stdout.buffer.write(self.read())
        sys.stdout.buffer.flush()

    def read(self) -> bytes:
        """Return everything in the buffer, which stays in it."""
        return self.buffer.getvalue()

    def clear(self) -> None:
        """Empty the buffer."""
        self.buffer.seek(0)
        self.buffer.truncate()
