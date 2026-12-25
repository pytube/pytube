import os
from unittest import mock
from unittest.mock import MagicMock, mock_open, patch

import pytest

from pytube import Caption, CaptionQuery, captions


def test_float_to_srt_time_format():
    caption1 = Caption(
        {"url": "url1", "name": {"simpleText": "name1"}, "languageCode": "en", "vssId": ".en"}
    )
    assert caption1.float_to_srt_time_format(3.89) == "00:00:03,890"


def test_caption_query_sequence():
    caption1 = Caption(
        {"url": "url1", "name": {"simpleText": "name1"}, "languageCode": "en", "vssId": ".en"}
    )
    caption2 = Caption(
        {"url": "url2", "name": {"simpleText": "name2"}, "languageCode": "fr", "vssId": ".fr"}
    )
    caption_query = CaptionQuery(captions=[caption1, caption2])
    assert len(caption_query) == 2
    assert caption_query["en"] == caption1
    assert caption_query["fr"] == caption2
    with pytest.raises(KeyError):
        assert caption_query["nada"] is not None


def test_caption_query_get_by_language_code_when_exists():
    caption1 = Caption(
        {"url": "url1", "name": {"simpleText": "name1"}, "languageCode": "en", "vssId": ".en"}
    )
    caption2 = Caption(
        {"url": "url2", "name": {"simpleText": "name2"}, "languageCode": "fr", "vssId": ".fr"}
    )
    caption_query = CaptionQuery(captions=[caption1, caption2])
    assert caption_query["en"] == caption1


def test_caption_query_get_by_language_code_when_not_exists():
    caption1 = Caption(
        {"url": "url1", "name": {"simpleText": "name1"}, "languageCode": "en", "vssId": ".en"}
    )
    caption2 = Caption(
        {"url": "url2", "name": {"simpleText": "name2"}, "languageCode": "fr", "vssId": ".fr"}
    )
    caption_query = CaptionQuery(captions=[caption1, caption2])
    with pytest.raises(KeyError):
        assert caption_query["hello"] is not None
        # assert not_found is not None  # should never reach here


@mock.patch("pytube.captions.Caption.generate_srt_captions")
def test_download(srt):
    open_mock = mock_open()
    with patch("builtins.open", open_mock):
        srt.return_value = ""
        caption = Caption(
            {
                "url": "url1",
                "name": {"simpleText": "name1"},
                "languageCode": "en",
                "vssId": ".en"
            }
        )
        caption.download("title")
        assert (
            open_mock.call_args_list[0][0][0].split(os.path.sep)[-1] == "title (en).srt"
        )


@mock.patch("pytube.captions.Caption.generate_srt_captions")
def test_download_with_prefix(srt):
    open_mock = mock_open()
    with patch("builtins.open", open_mock):
        srt.return_value = ""
        caption = Caption(
            {
                "url": "url1",
                "name": {"simpleText": "name1"},
                "languageCode": "en",
                "vssId": ".en"
            }
        )
        caption.download("title", filename_prefix="1 ")
        assert (
            open_mock.call_args_list[0][0][0].split(os.path.sep)[-1]
            == "1 title (en).srt"
        )


@mock.patch("pytube.captions.Caption.generate_srt_captions")
def test_download_with_output_path(srt, monkeypatch):
    open_mock = mock_open()
    monkeypatch.setattr(
        captions, "target_directory", MagicMock(return_value="/target")
    )
    with patch("builtins.open", open_mock):
        srt.return_value = ""
        caption = Caption(
            {
                "url": "url1",
                "name": {"simpleText": "name1"},
                "languageCode": "en",
                "vssId": ".en"
            }
        )
        file_path = caption.download("title", output_path="blah")
        assert file_path == os.path.join("/target","title (en).srt")
        captions.target_directory.assert_called_with("blah")


