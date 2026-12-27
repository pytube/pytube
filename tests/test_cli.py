import argparse
import logging
import os
from unittest import mock
from unittest.mock import MagicMock, patch

import pytest

from pytube import Caption, CaptionQuery, StreamQuery, cli
from pytube.exceptions import PytubeError

parse_args = cli._parse_args


@mock.patch("pytube.cli._parse_args")
def test_main_invalid_url(_parse_args):  # noqa: PT019
    parser = argparse.ArgumentParser()
    args = parse_args(parser, ["crikey",],)
    _parse_args.return_value = args
    with pytest.raises(SystemExit):
        cli.main()


@mock.patch("pytube.cli.display_streams")
@mock.patch("pytube.cli.YouTube")
def test_download_when_itag_not_found(youtube, display_streams):
    # Given
    youtube.streams = mock.Mock()
    youtube.streams.get_by_itag.return_value = None
    # When
    with pytest.raises(SystemExit):
        cli.download_by_itag(youtube, 123)
    # Then
    youtube.streams.get_by_itag.assert_called_with(123)
    display_streams.assert_called_with(youtube)


@mock.patch("pytube.cli.YouTube")
@mock.patch("pytube.Stream")
def test_download_when_itag_is_found(youtube, stream):
    stream.itag = 123
    stream.exists_at_path.return_value = False
    youtube.streams = StreamQuery([stream])
    with patch.object(
        youtube.streams, "get_by_itag", wraps=youtube.streams.get_by_itag
    ) as wrapped_itag:
        cli.download_by_itag(youtube, 123)
        wrapped_itag.assert_called_with(123)
    youtube.register_on_progress_callback.assert_called_with(cli.on_progress)
    stream.download.assert_called()


@mock.patch("pytube.cli.YouTube")
@mock.patch("pytube.Stream")
def test_display_stream(youtube, stream):
    # Given
    stream.itag = 123
    stream.__repr__ = MagicMock(return_value="")
    youtube.streams = StreamQuery([stream])
    # When
    cli.display_streams(youtube)
    # Then
    stream.__repr__.assert_called()


@mock.patch("pytube.cli._print_available_captions")
@mock.patch("pytube.cli.YouTube")
def test_download_caption_with_none(youtube, print_available):
    # Given
    caption = Caption(
        {"url": "url1", "name": {"simpleText": "name1"}, "languageCode": "en", "vssId": ".en"}
    )
    youtube.captions = CaptionQuery([caption])
    # When
    cli.download_caption(youtube, None)
    # Then
    print_available.assert_called_with(youtube.captions)


@mock.patch("pytube.cli.YouTube")
def test_download_caption_with_language_found(youtube):
    youtube.title = "video title"
    caption = Caption(
        {"url": "url1", "name": {"simpleText": "name1"}, "languageCode": "en", "vssId": ".en"}
    )
    caption.download = MagicMock(return_value="file_path")
    youtube.captions = CaptionQuery([caption])
    cli.download_caption(youtube, "en")
    caption.download.assert_called_with(title="video title", output_path=None)


@mock.patch("pytube.cli._print_available_captions")
@mock.patch("pytube.cli.YouTube")
def test_download_caption_with_lang_not_found(youtube, print_available):
    # Given
    caption = Caption(
        {"url": "url1", "name": {"simpleText": "name1"}, "languageCode": "en", "vssId": ".en"}
    )
    youtube.captions = CaptionQuery([caption])
    # When
    cli.download_caption(youtube, "blah")
    # Then
    print_available.assert_called_with(youtube.captions)


def test_print_available_captions(capsys):
    # Given
    caption1 = Caption(
        {"url": "url1", "name": {"simpleText": "name1"}, "languageCode": "en", "vssId": ".en"}
    )
    caption2 = Caption(
        {"url": "url2", "name": {"simpleText": "name2"}, "languageCode": "fr", "vssId": ".fr"}
    )
    query = CaptionQuery([caption1, caption2])
    # When
    cli._print_available_captions(query)
    # Then
    captured = capsys.readouterr()
    assert captured.out == "Available caption codes are: en, fr\n"


def test_display_progress_bar(capsys):
    cli.display_progress_bar(bytes_received=25, filesize=100, scale=0.55)
    out, _ = capsys.readouterr()
    assert "25.0%" in out


