"""Unit tests for the :class:`StreamQuery <StreamQuery>` class."""
import pytest

from pytube import MergedStream, Stream, StreamQuery
from tests.stream_factory import (
    TRACK_ES,
    TRACK_ORIGINAL,
    XTAGS_DRC,
    XTAGS_DUBBED_ES,
    XTAGS_ORIGINAL,
    make_stream,
)


@pytest.mark.parametrize(
    ("test_input", "expected"),
    [
        ({"progressive": True}, [17, 18, 22]),
        ({"resolution": "720p"}, [22, 136, 247, 398]),
        ({"res": "720p"}, [22, 136, 247, 398]),
        ({"fps": 24, "resolution": "480p"}, [135, 244, 397]),
        ({"mime_type": "audio/mp4"}, [139, 140]),
        ({"type": "audio"}, [139, 140, 249, 250, 251]),
        ({"subtype": "3gpp"}, [17]),
        ({"abr": "128kbps"}, [140]),
        ({"bitrate": "128kbps"}, [140]),
        ({"audio_codec": "opus"}, [249, 250, 251]),
        ({"video_codec": "vp9"}, [248, 247, 244, 243, 242, 278]),
        ({"only_audio": True}, [139, 140, 249, 250, 251]),
        ({"only_video": True, "video_codec": "avc1.4d4015"}, [133]),
        ({"adaptive": True, "resolution": "1080p"}, [137, 248, 399]),
        ({"custom_filter_functions": [lambda s: s.itag == 18]}, [18]),
    ],
)
def test_filters(test_input, expected, cipher_signature):
    """Ensure filters produce the expected results."""
    result = [s.itag for s in cipher_signature.streams.filter(**test_input)]
    assert result == expected


@pytest.mark.parametrize("test_input", ["first", "last"])
def test_empty(test_input, cipher_signature):
    """Ensure :meth:`~pytube.StreamQuery.last` and
    :meth:`~pytube.StreamQuery.first` return None if the resultset is
    empty.
    """
    query = cipher_signature.streams.filter(video_codec="vp20")
    fn = getattr(query, test_input)
    assert fn() is None


def test_get_last(cipher_signature):
    """Ensure :meth:`~pytube.StreamQuery.last` returns the expected
    :class:`Stream <Stream>`.
    """
    assert cipher_signature.streams[-1].itag == 251


def test_get_first(cipher_signature):
    """Ensure :meth:`~pytube.StreamQuery.first` returns the expected
    :class:`Stream <Stream>`.
    """
    assert cipher_signature.streams.first().itag == cipher_signature.streams[0].itag


def test_order_by(cipher_signature):
    """Ensure :meth:`~pytube.StreamQuery.order_by` sorts the list of
    :class:`Stream <Stream>` instances in the expected order.
    """
    itags = [
        s.itag
        for s in cipher_signature.streams.filter(type="audio").order_by("itag")
    ]
    expected_itags = [
        s.itag
        for s in cipher_signature.streams.filter(type="audio")
    ]
    expected_itags.sort()

    assert itags == expected_itags


def test_order_by_descending(cipher_signature):
    """Ensure :meth:`~pytube.StreamQuery.desc` sorts the list of
    :class:`Stream <Stream>` instances in the reverse order.
    """
    # numerical values
    itags = [
        s.itag
        for s in cipher_signature.streams.filter(type="audio")
        .order_by("itag")
        .desc()
    ]
    expected_itags = [
        s.itag
        for s in cipher_signature.streams.filter(type="audio")
    ]
    expected_itags.sort(reverse=True)
    assert itags == expected_itags


def test_order_by_non_numerical(cipher_signature):
    mime_types = [
        s.mime_type
        for s in cipher_signature.streams.filter(res="360p")
        .order_by("mime_type")
        .desc()
    ]
    assert mime_types == ["video/webm", "video/mp4", "video/mp4", "video/mp4"]


def test_order_by_ascending(cipher_signature):
    """Ensure :meth:`~pytube.StreamQuery.desc` sorts the list of
    :class:`Stream <Stream>` instances in ascending order.
    """
    # numerical values
    itags = [
        s.itag
        for s in cipher_signature.streams.filter(type="audio")
        .order_by("itag")
        .asc()
    ]
    expected_itags = [
        s.itag
        for s in cipher_signature.streams.filter(type="audio")
    ]
    assert itags == expected_itags


def test_order_by_non_numerical_ascending(cipher_signature):
    mime_types = [
        s.mime_type
        for s in cipher_signature.streams.filter(res="360p")
        .order_by("mime_type")
        .asc()
    ]
    assert mime_types == ["video/mp4", "video/mp4", "video/mp4", "video/webm"]


