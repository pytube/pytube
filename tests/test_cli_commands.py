"""The ``pytube info|search|captions|streams|playlist|download`` subcommands."""
import io
import logging
import os
import sys
from types import SimpleNamespace

import pytest

from pytube import Caption, CaptionQuery, MergedStream, Stream, StreamQuery, cli
from pytube.contrib.search import Search
from pytube.exceptions import PytubeError
from pytube.monostate import Monostate
from tests.stream_factory import (
    TRACK_ES,
    TRACK_ORIGINAL,
    XTAGS_DUBBED_ES,
    XTAGS_ORIGINAL,
    make_stream,
)

URL = "https://www.youtube.com/watch?v=aaaaaaaaaaa"
OTHER = "https://www.youtube.com/watch?v=bbbbbbbbbbb"
DEFAULTS = {
    "output_path": None,
    "filename": None,
    "skip_existing": False,
    "max_retries": 3,
    "atomic": True,
}


class Terminal(io.StringIO):
    isatty = staticmethod(lambda: True)


def streams(*extra):
    state = Monostate(on_progress=None, on_complete=None, title="t")
    original = {"audioTrack": TRACK_ORIGINAL, "xtags": XTAGS_ORIGINAL}
    dubbed = {"audioTrack": TRACK_ES, "xtags": XTAGS_DUBBED_ES}
    return StreamQuery(
        [
            make_stream(22, state),
            make_stream(136, state),
            make_stream(140, state, **original),
            make_stream(140, state, **dubbed),
            *extra,
        ]
    )


class Video:
    """Stands in for a YouTube object."""

    def __init__(self, video_id="aaaaaaaaaaa", **fields):
        # Through __dict__, so a subclass can make `streams` a property.
        self.__dict__.update(
            video_id=video_id,
            watch_url=f"https://youtube.com/watch?v={video_id}",
            title="A title",
            author="An author",
            length=212,
            views=1234,
            publish_date=None,
            thumbnail_url="https://img.example/t.jpg",
            captions=CaptionQuery([]),
        )
        if "streams" not in dir(type(self)):
            self.streams = streams()
        self.__dict__.update(fields)

    def register_on_progress_callback(self, callback):
        self.progress = callback


class Playlist:
    def __init__(self, title, videos):
        self.title = title
        self.videos = videos


