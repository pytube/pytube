import json
import os
import xml.etree.ElementTree as ElementTree
from html import unescape
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from pytube import request
from pytube.helpers import safe_filename, target_directory


def _with_format(url: str, fmt: str) -> str:
    """Return the caption url with its ``fmt`` query parameter set to ``fmt``."""
    parts = urlsplit(url)
    query = [(k, v) for k, v in parse_qsl(parts.query, keep_blank_values=True)
             if k != "fmt"]
    query.append(("fmt", fmt))
    return urlunsplit(parts._replace(query=urlencode(query)))


def _clean_caption_text(text: str) -> str:
    return " ".join(unescape(text).split())


def _format1_cues(root) -> list[tuple[float, float, str]]:
    cues = []
    for child in root:
        if "start" not in child.attrib:
            continue
        start = float(child.attrib["start"])
        duration = float(child.attrib.get("dur", 0.0))
        cues.append((start, duration, _clean_caption_text(child.text or "")))
    return cues


def _format3_cues(body) -> list[tuple[float, float, str]]:
    cues = []
    for p in body.iter("p"):
        if "t" not in p.attrib:
            continue
        # Words of auto-generated captions come as <s> children, each
        # carrying its own leading space.
        text = _clean_caption_text("".join(p.itertext()))
        if not text:
            # Empty "append" paragraphs only keep the previous line on screen.
            continue
        start = float(p.attrib["t"]) / 1000
        duration = float(p.attrib.get("d", 0)) / 1000
        cues.append((start, duration, text))
    return cues