@mock.patch("pytube.captions.Caption.xml_captions")
def test_download_xml_and_trim_extension(xml):
    open_mock = mock_open()
    with patch("builtins.open", open_mock):
        xml.return_value = ""
        caption = Caption(
            {
                "url": "url1",
                "name": {"simpleText": "name1"},
                "languageCode": "en",
                "vssId": ".en"
            }
        )
        caption.download("title.xml", srt=False)
        assert (
            open_mock.call_args_list[0][0][0].split(os.path.sep)[-1] == "title (en).xml"
        )


def test_repr():
    caption = Caption(
        {"url": "url1", "name": {"simpleText": "name1"}, "languageCode": "en", "vssId": ".en"}
    )
    assert str(caption) == '<Caption lang="name1" code="en">'

    caption_query = CaptionQuery(captions=[caption])
    assert repr(caption_query) == '{\'en\': <Caption lang="name1" code="en">}'


@mock.patch("pytube.request.get")
def test_xml_captions(request_get):
    request_get.return_value = "test"
    caption = Caption(
        {"url": "url1", "name": {"simpleText": "name1"}, "languageCode": "en", "vssId": ".en"}
    )
    assert caption.xml_captions == "test"


@mock.patch("pytube.captions.request")
def test_generate_srt_captions(request):
    request.get.return_value = (
        '<?xml version="1.0" encoding="utf-8" ?><transcript><text start="6.5" dur="1.7">['
        'Herb, Software Engineer]\n本影片包含隱藏式字幕。</text><text start="8.3" dur="2.7">'
        "如要啓動字幕，請按一下這裡的圖示。</text></transcript>"
    )
    caption = Caption(
        {"url": "url1", "name": {"simpleText": "name1"}, "languageCode": "en", "vssId": ".en"}
    )
    assert caption.generate_srt_captions() == (
        "1\n"
        "00:00:06,500 --> 00:00:08,200\n"
        "[Herb, Software Engineer] 本影片包含隱藏式字幕。\n"
        "\n"
        "2\n"
        "00:00:08,300 --> 00:00:11,000\n"
        "如要啓動字幕，請按一下這裡的圖示。"
    )


@mock.patch("pytube.captions.request")
def test_generate_srt_captions_format3(request):
    # Shape of YouTube's current srv3 (format 3) captions: times in ms,
    # words in <s> elements, and empty "append" paragraphs.
    request.get.return_value = (
        '<?xml version="1.0" encoding="utf-8" ?><timedtext format="3"><head>'
        '<ws id="0"/><wp id="0"/></head><body>'
        '<w t="0" id="1" wp="1" ws="1"/>'
        '<p t="12559" d="4480" w="1"><s ac="0">so</s><s t="200" ac="0"> in</s></p>'
        '<p t="14350" d="2689" w="1" a="1">\n</p>'
        '<p t="14360" d="5280" w="1"><s ac="0">college</s><s t="1000" ac="0"> I</s>'
        '<s t="1080" ac="0"> was</s></p>'
        '<p t="20000" d="1500">Tom &amp;amp; Jerry</p>'
        "</body></timedtext>"
    )
    caption = Caption(
        {"url": "url1", "name": {"simpleText": "name1"}, "languageCode": "en", "vssId": ".en"}
    )
    assert caption.generate_srt_captions() == (
        "1\n"
        "00:00:12,559 --> 00:00:17,039\n"
        "so in\n"
        "\n"
        "2\n"
        "00:00:14,360 --> 00:00:19,640\n"
        "college I was\n"
        "\n"
        "3\n"
        "00:00:20,000 --> 00:00:21,500\n"
        "Tom & Jerry"
    )


@pytest.mark.parametrize(
    ("url", "expected"),
    [
        (
            "https://www.youtube.com/api/timedtext?v=x&lang=en&fmt=srv3",
            "https://www.youtube.com/api/timedtext?v=x&lang=en&fmt=json3",
        ),
        (
            "https://www.youtube.com/api/timedtext?v=x&lang=en",
            "https://www.youtube.com/api/timedtext?v=x&lang=en&fmt=json3",
        ),
    ],
)
@mock.patch("pytube.captions.request")
def test_json_captions_requests_json3(request, url, expected):
    request.get.return_value = '{"wireMagic": "pb3", "events": []}'
    caption = Caption(
        {"baseUrl": url, "name": {"simpleText": "name1"}, "vssId": ".en"}
    )
    assert caption.json_captions == {"wireMagic": "pb3", "events": []}
    request.get.assert_called_once_with(expected)