@mock.patch("pytube.Stream")
def test_on_progress(stream, monkeypatch):
    stream.filesize = 10
    monkeypatch.setattr(cli, "display_progress_bar", MagicMock())
    cli.on_progress(stream, "", 7)
    cli.display_progress_bar.assert_called_once_with(3, 10)


def test_parse_args_falsey():
    parser = argparse.ArgumentParser()
    args = cli._parse_args(parser, ["http://youtube.com/watch?v=9bZkp7q19f0"])
    assert args.url == "http://youtube.com/watch?v=9bZkp7q19f0"
    assert args.build_playback_report is False
    assert args.itag is None
    assert args.list is False
    assert args.verbose is False


def test_parse_args_truthy():
    parser = argparse.ArgumentParser()
    args = cli._parse_args(
        parser,
        [
            "http://youtube.com/watch?v=9bZkp7q19f0",
            "--build-playback-report",
            "-c",
            "en",
            "-l",
            "--itag=10",
            "-vvv",
        ],
    )
    assert args.url == "http://youtube.com/watch?v=9bZkp7q19f0"
    assert args.build_playback_report is True
    assert args.itag == 10
    assert args.list is True
    assert args.verbose is True


@mock.patch("pytube.cli.setup_logger", return_value=None)
def test_main_logging_setup(setup_logger, monkeypatch):
    # Given
    parser = argparse.ArgumentParser()
    args = parse_args(parser, ["http://fakeurl", "-v"])
    monkeypatch.setattr(cli, "_parse_args", MagicMock(return_value=args))
    # When
    with pytest.raises(SystemExit):
        cli.main()
    # Then
    setup_logger.assert_called_with(logging.DEBUG, log_filename=None)


@mock.patch("pytube.cli.YouTube", return_value=None)
def test_main_download_by_itag(youtube, monkeypatch):
    parser = argparse.ArgumentParser()
    args = parse_args(
        parser, ["http://youtube.com/watch?v=9bZkp7q19f0", "--itag=10"]
    )
    monkeypatch.setattr(cli, "_parse_args", MagicMock(return_value=args))
    monkeypatch.setattr(cli, "download_by_itag", MagicMock())
    cli.main()
    youtube.assert_called()
    cli.download_by_itag.assert_called()


@mock.patch("pytube.cli.YouTube", return_value=None)
def test_main_build_playback_report(youtube, monkeypatch):
    parser = argparse.ArgumentParser()
    args = parse_args(
        parser,
        ["http://youtube.com/watch?v=9bZkp7q19f0", "--build-playback-report"],
    )
    monkeypatch.setattr(cli, "_parse_args", MagicMock(return_value=args))
    monkeypatch.setattr(cli, "build_playback_report", MagicMock())
    cli.main()
    youtube.assert_called()
    cli.build_playback_report.assert_called()


@mock.patch("pytube.cli.YouTube", return_value=None)
def test_main_display_streams(youtube, monkeypatch):
    parser = argparse.ArgumentParser()
    args = parse_args(parser, ["http://youtube.com/watch?v=9bZkp7q19f0", "-l"])
    monkeypatch.setattr(cli, "_parse_args", MagicMock(return_value=args))
    monkeypatch.setattr(cli, "display_streams", MagicMock())
    cli.main()
    youtube.assert_called()
    cli.display_streams.assert_called()


@mock.patch("pytube.cli.YouTube", return_value=None)
def test_main_download_caption(youtube, monkeypatch):
    parser = argparse.ArgumentParser()
    args = parse_args(parser, ["http://youtube.com/watch?v=9bZkp7q19f0", "-c", "en"])
    monkeypatch.setattr(cli, "_parse_args", MagicMock(return_value=args))
    monkeypatch.setattr(cli, "download_caption", MagicMock())
    cli.main()
    youtube.assert_called()
    cli.download_caption.assert_called()


@mock.patch("pytube.cli.YouTube", return_value=None)
@mock.patch("pytube.cli.download_by_resolution")
def test_download_by_resolution_flag(
    youtube, download_by_resolution, monkeypatch
):
    parser = argparse.ArgumentParser()
    args = parse_args(
        parser, ["http://youtube.com/watch?v=9bZkp7q19f0", "-r", "320p"]
    )
    monkeypatch.setattr(cli, "_parse_args", MagicMock(return_value=args))
    cli.main()
    youtube.assert_called()
    download_by_resolution.assert_called()