@pytest.fixture(autouse=True)
def workdir(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    return tmp_path


@pytest.fixture
def known(monkeypatch):
    """URL -> Video for the YouTube class the CLI makes."""
    table = {URL: Video()}
    monkeypatch.setattr(cli, "YouTube", lambda url: table[url])
    return table


@pytest.fixture
def downloads(monkeypatch):
    calls = []

    def download(self, **kwargs):
        calls.append((self, kwargs))

    monkeypatch.setattr(Stream, "download", download)
    monkeypatch.setattr(MergedStream, "download", download)
    return calls


def caption(code, name="English"):
    track = {"baseUrl": "u", "name": {"simpleText": name}, "vssId": f".{code}"}
    made = Caption(track)
    made.generate_srt_captions = lambda: f"1\n00:00:00,000 --> 00:00:01,000\n{code}\n"
    return made


# --- dispatch -----------------------------------------------------------------


def test_command_word_runs_the_subcommands(monkeypatch):
    monkeypatch.setattr(cli, "_install_signal_handlers", lambda: None)
    monkeypatch.setattr(cli, "run", lambda argv: 7 if argv == ["info", "x"] else 0)
    monkeypatch.setattr(sys, "argv", ["pytube", "info", "x"])
    with pytest.raises(SystemExit) as done:
        cli.main()
    assert done.value.code == 7


@pytest.mark.parametrize("first", ["infos", "Info", "-l", "crikey"])
def test_anything_but_a_command_word_is_the_legacy_command_line(first, monkeypatch):
    monkeypatch.setattr(cli, "run", lambda argv: pytest.fail("subcommand ran"))
    monkeypatch.setattr(sys, "argv", ["pytube", first])
    with pytest.raises(SystemExit) as done:
        cli.main()
    assert done.value.code == 1  # the legacy "not a YouTube URL" exit


@pytest.mark.parametrize(
    "source, kind",
    [
        (URL, "video"),
        ("https://youtu.be/aaaaaaaaaaa", "video"),
        ("https://www.youtube.com/watch?v=aaaaaaaaaaa&list=PLabcdefghijkl", "video"),
        ("https://www.youtube.com/playlist?list=PLabcdefghijkl", "playlist"),
        ("PLabcdefghijklmnop", "playlist"),
        ("UUabcdefghijklmnop", "playlist"),
        ("https://www.youtube.com/@somebody", "channel"),
        ("https://www.youtube.com/channel/UCabcdefghijklmnop/videos", "channel"),
        ("https://www.youtube.com/c/Somebody", "channel"),
        ("https://www.youtube.com/user/somebody", "channel"),
        ("https://vimeo.com/1", None),
        ("aaaaaaaaaaa", None),
    ],
)
def test_kind_of(source, kind):
    assert cli._kind_of(source) == kind


def test_urls_come_from_arguments_and_stdin(monkeypatch):
    monkeypatch.setattr(sys, "stdin", io.StringIO("# list\n\nfirst\n  second  \n"))
    assert cli._collect_urls(["zero", "-", "last"]) == ["zero", "first", "second", "last"]


# --- info, search, streams ---------------------------------------------------------


def test_info_prints_the_fields_on_stdout_only(known, capsys):
    assert cli.run(["info", URL]) == 0
    out, err = capsys.readouterr()
    assert out == (
        "title: A title\nauthor: An author\nlength: 212\nviews: 1234\npublished: -\n"
        "thumbnail: https://img.example/t.jpg\nurl: https://youtube.com/watch?v=aaaaaaaaaaa\n"
        "id: aaaaaaaaaaa\n"
    )
    assert err == ""


def test_info_of_several_videos_and_one_failure(known, capsys):
    known[OTHER] = Video("bbbbbbbbbbb", title="Second")
    code = cli.run(["info", URL, "https://nowhere.example/x", OTHER])
    out, err = capsys.readouterr()
    assert code == 1
    assert out.count("title: ") == 2
    assert "\n\ntitle: Second" in out
    assert "https://nowhere.example/x: not a YouTube URL" in err


def page(*videos, token=None, first=True):
    items = [
        {
            "videoRenderer": {
                "videoId": vid,
                "title": {"runs": [{"text": title}]},
                "ownerText": {"runs": [{"text": "chan"}]},
                **({"lengthText": {"simpleText": length}} if length else {}),
            }
        }
        for vid, title, length in videos
    ]
    sections = [{"itemSectionRenderer": {"contents": items}}]
    if token:
        sections.append(
            {"continuationItemRenderer": {
                "continuationEndpoint": {"continuationCommand": {"token": token}}
            }}
        )
    if first:
        return {"contents": {"twoColumnSearchResultsRenderer": {"primaryContents": {
            "sectionListRenderer": {"contents": sections}}}}}
    return {"onResponseReceivedCommands": [
        {"appendContinuationItemsAction": {"continuationItems": sections}}]}


@pytest.fixture
def pages(monkeypatch):
    served = []
    responses = {
        None: page(("a" * 11, "Tab\tbed\ntitle", "3:21"), ("b" * 11, "Live", None), token="T"),
        "T": page(("c" * 11, "Third", "1:02:03"), first=False),
    }

    def fetch_query(self, continuation=None):
        served.append(continuation)
        return responses[continuation]

    monkeypatch.setattr(Search, "fetch_query", fetch_query)
    return served


def test_search_prints_url_title_duration_and_follows_pages(pages, capsys):
    assert cli.run(["search", "some", "words", "-n", "3"]) == 0
    out, err = capsys.readouterr()
    assert out.splitlines() == [
        "https://youtube.com/watch?v=aaaaaaaaaaa\tTab bed title\t3:21",
        "https://youtube.com/watch?v=bbbbbbbbbbb\tLive\t-",
        "https://youtube.com/watch?v=ccccccccccc\tThird\t1:02:03",
    ]
    assert pages == [None, "T"]
    assert err == ""


def test_search_limit_stops_before_the_next_page(pages, capsys):
    cli.run(["search", "x", "-n", "1"])
    assert capsys.readouterr().out.count("\n") == 1
    assert pages == [None]


def test_search_ends_with_the_last_page(pages, capsys):
    cli.run(["search", "x", "-n", "50"])
    assert capsys.readouterr().out.count("\n") == 3


def test_streams_are_tab_separated_without_header_when_piped(known, capsys):
    assert cli.run(["streams", URL]) == 0
    rows = [line.split("\t") for line in capsys.readouterr().out.splitlines()]
    # 140 is listed once per audio track, never twice for the same one.
    assert [(row[0], row[7]) for row in rows] == [
        ("22", "-"), ("136", "-"), ("140", "English"), ("140", "Spanish"),
    ]
    assert rows[0] == [
        "22", "video/mp4", "720p", "-", "192kbps", "avc1.64001F,mp4a.40.2", "1000", "-"
    ]


def test_streams_are_an_aligned_table_with_header_on_a_terminal(known, monkeypatch):
    out = Terminal()
    monkeypatch.setattr(sys, "stdout", out)
    cli.run(["streams", URL])
    lines = out.getvalue().splitlines()
    assert lines[0].split() == [
        "itag", "mime_type", "res", "fps", "abr", "codecs", "bytes", "track"
    ]
    assert "\t" not in out.getvalue()
    assert lines[1].index("video/mp4") == lines[0].index("mime_type")


# --- captions ---------------------------------------------------------------


@pytest.fixture
def captioned(known):
    known[URL].captions = CaptionQuery([caption("en"), caption("fr", "French")])
    return known[URL]


def test_captions_are_listed_as_code_and_name(captioned, capsys):
    assert cli.run(["captions", URL]) == 0
    assert capsys.readouterr().out == "en\tEnglish\nfr\tFrench\n"


def test_a_caption_is_printed_as_srt_by_default_and_for_dash(captioned, capsys):
    for extra in ([], ["-o", "-"]):
        assert cli.run(["captions", URL, "-c", "fr", *extra]) == 0
        assert capsys.readouterr().out == "1\n00:00:00,000 --> 00:00:01,000\nfr\n"


def test_a_missing_caption_code_lists_the_codes(captioned, capsys):
    assert cli.run(["captions", URL, "-c", "de"]) == 1
    out, err = capsys.readouterr()
    assert out == ""
    assert "no captions with code 'de'; available: en, fr" in err


def test_captions_to_a_file_are_never_written_over_without_force(captioned, workdir, capsys):
    target = workdir / "subs.srt"
    assert cli.run(["captions", URL, "-c", "en", "-o", str(target)]) == 0
    assert target.read_text().endswith("en\n")
    target.write_text("mine")
    assert cli.run(["captions", URL, "-c", "fr", "-o", str(target)]) == 1
    assert target.read_text() == "mine"
    assert "use --force" in capsys.readouterr().err
    assert cli.run(["captions", URL, "-c", "fr", "-o", str(target), "--force"]) == 0
    assert target.read_text().endswith("fr\n")
    assert sorted(os.listdir(workdir)) == ["subs.srt"]  # no temporary file left


def test_captions_into_a_directory_are_named_after_the_video(captioned, workdir):
    assert cli.run(["captions", URL, "-c", "en", "-o", "subs/"]) == 0
    assert os.listdir(workdir / "subs") == ["A title (en).srt"]


def test_a_failed_write_leaves_no_partial_file(workdir, monkeypatch):
    def broken(source, target):
        raise OSError("disk full")

    monkeypatch.setattr(os, "replace", broken)
    with pytest.raises(OSError):
        cli._write_atomically(str(workdir / "a.srt"), "text", force=False)
    assert os.listdir(workdir) == []


# --- download ---------------------------------------------------------------


def test_download_takes_the_best_video_atomically_with_retries(known, downloads, capsys):
    assert cli.run(["download", URL]) == 0
    [(stream, kwargs)] = downloads
    assert stream.itag == 22
    assert kwargs == DEFAULTS
    out, err = capsys.readouterr()
    assert out == ""
    assert "Saved" in err and "t.mp4" in err


def test_retries_and_force_are_passed_on(known, downloads, workdir):
    (workdir / "t.mp4").write_bytes(b"x")
    assert cli.run(["download", URL, "--retries", "5", "--force"]) == 0
    assert downloads[0][1] == {**DEFAULTS, "max_retries": 5}


def test_a_finished_download_is_skipped(known, downloads, workdir, capsys):
    (workdir / "t.mp4").write_bytes(b"x" * 1000)  # the stream's size
    assert cli.run(["download", URL]) == 0
    assert downloads == []
    assert "Already downloaded" in capsys.readouterr().err


def test_another_file_is_not_replaced_without_force(known, downloads, workdir, capsys):
    (workdir / "t.mp4").write_bytes(b"mine")
    assert cli.run(["download", URL]) == 1
    assert downloads == []
    assert (workdir / "t.mp4").read_bytes() == b"mine"
    assert "use --force" in capsys.readouterr().err
    assert cli.run(["download", URL, "--force"]) == 0
    assert len(downloads) == 1


def test_output_is_the_exact_file_for_one_video(known, downloads, workdir):
    assert cli.run(["download", URL, "-o", "out/name.mp4"]) == 0
    assert downloads[0][1]["output_path"] == "out"
    assert downloads[0][1]["filename"] == "name.mp4"


def test_output_is_a_directory_when_it_looks_like_one_or_there_are_several_videos(
    known, downloads, workdir
):
    known[OTHER] = Video("bbbbbbbbbbb")
    (workdir / "existing").mkdir()
    for args in (["-o", "new/"], ["-o", "existing"], ["-o", "both", OTHER]):
        downloads.clear()
        assert cli.run(["download", URL, *args]) == 0
        assert {kw["filename"] for _, kw in downloads} == {None}
        assert downloads[0][1]["output_path"] == args[1]


def test_output_dash_writes_the_media_to_stdout(known, monkeypatch, capsysbinary):
    retries = []

    def stream_to_buffer(self, buffer, max_retries=0):
        retries.append(max_retries)
        buffer.write(b"media")

    monkeypatch.setattr(Stream, "stream_to_buffer", stream_to_buffer)
    assert cli.run(["download", URL, "-o", "-"]) == 0
    assert retries == [3]
    out, err = capsysbinary.readouterr()
    assert out == b"media"
    assert b"to stdout" in err


def test_output_dash_refuses_a_terminal_and_several_videos(
    known, downloads, monkeypatch, capsys
):
    with monkeypatch.context() as patched:
        patched.setattr(sys, "stdout", Terminal())
        assert cli.run(["download", URL, "-o", "-"]) == 2
    assert "not writing a video to a terminal" in capsys.readouterr().err
    assert cli.run(["download", URL, OTHER, "-o", "-"]) == 2
    assert downloads == []


def test_a_failing_url_does_not_stop_the_others(known, downloads, capsys):
    class Broken(Video):
        @property
        def streams(self):
            raise PytubeError("video is private")

    known[OTHER] = Broken("bbbbbbbbbbb")
    assert cli.run(["download", OTHER, URL]) == 1
    assert len(downloads) == 1
    assert f"{known[OTHER].watch_url}: video is private" in capsys.readouterr().err


def test_a_stream_that_is_not_there_is_an_error_with_exit_1(known, downloads, capsys):
    assert cli.run(["download", URL, "--itag", "999"]) == 1
    assert cli.run(["download", URL, "-r", "4320p"]) == 1
    err = capsys.readouterr().err
    assert "no stream with itag 999" in err
    assert "no stream with resolution 4320p" in err
    assert downloads == []


@pytest.mark.parametrize(
    "args",
    [
        ["--itag", "22", "-a"],
        ["-r", "720p", "--audio-format", "webm"],
        ["--itag", "140", "--audio-track", "es"],
    ],
)
def test_options_that_exclude_each_other_are_a_usage_error(known, args, capsys):
    assert cli.run(["download", URL, *args]) == 2
    assert "can't be used together" in capsys.readouterr().err


def test_audio_is_the_original_track_unless_one_is_asked_for(known, downloads):
    cli.run(["download", URL, "-a"])
    cli.run(["download", URL, "-a", "--audio-track", "Spanish"])
    cli.run(["download", URL, "--audio-format", "m4a", "--audio-track", "es"])
    names = [stream.audio_track_name for stream, _ in downloads]
    assert names == ["English", "Spanish", "Spanish"]


def test_an_unknown_audio_track_lists_the_tracks(known, downloads, capsys):
    assert cli.run(["download", URL, "-a", "--audio-track", "de"]) == 1
    err = capsys.readouterr().err
    assert "no audio track 'de'; available: English (en), Spanish (es)" in err


def test_a_video_with_another_audio_track_is_merged_with_it(known, downloads):
    assert cli.run(["download", URL, "--audio-track", "es"]) == 0
    [(merged, _)] = downloads
    assert isinstance(merged, MergedStream)
    assert merged.video_stream.itag == 136
    assert merged.audio_stream.audio_track_name == "Spanish"


def test_a_playlist_goes_in_a_folder_named_after_it_and_stops_at_the_limit(
    known, downloads, monkeypatch
):
    videos = [Video(c * 11) for c in "bcde"]
    asked = []
    monkeypatch.setattr(
        cli, "Playlist", lambda url: asked.append(url) or Playlist("My: list", iter(videos))
    )
    assert cli.run(["playlist", "PLabcdefghijklmnop", "-n", "3"]) == 0
    assert asked == ["https://www.youtube.com/playlist?list=PLabcdefghijklmnop"]
    assert len(downloads) == 3
    assert {kw["output_path"] for _, kw in downloads} == {cli.safe_filename("My: list")}


def test_a_channel_url_downloads_its_videos_into_the_output_directory(
    known, downloads, monkeypatch
):
    monkeypatch.setattr(cli, "Channel", lambda url: Playlist("Chan", [Video("b" * 11)] * 2))
    cli.run(["download", "https://www.youtube.com/@chan", "-o", "mine"])
    assert [kw["output_path"] for _, kw in downloads] == ["mine", "mine"]


def test_playlist_list_prints_the_urls_and_downloads_nothing(
    known, downloads, monkeypatch, capsys
):
    monkeypatch.setattr(
        cli, "Playlist", lambda url: Playlist("p", [Video("b" * 11), Video("c" * 11)])
    )
    assert cli.run(["playlist", "--list", "PLabcdefghijklmnop"]) == 0
    assert capsys.readouterr().out == (
        "https://youtube.com/watch?v=bbbbbbbbbbb\nhttps://youtube.com/watch?v=ccccccccccc\n"
    )
    assert downloads == []


def test_urls_on_stdin(known, downloads, monkeypatch):
    monkeypatch.setattr(sys, "stdin", io.StringIO(f"# mine\n{URL}\n"))
    assert cli.run(["download", "-"]) == 0
    assert len(downloads) == 1


def test_no_urls_on_stdin_is_a_usage_error(monkeypatch, capsys):
    monkeypatch.setattr(sys, "stdin", io.StringIO("# nothing\n"))
    assert cli.run(["info", "-"]) == 2
    assert "no URLs given" in capsys.readouterr().err


def test_argparse_usage_errors_exit_2(capsys):
    assert cli.run(["download"]) == 2
    assert cli.run(["search", "x", "-n", "0"]) == 2
    assert cli.run(["download", URL, "-q", "-v"]) == 2


def test_ctrl_c_exits_130(known, capsys):
    class Interrupted(Video):
        @property
        def streams(self):
            raise KeyboardInterrupt

    known[URL] = Interrupted()
    assert cli.run(["download", URL]) == 130


# --- quiet, verbose, progress -------------------------------------------------


def test_quiet_leaves_only_errors(known, downloads, capsys):
    assert cli.run(["download", URL, "-q"]) == 0
    assert capsys.readouterr() == ("", "")
    assert cli.run(["download", URL, "-q", "--itag", "999"]) == 1
    assert "no stream with itag 999" in capsys.readouterr().err


def test_the_bar_is_drawn_on_a_terminal_stderr_only(monkeypatch, capsys):
    session = cli._Session()
    stream = SimpleNamespace(filesize=100)
    session.progress(stream, b"", 50)
    assert capsys.readouterr() == ("", "")  # not a terminal
    monkeypatch.setattr(sys, "stderr", Terminal())
    session.progress(stream, b"", 50)
    assert "50.0%" in sys.stderr.getvalue()
    quiet = cli._Session(quiet=True)
    quiet.progress(stream, b"", 25)
    assert "25.0%" not in sys.stderr.getvalue()
    assert capsys.readouterr().out == ""


def test_logfile_gets_debug_without_verbose_and_stderr_does_not(workdir, capsys):
    path = workdir / "log.txt"
    args = SimpleNamespace(quiet=False, verbose=0, logfile=str(path))
    log = logging.getLogger("pytube")
    before = (log.level, list(log.handlers))
    with cli._logging(args):
        log.debug("fine detail")
        log.warning("a warning")
    assert "fine detail" in path.read_text() and "a warning" in path.read_text()
    err = capsys.readouterr().err
    assert "a warning" in err and "fine detail" not in err
    assert (log.level, list(log.handlers)) == before


@pytest.mark.parametrize("verbose, shown", [(0, False), (1, False), (2, True)])
def test_verbose_levels(verbose, shown, capsys):
    args = SimpleNamespace(quiet=False, verbose=verbose, logfile=None)
    with cli._logging(args):
        logging.getLogger("pytube").debug("fine detail")
    assert ("fine detail" in capsys.readouterr().err) is shown


# --- races, pipes and pages ---------------------------------------------------


def test_a_file_made_during_the_download_is_not_replaced(
    known, monkeypatch, workdir, capsys
):
    def chunks(*args, **kwargs):
        (workdir / "t.mp4").write_bytes(b"someone else's")
        yield b"x" * 1000

    monkeypatch.setattr("pytube.streams.request.stream", chunks)
    assert cli.run(["download", URL]) == 1
    assert (workdir / "t.mp4").read_bytes() == b"someone else's"
    assert os.listdir(workdir) == ["t.mp4"]
    assert "use --force" in capsys.readouterr().err


def test_a_caption_file_made_meanwhile_is_not_replaced(workdir, monkeypatch):
    target = workdir / "a.srt"
    exists = os.path.exists
    # Made after the first check.
    target.write_text("mine")
    monkeypatch.setattr(
        os.path, "exists", lambda path: str(path) != str(target) and exists(path)
    )
    with pytest.raises(cli._CliError, match="use --force"):
        cli._write_atomically(str(target), "text", force=False)
    assert target.read_text() == "mine"
    assert os.listdir(workdir) == ["a.srt"]


def test_captions_of_several_videos_do_not_go_to_stdout(captioned, known, capsys):
    known[OTHER] = Video("bbbbbbbbbbb")
    assert cli.run(["captions", URL, OTHER, "-c", "en"]) == 2
    out, err = capsys.readouterr()
    assert out == ""
    assert "-o DIR" in err


def test_a_closed_pipe_exits_after_cleaning_up(known, monkeypatch):
    def stream_to_buffer(self, buffer, max_retries=0):
        raise BrokenPipeError

    monkeypatch.setattr(Stream, "stream_to_buffer", stream_to_buffer)
    monkeypatch.setattr(os, "dup2", lambda *args: None)
    with pytest.raises(SystemExit) as done:
        cli.run(["download", URL, "-o", "-"])
    assert done.value.code == 141


def test_search_goes_on_past_a_page_without_videos(monkeypatch, capsys):
    responses = {
        None: page(token="T"),
        "T": page(("c" * 11, "Third", "1:02"), first=False),
    }
    monkeypatch.setattr(
        Search, "fetch_query", lambda self, continuation=None: responses[continuation]
    )
    assert cli.run(["search", "words", "-n", "3"]) == 0
    assert "ccccccccccc" in capsys.readouterr().out


def test_a_failed_move_keeps_a_file_someone_else_put_there(workdir, monkeypatch):
    replace = os.replace

    def other_writer_then_fail(source, target):
        theirs = workdir / "theirs"
        theirs.write_text("theirs")
        replace(theirs, target)
        raise KeyboardInterrupt

    monkeypatch.setattr(os, "replace", other_writer_then_fail)
    with pytest.raises(KeyboardInterrupt):
        cli._write_atomically(str(workdir / "a.srt"), "text", force=False)
    assert (workdir / "a.srt").read_text() == "theirs"
    assert os.listdir(workdir) == ["a.srt"]


def test_search_goes_on_past_a_page_without_a_result_section(monkeypatch, capsys):
    empty = page(token="T")
    sections = empty["contents"]["twoColumnSearchResultsRenderer"][
        "primaryContents"]["sectionListRenderer"]["contents"]
    sections[:] = [s for s in sections if "itemSectionRenderer" not in s]
    responses = {
        None: empty,
        "T": page(("c" * 11, "Third", "1:02"), first=False),
    }
    monkeypatch.setattr(
        Search, "fetch_query", lambda self, continuation=None: responses[continuation]
    )
    assert cli.run(["search", "words", "-n", "3"]) == 0
    assert "ccccccccccc" in capsys.readouterr().out


def test_stream_rows_keep_tracks_that_share_a_short_name():
    def track(full_name):
        return SimpleNamespace(
            itag=140, mime_type="audio/mp4", audio_track_name="Spanish",
            audio_track_name_regionalized=full_name, resolution=None,
            video_codec=None, audio_codec="mp4a.40.2", abr="128kbps",
            is_sabr=False, is_drc=False, _filesize=1, fps=None,
        )

    rows = cli._stream_rows(
        [track("Spanish (Spain)"), track("Spanish (Latin America)")]
    )

    assert [row[7] for row in rows] == [
        "Spanish (Spain)", "Spanish (Latin America)",
    ]
