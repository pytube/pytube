"""Builds :class:`Stream <pytube.Stream>` objects with the shapes YouTube serves."""
from pytube import Stream
from pytube.monostate import Monostate

# xtags and audioTrack values recorded from a video dubbed into many languages
# (the original English track, a dub) and from a video with DRC audio.
XTAGS_ORIGINAL = 'ChEKBWFjb250EghvcmlnaW5hbAoNCgRsYW5nEgVlbi1VUw'
XTAGS_DUBBED_ES = 'Cg8KBWFjb250EgZkdWJiZWQKCgoEbGFuZxICZXM'
XTAGS_DRC = 'CggKA2RyYxIBMQ'
TRACK_ORIGINAL = {
    'displayName': 'English (US) original', 'id': 'en-US.4', 'audioIsDefault': True,
}
TRACK_ES = {'displayName': 'Spanish', 'id': 'es.3', 'audioIsDefault': False}

_MIME = {
    140: 'audio/mp4; codecs="mp4a.40.2"',
    251: 'audio/webm; codecs="opus"',
    18: 'video/mp4; codecs="avc1.42001E, mp4a.40.2"',
    22: 'video/mp4; codecs="avc1.64001F, mp4a.40.2"',
    134: 'video/mp4; codecs="avc1.4D401E"',
    135: 'video/mp4; codecs="avc1.4D401F"',
    136: 'video/mp4; codecs="avc1.4D401F"',
    247: 'video/webm; codecs="vp9"',
}


def make_stream(itag, monostate=None, po_token=None, **fields) -> Stream:
    """A Stream of the given itag; ``fields`` add to or override its raw data."""
    data = {
        'itag': itag,
        'url': f'https://rr1.example.invalid/videoplayback?itag={itag}&expire=1',
        'mimeType': _MIME[itag],
        'is_otf': False,
        'bitrate': 128000,
        'contentLength': '1000',
    }
    data.update(fields)
    return Stream(
        data,
        monostate or Monostate(on_progress=None, on_complete=None, title='t'),
        po_token=po_token,
    )