@mock.patch("pytube.cli.YouTube")
@mock.patch("pytube.cli.Playlist")
@mock.patch("pytube.cli._perform_args_on_youtube")
def test_download_with_playlist(
    perform_args_on_youtube, playlist, youtube, monkeypatch
):
    # Given
    monkeypatch.setattr(
        cli, "safe_filename", MagicMock(return_value="safe_title")
    )
    parser = argparse.ArgumentParser()
    args = parse_args(parser, ["https://www.youtube.com/playlist?list=PLyn"])
    monkeypatch.setattr(cli, "_parse_args", MagicMock(return_value=args))
    videos = [youtube]
    playlist_instance = playlist.return_value
    playlist_instance.videos = videos
    # When
    cli.main()
    # Then
    playlist.assert_called()
    perform_args_on_youtube.assert_called_with(youtube, args)


@mock.patch("pytube.cli.YouTube")
@mock.patch("pytube.cli.Playlist")
@mock.patch("pytube.cli._perform_args_on_youtube")
def test_download_with_playlist_video_error(
    perform_args_on_youtube, playlist, youtube, capsys, monkeypatch
):
    # Given
    monkeypatch.setattr(
        cli, "safe_filename", MagicMock(return_value="safe_title")
    )
    parser = argparse.ArgumentParser()
    args = parse_args(parser, ["https://www.youtube.com/playlist?list=PLyn"])
    monkeypatch.setattr(cli, "_parse_args", MagicMock(return_value=args))
    videos = [youtube]
    playlist_instance = playlist.return_value
    playlist_instance.videos = videos
    perform_args_on_youtube.side_effect = PytubeError()
    # When
    cli.main()
    # Then
    playlist.assert_called()
    captured = capsys.readouterr()
    assert "There was an error with video" in captured.out


@mock.patch("pytube.cli.YouTube")
@mock.patch("pytube.StreamQuery")
@mock.patch("pytube.Stream")
@mock.patch("pytube.cli._download")
def test_download_by_resolution(download, stream, stream_query, youtube):
    # Given
    stream_query.get_by_resolution.return_value = stream
    youtube.streams = stream_query
    # When
    cli.download_by_resolution(
        youtube=youtube, resolution="320p", target="test_target"
    )
    # Then
    download.assert_called_with(stream, target="test_target")


@mock.patch("pytube.cli.YouTube")
@mock.patch("pytube.StreamQuery")
@mock.patch("pytube.cli._download")
def test_download_by_resolution_not_exists(download, stream_query, youtube):
    stream_query.get_by_resolution.return_value = None
    youtube.streams = stream_query
    with pytest.raises(SystemExit):
        cli.download_by_resolution(
            youtube=youtube, resolution="DOESNT EXIST", target="test_target"
        )
    download.assert_not_called()


@mock.patch("pytube.Stream")
def test_download_stream_file_exists(stream, capsys):
    # Given
    stream.exists_at_path.return_value = True
    # When
    cli._download(stream=stream)
    # Then
    captured = capsys.readouterr()
    assert "Already downloaded at" in captured.out
    stream.download.assert_not_called()


@mock.patch("pytube.cli.YouTube")
@mock.patch("pytube.cli.ffmpeg_process")
def test_perform_args_should_ffmpeg_process(ffmpeg_process, youtube, monkeypatch):
    # Given
    parser = argparse.ArgumentParser()
    args = parse_args(
        parser, ["http://youtube.com/watch?v=9bZkp7q19f0", "-f", "best"]
    )
    monkeypatch.setattr(cli, "_parse_args", MagicMock(return_value=args))
    # When
    cli._perform_args_on_youtube(youtube, args)
    # Then
    ffmpeg_process.assert_called_with(
        youtube=youtube, resolution="best", target=None
    )