def test_order_by_with_none_values(cipher_signature):
    abrs = [s.abr for s in cipher_signature.streams.order_by("abr").asc()]
    assert abrs == [
        "24kbps",
        "48kbps",
        "50kbps",
        "70kbps",
        "96kbps",
        "128kbps",
        "160kbps",
        "192kbps"
    ]


def test_get_by_itag(cipher_signature):
    """Ensure :meth:`~pytube.StreamQuery.get_by_itag` returns the expected
    :class:`Stream <Stream>`.
    """
    assert cipher_signature.streams.get_by_itag(18).itag == 18


def test_get_by_non_existent_itag(cipher_signature):
    assert not cipher_signature.streams.get_by_itag(22983)


def test_get_by_resolution(cipher_signature):
    assert cipher_signature.streams.get_by_resolution("360p").itag == 18


def test_get_lowest_resolution(cipher_signature):
    assert cipher_signature.streams.get_lowest_resolution().itag == 18


def test_get_highest_resolution(cipher_signature):
    assert cipher_signature.streams.get_highest_resolution().itag == 22


def test_filter_is_dash(cipher_signature):
    streams = cipher_signature.streams.filter(is_dash=False)
    itags = [s.itag for s in streams]
    assert itags == [17, 18, 22]


def test_get_audio_only(cipher_signature):
    assert cipher_signature.streams.get_audio_only().itag == 140


def test_get_audio_only_with_subtype(cipher_signature):
    assert cipher_signature.streams.get_audio_only(subtype="webm").itag == 251


def test_sequence(cipher_signature):
    assert len(cipher_signature.streams) == 26
    assert cipher_signature.streams[0] is not None


def test_otf(cipher_signature):
    non_otf = cipher_signature.streams.otf()
    assert len(non_otf) == 26

    otf = cipher_signature.streams.otf(True)
    assert len(otf) == 0


def test_repr(cipher_signature):
    assert repr(
        cipher_signature.streams.filter(
            progressive=True, subtype="mp4", resolution="360p"
        )
    ) == (
        '[<Stream: itag="18" mime_type="video/mp4" '
        'res="360p" fps="24fps" vcodec="avc1.42001E" '
        'acodec="mp4a.40.2" progressive="True" type="video">]'
    )


# DRC, dubbed audio tracks, progressive= and mime_type=


def _dubbed_streams():
    """18, video-only 134/136/247, and audio 140 in each track, DRC last."""
    original = dict(xtags=XTAGS_ORIGINAL, audioTrack=TRACK_ORIGINAL)
    dub = dict(xtags=XTAGS_DUBBED_ES, audioTrack=TRACK_ES)
    return [
        make_stream(18, fps=30),
        make_stream(134, fps=30),
        make_stream(136, fps=30),
        make_stream(247, fps=30),
        make_stream(140, **original),
        make_stream(140, **dub),  # after the original, so the last would win
        make_stream(140, xtags=XTAGS_DRC, isDrc=True),
    ]


@pytest.fixture
def dubbed():
    return StreamQuery(_dubbed_streams())


def test_filter_is_drc(dubbed):
    assert [s.itag for s in dubbed.filter(is_drc=True)] == [140]
    assert len(dubbed.filter(is_drc=False)) == len(dubbed) - 1
    assert len(dubbed.filter(is_drc=None)) == len(dubbed)


@pytest.mark.parametrize('name', ['Spanish', 'spanish'])
def test_filter_audio_track_name(dubbed, name):
    found = dubbed.filter(audio_track_name=name)
    assert [s.audio_track_name for s in found] == ['Spanish']


def test_filter_audio_track_name_either_form(dubbed):
    for name in ('English', 'English (US) original'):
        found = dubbed.filter(audio_track_name=name)
        assert [s.audio_track_name_regionalized for s in found] == ['English (US) original']
    assert len(dubbed.filter(audio_track_name='German')) == 0


def test_get_by_itag_keeps_the_original_non_drc_stream(dubbed):
    assert dubbed.get_by_itag(140).audio_track_name == 'English'
    assert dubbed.get_by_itag(140).is_default_audio_track
    drc_last = StreamQuery([
        make_stream(140, xtags=XTAGS_DRC, isDrc=True), make_stream(140),
    ])
    assert not drc_last.get_by_itag(140).is_drc
    drc_first = StreamQuery([
        make_stream(140), make_stream(140, xtags=XTAGS_DRC, isDrc=True),
    ])
    assert not drc_first.get_by_itag(140).is_drc


def test_get_by_itag_last_still_wins_between_equal_streams():
    first, second = make_stream(140), make_stream(140)
    assert StreamQuery([first, second]).get_by_itag(140) is second