class Caption:
    """Container for caption tracks."""

    def __init__(self, caption_track: dict):
        """Construct a :class:`Caption <Caption>`.

        :param dict caption_track:
            Caption track data extracted from ``watch_html``.
        """
        self.url = caption_track.get("baseUrl")

        # Certain videos have runs instead of simpleText
        #  this handles that edge case
        name_dict = caption_track['name']
        if 'simpleText' in name_dict:
            self.name = name_dict['simpleText']
        else:
            for el in name_dict['runs']:
                if 'text' in el:
                    self.name = el['text']

        # Use "vssId" instead of "languageCode", fix issue #779
        self.code = caption_track["vssId"]
        # Remove preceding '.' for backwards compatibility, e.g.:
        # English -> vssId: .en, languageCode: en
        # English (auto-generated) -> vssId: a.en, languageCode: en
        self.code = self.code.strip('.')

    @property
    def xml_captions(self) -> str:
        """Download the xml caption tracks."""
        return request.get(self.url)

    @property
    def json_captions(self) -> dict:
        """Download and parse the json caption tracks."""
        text = request.get(_with_format(self.url, 'json3'))
        parsed = json.loads(text)
        assert parsed['wireMagic'] == 'pb3', 'Unexpected captions format'
        return parsed

    def generate_srt_captions(self) -> str:
        """Generate "SubRip Subtitle" captions.

        Takes the xml captions from :meth:`~pytube.Caption.xml_captions` and
        recompiles them into the "SubRip Subtitle" format.
        """
        return self.xml_caption_to_srt(self.xml_captions)

    def generate_vtt_captions(self) -> str:
        """Generate WebVTT (``.vtt``) captions from XML captions."""
        return self.xml_caption_to_vtt(self.xml_captions)

    def generate_txt_captions(self) -> str:
        """Generate plain-text captions without timestamps."""
        return self.xml_caption_to_txt(self.xml_captions)

    def generate_json_captions(self) -> str:
        """Generate JSON-formatted caption cues (start, duration, text)."""
        return self.xml_caption_to_json(self.xml_captions)

    @staticmethod
    def _extract_cues(xml_captions: str):
        """Return parsed ``(start_seconds, duration_seconds, text)`` cues."""
        root = ElementTree.fromstring(xml_captions)
        body = root.find("body")
        if body is not None:
            return _format3_cues(body)
        return _format1_cues(root)

    @staticmethod
    def float_to_srt_time_format(d: float) -> str:
        """Convert decimal durations into proper srt format.

        :rtype: str
        :returns:
            SubRip Subtitle (str) formatted time duration.

        float_to_srt_time_format(3.89) -> '00:00:03,890'
        """
        total_ms = int(round(d * 1000))
        whole, ms = divmod(total_ms, 1000)
        hours, rem = divmod(whole, 3600)
        minutes, secs = divmod(rem, 60)
        return f"{hours:02d}:{minutes:02d}:{secs:02d},{ms:03d}"

    @classmethod
    def float_to_vtt_time_format(cls, d: float) -> str:
        """Convert decimal durations into WebVTT format (``.`` ms separator)."""
        return cls.float_to_srt_time_format(d).replace(",", ".")

    def xml_caption_to_srt(self, xml_captions: str) -> str:
        """Convert xml caption tracks to "SubRip Subtitle (srt)".

        Handles both the original ``<transcript><text start dur>`` format,
        with times in seconds, and YouTube's format 3
        (``<timedtext format="3"><body><p t d>``), with times in
        milliseconds and the words of a line split into ``<s>`` elements.

        :param str xml_captions:
            XML formatted caption tracks.
        """
        cues = self._extract_cues(xml_captions)
        segments = []
        for sequence_number, (start, duration, text) in enumerate(cues, 1):
            start_ts = self.float_to_srt_time_format(start)
            end_ts = self.float_to_srt_time_format(start + duration)
            line = f"{sequence_number}\n{start_ts} --> {end_ts}\n{text}\n"
            segments.append(line)
        return "\n".join(segments).strip()

    def xml_caption_to_vtt(self, xml_captions: str) -> str:
        """Convert XML caption tracks to WebVTT format."""
        cues = self._extract_cues(xml_captions)
        segments = [
            f"{self.float_to_vtt_time_format(start)} --> "
            f"{self.float_to_vtt_time_format(start + duration)}\n"
            f"{text.replace('&', '&amp;').replace('<', '&lt;').replace('>', '&gt;')}"
            for start, duration, text in cues
        ]
        if not segments:
            return "WEBVTT\n"
        return "WEBVTT\n\n" + "\n\n".join(segments)

    def xml_caption_to_txt(self, xml_captions: str) -> str:
        """Convert XML caption tracks to plain text (one cue per line)."""
        return "\n".join(text for _, _, text in self._extract_cues(xml_captions))

    def xml_caption_to_json(self, xml_captions: str) -> str:
        """Convert XML caption tracks to a JSON list of cue dicts."""
        return json.dumps([
            {"start": start, "duration": duration, "text": text}
            for start, duration, text in self._extract_cues(xml_captions)
        ])

    def save_captions(self, filename: str) -> None:
        """Write the captions as "SubRip Subtitle" (``.srt``) to ``filename``.

        :param str filename:
            Path of the file to write, used as given.
        """
        # Fetched first, so a failure doesn't empty a file already there.
        srt = self.generate_srt_captions()
        with open(filename, "w", encoding="utf-8") as file_handle:
            file_handle.write(srt)

    def download(
        self,
        title: str,
        srt: bool = True,
        output_path: str | None = None,
        filename_prefix: str | None = None,
    ) -> str:
        """Write the media stream to disk.

        :param title:
            Output filename (stem only) for writing media file.
            If one is not specified, the default filename is used.
        :type title: str
        :param srt:
            Set to True to download srt, false to download xml. Defaults to True.
        :type srt bool
        :param output_path:
            (optional) Output path for writing media file. If one is not
            specified, defaults to the current working directory.
        :type output_path: str or None
        :param filename_prefix:
            (optional) A string that will be prepended to the filename.
            For example a number in a playlist or the name of a series.
            If one is not specified, nothing will be prepended
            This is separate from filename so you can use the default
            filename but still add a prefix.
        :type filename_prefix: str or None

        :rtype: str
        """
        if title.endswith(".srt") or title.endswith(".xml"):
            filename = ".".join(title.split(".")[:-1])
        else:
            filename = title

        if filename_prefix:
            filename = f"{safe_filename(filename_prefix)}{filename}"

        filename = safe_filename(filename)

        filename += f" ({self.code})"

        if srt:
            filename += ".srt"
        else:
            filename += ".xml"

        file_path = os.path.join(target_directory(output_path), filename)

        with open(file_path, "w", encoding="utf-8") as file_handle:
            if srt:
                file_handle.write(self.generate_srt_captions())
            else:
                file_handle.write(self.xml_captions)

        return file_path

    def __repr__(self):
        """Printable object representation."""
        return f'<Caption lang="{self.name}" code="{self.code}">'