@mock.patch("pytube.cli.YouTube")
@mock.patch("pytube.cli._ffmpeg_downloader")
def test_ffmpeg_process_best_should_download(  # noqa: PT019
    _ffmpeg_downloader, youtube
):
    # Given
    target = "/target"
    streams = MagicMock()
    youtube.streams = streams
    video_stream = MagicMock()
    streams.filter.return_value.order_by.return_value.last.return_value = (
        video_stream
    )
    audio_stream = MagicMock()
    streams.get_audio_only.return_value = audio_stream
    # When
    cli.ffmpeg_process(youtube, "best", target)
    # Then
    _ffmpeg_downloader.assert_called_with(
        audio_stream=audio_stream, video_stream=video_stream, target=target
    )


@mock.patch("pytube.cli.YouTube")
@mock.patch("pytube.cli._ffmpeg_downloader")
def test_ffmpeg_process_res_should_download(  # noqa: PT019
    _ffmpeg_downloader, youtube
):
    # Given
    target = "/target"
    streams = MagicMock()
    youtube.streams = streams
    video_stream = MagicMock()
    streams.filter.return_value.first.return_value = video_stream
    audio_stream = MagicMock()
    streams.get_audio_only.return_value = audio_stream
    # When
    cli.ffmpeg_process(youtube, "XYZp", target)
    # Then
    _ffmpeg_downloader.assert_called_with(
        audio_stream=audio_stream, video_stream=video_stream, target=target
    )


@mock.patch("pytube.cli.YouTube")
@mock.patch("pytube.cli._ffmpeg_downloader")
def test_ffmpeg_process_res_none_should_not_download(  # noqa: PT019
    _ffmpeg_downloader, youtube
):
    # Given
    target = "/target"
    streams = MagicMock()
    youtube.streams = streams
    streams.filter.return_value.first.return_value = None
    audio_stream = MagicMock()
    streams.get_audio_only.return_value = audio_stream
    # When
    with pytest.raises(SystemExit):
        cli.ffmpeg_process(youtube, "XYZp", target)
    # Then
    _ffmpeg_downloader.assert_not_called()


@mock.patch("pytube.cli.YouTube")
@mock.patch("pytube.cli._ffmpeg_downloader")
def test_ffmpeg_process_audio_none_should_fallback_download(  # noqa: PT019
    _ffmpeg_downloader, youtube
):
    # Given
    target = "/target"
    streams = MagicMock()
    youtube.streams = streams
    stream = MagicMock()
    streams.filter.return_value.order_by.return_value.last.return_value = stream
    streams.get_audio_only.return_value = None
    # When
    cli.ffmpeg_process(youtube, "best", target)
    # Then
    _ffmpeg_downloader.assert_called_with(
        audio_stream=stream, video_stream=stream, target=target
    )


@mock.patch("pytube.cli.YouTube")
@mock.patch("pytube.cli._ffmpeg_downloader")
def test_ffmpeg_process_audio_fallback_none_should_exit(  # noqa: PT019
    _ffmpeg_downloader, youtube
):
    # Given
    target = "/target"
    streams = MagicMock()
    youtube.streams = streams
    stream = MagicMock()
    streams.filter.return_value.order_by.return_value.last.side_effect = [
        stream,
        stream,
        None,
    ]
    streams.get_audio_only.return_value = None
    # When
    with pytest.raises(SystemExit):
        cli.ffmpeg_process(youtube, "best", target)
    # Then
    _ffmpeg_downloader.assert_not_called()


@mock.patch("pytube.cli.os.unlink", return_value=None)
@mock.patch("pytube.cli.subprocess.run")
@mock.patch("pytube.cli._download", return_value=None)
@mock.patch("pytube.cli._unique_name", return_value=None)
def test_ffmpeg_downloader(unique_name, download, run, unlink, tmp_path):
    # Given
    target = str(tmp_path)
    audio_stream = MagicMock()
    video_stream = MagicMock()
    video_stream.id = "video_id"
    video_stream.title = "safe_title"
    audio_stream.subtype = "audio_subtype"
    video_stream.subtype = "video_subtype"
    unique_name.side_effect = ["video_name", "audio_name"]

    def merge(command):
        with open(command[-1], "wb") as fh:
            fh.write(b"merged")

    run.side_effect = merge

    # When
    cli._ffmpeg_downloader(
        audio_stream=audio_stream, video_stream=video_stream, target=target
    )
    # Then
    download.assert_called()
    run.assert_called_with(
        [
            "ffmpeg",
            "-i",
            os.path.join(target, "video_name.video_subtype"),
            "-i",
            os.path.join(target, "audio_name.audio_subtype"),
            "-codec",
            "copy",
            mock.ANY,  # written out of sight, then moved into place
        ]
    )
    unlink.assert_called()
    merged = run.call_args[0][0][-1]
    assert os.path.basename(merged) == "safe_title.video_subtype"
    assert os.path.dirname(merged) != target


