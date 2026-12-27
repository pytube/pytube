import pytest

from pytube import itags


def test_get_format_profile():
    profile = itags.get_format_profile(22)
    assert profile["resolution"] == "720p"


def test_get_format_profile_non_existant():
    profile = itags.get_format_profile(2239)
    assert profile["resolution"] is None


@pytest.mark.parametrize("itag", [272, 402, 571, 702])
def test_8k_itags_are_4320p_dash_video(itag):
    profile = itags.get_format_profile(itag)
    assert profile["resolution"] == "4320p"
    assert profile["is_dash"]


@pytest.mark.parametrize("itag", [*range(330, 338), *range(694, 703)])
def test_hdr_itags(itag):
    assert itags.get_format_profile(itag)["is_hdr"]


@pytest.mark.parametrize("itag", [22, 137, 248, 313, 315, 399, 401, 402, 571])
def test_sdr_itags_are_not_hdr(itag):
    assert not itags.get_format_profile(itag)["is_hdr"]