def test_get_audio_only_prefers_the_original_track_without_drc(dubbed):
    audio = dubbed.get_audio_only()
    assert audio.audio_track_name == 'English'
    assert not audio.is_drc
    # Whatever the order the streams came in
    reversed_audio = StreamQuery(_dubbed_streams()[::-1]).get_audio_only()
    assert reversed_audio.audio_track_name == 'English'
    assert not reversed_audio.is_drc


def test_get_default_audio_track_drops_dubbed_audio(dubbed):
    default = dubbed.get_default_audio_track()
    assert [s.itag for s in default] == [18, 134, 136, 247, 140, 140]
    assert all(s.audio_track_name != 'Spanish' for s in default)
    # Streams without track information stay, DRC included.
    assert any(s.is_drc for s in default)


def test_get_extra_audio_track(dubbed):
    extra = dubbed.get_extra_audio_track()
    assert [s.audio_track_name for s in extra] == ['Spanish']
    assert dubbed.get_extra_audio_track_by_name('Spanish').first().itag == 140
    assert dubbed.get_extra_audio_track_by_name('spanish') is not None
    assert dubbed.get_extra_audio_track_by_name('English') is None  # the default
    assert dubbed.get_extra_audio_track_by_name('German') is None


def test_no_extra_audio_track_without_dubs():
    query = StreamQuery([make_stream(18), make_stream(140)])
    assert query.get_extra_audio_track() is None
    assert query.get_extra_audio_track_by_name('Spanish') is None
    assert list(query.get_default_audio_track()) == list(query)


def test_default_audio_track_falls_back_to_audio_is_default():
    # No track says "original": YouTube's own default marker decides.
    first = make_stream(
        140, audioTrack={'displayName': 'Deutsch', 'id': 'de.3', 'audioIsDefault': True}
    )
    second = make_stream(
        140, audioTrack={'displayName': 'Spanish', 'id': 'es.3', 'audioIsDefault': False}
    )
    query = StreamQuery([first, second])
    assert list(query.get_default_audio_track()) == [first]
    assert list(query.get_extra_audio_track()) == [second]


def test_a_dub_that_says_so_is_extra_even_when_the_viewer_default():
    # With the original filtered out, audioIsDefault alone would say default.
    dub = make_stream(
        140, xtags=XTAGS_DUBBED_ES, audioTrack={**TRACK_ES, 'audioIsDefault': True}
    )
    query = StreamQuery([dub])
    assert list(query.get_extra_audio_track()) == [dub]
    assert list(query.get_default_audio_track()) == []


def test_progressive_false_gives_the_video_only_stream(dubbed):
    for method, args in (
        (dubbed.get_highest_resolution, ()),
        (dubbed.get_lowest_resolution, ()),
        (dubbed.get_by_resolution, ('720p',)),
    ):
        default = method(*args)
        video_only = method(*args, progressive=False)
        # Default as before: merged with audio, or the progressive stream
        assert isinstance(default, (MergedStream, Stream))
        assert isinstance(video_only, Stream)
        assert video_only.is_adaptive and video_only.includes_video_track
        assert not video_only.includes_audio_track
    assert dubbed.get_highest_resolution(progressive=False).itag == 136
    assert dubbed.get_lowest_resolution(progressive=False).itag == 134
    assert dubbed.get_by_resolution('720p', progressive=False).itag == 136
    assert dubbed.get_by_resolution('4320p', progressive=False) is None


def test_progressive_true_is_the_default(dubbed):
    # Same as before: a progressive stream is returned when there is one
    assert dubbed.get_highest_resolution(progressive=True).itag == 18
    assert dubbed.get_highest_resolution().itag == 18
    adaptive = StreamQuery([s for s in dubbed if not s.is_progressive])
    merged = adaptive.get_highest_resolution(progressive=True)
    assert isinstance(merged, MergedStream)
    assert merged.audio_stream.audio_track_name == 'English'


def test_highest_resolution_mime_type(dubbed):
    assert dubbed.get_highest_resolution(mime_type='video/mp4').itag == 18
    webm = dubbed.get_highest_resolution(mime_type='video/webm')
    # No progressive webm: merged webm video and the best audio
    assert isinstance(webm, MergedStream)
    assert webm.video_stream.itag == 247
    assert dubbed.get_highest_resolution(mime_type='video/webm', progressive=False).itag == 247
    assert dubbed.get_highest_resolution(mime_type='video/x-flv') is None


def test_merged_audio_of_another_container_is_the_original_track(dubbed):
    # webm video and only mp4 audio: the dub, listed last, must not win.
    query = StreamQuery([
        s for s in dubbed if s.itag == 247 or (s.itag == 140 and not s.is_drc)
    ])
    merged = query.get_highest_resolution(mime_type='video/webm')
    assert merged.audio_stream.audio_track_name == 'English'