@mock.patch("pytube.cli.download_audio")
@mock.patch("pytube.cli.YouTube.__init__", return_value=None)
def test_download_audio_args(youtube, download_audio, monkeypatch):
    # Given
    parser = argparse.ArgumentParser()
    args = parse_args(
        parser, ["http://youtube.com/watch?v=9bZkp7q19f0", "-a", "mp4"]
    )
    monkeypatch.setattr(cli, "_parse_args", MagicMock(return_value=args))
    # When
    cli.main()
    # Then
    youtube.assert_called()
    download_audio.assert_called()


@mock.patch("pytube.cli._download")
@mock.patch("pytube.cli.YouTube")
def test_download_audio(youtube, download):
    # Given
    youtube_instance = youtube.return_value
    audio_stream = MagicMock()
    youtube_instance.streams.filter.return_value.order_by.return_value.last.return_value = (
        audio_stream
    )
    # When
    cli.download_audio(youtube_instance, "filetype", "target")
    # Then
    download.assert_called_with(audio_stream, target="target")


@mock.patch("pytube.cli._download")
@mock.patch("pytube.cli.YouTube")
def test_download_audio_none(youtube, download):
    # Given
    youtube_instance = youtube.return_value
    youtube_instance.streams.filter.return_value.order_by.return_value.last.return_value = (
        None
    )
    # When
    with pytest.raises(SystemExit):
        cli.download_audio(youtube_instance, "filetype", "target")
    # Then
    download.assert_not_called()


@mock.patch("pytube.cli.YouTube.__init__", return_value=None)
def test_perform_args_on_youtube(youtube, monkeypatch):
    parser = argparse.ArgumentParser()
    args = parse_args(parser, ["http://youtube.com/watch?v=9bZkp7q19f0"])
    monkeypatch.setattr(cli, "_parse_args", MagicMock(return_value=args))
    monkeypatch.setattr(cli, "_perform_args_on_youtube", MagicMock())
    cli.main()
    youtube.assert_called()
    cli._perform_args_on_youtube.assert_called()


@mock.patch("pytube.cli.os.path.exists", return_value=False)
def test_unique_name(path_exists):
    assert (
        cli._unique_name("base", "subtype", "video", "target") == "base_video_0"
    )


@mock.patch("pytube.cli.os.path.exists")
def test_unique_name_counter(path_exists):
    path_exists.side_effect = [True, False]
    assert (
        cli._unique_name("base", "subtype", "video", "target") == "base_video_1"
    )


@mock.patch("pytube.cli.download_highest_resolution_progressive")
@pytest.mark.parametrize("argv_len", [1, 2, 5])
def test_url_only_downloads_highest_regardless_of_sys_argv(
    download_highest, argv_len, monkeypatch
):
    # The default download used to depend on len(sys.argv), so the result
    # changed with how pytest itself was invoked.
    monkeypatch.setattr(cli.sys, "argv", ["pytube"] * argv_len)
    youtube = MagicMock()
    args = parse_args(
        argparse.ArgumentParser(),
        ["http://youtube.com/watch?v=9bZkp7q19f0", "-t", "out"],
    )
    cli._perform_args_on_youtube(youtube, args)
    download_highest.assert_called_once_with(
        youtube=youtube, resolution="highest", target="out"
    )


@mock.patch("pytube.cli.download_by_itag")
@mock.patch("pytube.cli.download_highest_resolution_progressive")
def test_action_flag_skips_default_download(
    download_highest, download_by_itag, monkeypatch
):
    monkeypatch.setattr(cli.sys, "argv", ["pytube", "url"])
    youtube = MagicMock()
    args = parse_args(
        argparse.ArgumentParser(),
        ["http://youtube.com/watch?v=9bZkp7q19f0", "--itag=10"],
    )
    cli._perform_args_on_youtube(youtube, args)
    download_highest.assert_not_called()
    download_by_itag.assert_called_once()