def test_caption_vtt_txt_and_json_formats():
    import json

    xml = (
        '<timedtext format="3"><body>'
        '<p t="1000" d="2500"><s>Hello </s><s>world</s></p>'
        '<p t="4000" d="1000">Second line</p>'
        '</body></timedtext>'
    )
    cap = Caption({
        "baseUrl": "https://example.com/cap",
        "name": {"simpleText": "English"},
        "vssId": ".en",
    })
    vtt = cap.xml_caption_to_vtt(xml)
    assert vtt.startswith("WEBVTT\n\n")
    assert "00:00:01.000 --> 00:00:03.500\nHello world" in vtt
    assert "00:00:04.000 --> 00:00:05.000\nSecond line" in vtt

    txt = cap.xml_caption_to_txt(xml)
    assert txt == "Hello world\nSecond line"

    cues = json.loads(cap.xml_caption_to_json(xml))
    assert cues == [
        {"start": 1.0, "duration": 2.5, "text": "Hello world"},
        {"start": 4.0, "duration": 1.0, "text": "Second line"},
    ]

    with patch.object(
        Caption, "xml_captions", new_callable=mock.PropertyMock, return_value=xml
    ):
        assert cap.generate_vtt_captions() == vtt
        assert cap.generate_txt_captions() == txt
        assert json.loads(cap.generate_json_captions()) == cues

    assert cap.float_to_vtt_time_format(3.9999) == "00:00:04.000"
    assert cap.float_to_srt_time_format(3.9999) == "00:00:04,000"
    assert cap.float_to_srt_time_format(90000.0) == "25:00:00,000"

    escaped_xml = (
        '<transcript><text start="1" dur="2">'
        'Use &lt;name&gt; &amp; a --&gt; b &amp;#10;c'
        '</text></transcript>'
    )
    assert cap.xml_caption_to_vtt(escaped_xml) == (
        "WEBVTT\n\n00:00:01.000 --> 00:00:03.000\nUse &lt;name&gt; &amp; a --&gt; b c"
    )
    assert cap.xml_caption_to_txt(escaped_xml) == "Use <name> & a --> b c"


SAMPLE_XML = (
    '<?xml version="1.0" encoding="utf-8" ?><transcript>'
    '<text start="1.36" dur="1.68">[♪♪♪]</text>'
    '<text start="3" dur="2">We\'re no strangers</text></transcript>'
)


def test_save_captions_keeps_the_file_when_the_captions_cannot_be_had(tmp_path):
    caption = Caption(
        {"url": "url1", "name": {"simpleText": "English"}, "vssId": ".en"}
    )
    path = tmp_path / "captions.srt"
    path.write_text("old captions", encoding="utf-8")
    with patch.object(
        Caption, "generate_srt_captions", side_effect=OSError("down")
    ), pytest.raises(OSError):
        caption.save_captions(str(path))
    assert path.read_text(encoding="utf-8") == "old captions"


def test_save_captions_writes_srt_to_the_given_filename(tmp_path):
    caption = Caption(
        {"url": "url1", "name": {"simpleText": "English"}, "vssId": ".en"}
    )
    path = tmp_path / "exact name.txt"
    with patch.object(Caption, "xml_captions", SAMPLE_XML):
        assert caption.save_captions(str(path)) is None
    assert path.read_text(encoding="utf-8") == (
        "1\n00:00:01,360 --> 00:00:03,040\n[♪♪♪]\n\n"
        "2\n00:00:03,000 --> 00:00:05,000\nWe're no strangers"
    )