@mock.patch("pytube.cli._ffmpeg_downloader")
def test_ffmpeg_process_prefers_h264_at_a_resolution(_ffmpeg_downloader):
    av1 = MagicMock(video_codec="av01.0.04M.08")
    h264 = MagicMock(video_codec="avc1.4d401f")
    matches = MagicMock()
    matches.__iter__.return_value = [av1, h264]
    youtube = MagicMock()
    youtube.streams.filter.return_value = matches
    cli.ffmpeg_process(youtube, "480p", "/target")
    assert _ffmpeg_downloader.call_args.kwargs["video_stream"] is h264


@pytest.mark.parametrize("returncode, left", [(0, []), (1, ["a", "v"])])
@mock.patch("pytube.cli.subprocess.run")
@mock.patch("pytube.cli._download")
def test_ffmpeg_downloader_merges_the_files_it_downloaded(
    download, run, returncode, left, tmp_path
):
    target = str(tmp_path)
    video = MagicMock(title="title", subtype="mp4")
    audio = MagicMock(title="title", subtype="webm")

    def write(stream, target, filename):
        with open(os.path.join(target, filename), "wb") as fh:
            fh.write(b"media")

    def merge(command):
        assert os.path.isfile(command[2])
        assert os.path.isfile(command[4])
        with open(command[-1], "wb") as fh:
            fh.write(b"merged")
        return MagicMock(returncode=returncode)

    download.side_effect = write
    run.side_effect = merge

    if returncode:
        with pytest.raises(PytubeError):
            cli._ffmpeg_downloader(audio, video, target)
    else:
        cli._ffmpeg_downloader(audio, video, target)

    # The two parts go only once they are inside the merged file.
    expected = {"a": "title_audio_0.webm", "v": "title_video_0.mp4"}
    merged = [] if returncode else ["title.mp4"]
    assert sorted(os.listdir(target)) == merged + [expected[part] for part in left]


@pytest.mark.parametrize("appears, stops", [
    (False, 0), (False, 1), (False, KeyboardInterrupt), (True, 0), (True, 1),
])
@mock.patch("pytube.cli.subprocess.run")
@mock.patch("pytube.cli._download")
def test_ffmpeg_downloader_only_places_a_whole_file(
    download, run, appears, stops, tmp_path
):
    target = str(tmp_path)
    video = MagicMock(title="title", subtype="mp4")
    audio = MagicMock(title="title", subtype="webm")
    final = tmp_path / "title.mp4"

    def write(stream, target, filename):
        with open(os.path.join(target, filename), "wb") as fh:
            fh.write(b"media")

    def merge(command):
        with open(command[-1], "wb") as fh:
            fh.write(b"merged" if stops == 0 else b"half")
        if appears:  # someone else's file, made while ffmpeg ran
            final.write_bytes(b"someone else's")
        if stops is KeyboardInterrupt:
            raise KeyboardInterrupt
        return MagicMock(returncode=stops)

    download.side_effect = write
    run.side_effect = merge

    if stops:
        with pytest.raises(PytubeError if stops == 1 else KeyboardInterrupt):
            cli._ffmpeg_downloader(audio, video, target)
    else:
        cli._ffmpeg_downloader(audio, video, target)

    placed = final.read_bytes() if final.exists() else None
    if appears:
        assert placed == b"someone else's"
    else:
        assert placed == (b"merged" if stops == 0 else None)
    assert not list(tmp_path.glob(".pytube-merge-*"))
    merged = placed == b"merged"
    assert (tmp_path / "title_video_0.mp4").exists() is not merged


@mock.patch("pytube.cli.subprocess.run")
@mock.patch("pytube.cli._download")
def test_ffmpeg_downloader_replaces_nothing(download, run, tmp_path):
    (tmp_path / "title.mp4").write_bytes(b"an earlier file")
    video = MagicMock(title="title", subtype="mp4")

    cli._ffmpeg_downloader(video, video, str(tmp_path))

    download.assert_not_called()
    run.assert_not_called()
    assert (tmp_path / "title.mp4").read_bytes() == b"an earlier file"
