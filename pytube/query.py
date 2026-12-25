"""This module provides a query interface for media streams and captions."""
from collections.abc import Callable, Mapping, Sequence

from pytube import Caption, Stream
from pytube.helpers import deprecated
from pytube.merged_stream import MergedStream


def _rank(stream: Stream) -> tuple[bool, bool]:
    """Orders streams of one itag: the original track, not DRC, is highest."""
    return (not stream.is_drc, stream.is_default_audio_track)


def _top_audio(audio: "StreamQuery") -> Stream | None:
    """The best ranked of the highest bitrate streams, audio being by abr."""
    best = audio.last()
    if best is None:
        return None
    # Reversed, so of equal rank the last one is chosen, as it always was.
    return max(reversed([s for s in audio if s.abr == best.abr]), key=_rank)


class StreamQuery(Sequence):
    """Interface for querying the available media streams."""

    def __init__(self, fmt_streams):
        """Construct a :class:`StreamQuery <StreamQuery>`.

        param list fmt_streams:
            list of :class:`Stream <Stream>` instances.
        """
        self.fmt_streams = fmt_streams
        # The same itag is also served as DRC audio and as each dubbed track,
        # so the plain original one is kept. Otherwise the last one wins.
        self.itag_index: dict[int, Stream] = {}
        for s in fmt_streams:
            kept = self.itag_index.get(int(s.itag))
            if kept is None or _rank(s) >= _rank(kept):
                self.itag_index[int(s.itag)] = s

    def filter(
        self,
        fps=None,
        res=None,
        resolution=None,
        mime_type=None,
        type=None,
        subtype=None,
        file_extension=None,
        abr=None,
        bitrate=None,
        video_codec=None,
        audio_codec=None,
        only_audio=None,
        only_video=None,
        progressive=None,
        adaptive=None,
        is_dash=None,
        custom_filter_functions=None,
        is_drc=None,
        audio_track_name=None,
    ):
        """Apply the given filtering criterion.

        :param fps:
            (optional) The frames per second.
        :type fps:
            int or None

        :param resolution:
            (optional) Alias to ``res``.
        :type res:
            str or None

        :param res:
            (optional) The video resolution.
        :type resolution:
            str or None

        :param mime_type:
            (optional) Two-part identifier for file formats and format contents
            composed of a "type", a "subtype".
        :type mime_type:
            str or None

        :param type:
            (optional) Type part of the ``mime_type`` (e.g.: audio, video).
        :type type:
            str or None

        :param subtype:
            (optional) Sub-type part of the ``mime_type`` (e.g.: mp4, mov).
        :type subtype:
            str or None

        :param file_extension:
            (optional) Alias to ``sub_type``.
        :type file_extension:
            str or None

        :param abr:
            (optional) Average bitrate (ABR) refers to the average amount of
            data transferred per unit of time (e.g.: 64kbps, 192kbps).
        :type abr:
            str or None

        :param bitrate:
            (optional) Alias to ``abr``.
        :type bitrate:
            str or None

        :param video_codec:
            (optional) Video compression format.
        :type video_codec:
            str or None

        :param audio_codec:
            (optional) Audio compression format.
        :type audio_codec:
            str or None

        :param bool progressive:
            Excludes adaptive streams (one file contains both audio and video
            tracks).

        :param bool adaptive:
            Excludes progressive streams (audio and video are on separate
            tracks).

        :param bool is_dash:
            Include/exclude dash streams.

        :param bool only_audio:
            Excludes streams with video tracks.

        :param bool only_video:
            Excludes streams with audio tracks.

        :param custom_filter_functions:
            (optional) Interface for defining complex filters without
            subclassing.
        :type custom_filter_functions:
            list or None

        :param bool is_drc:
            Include only (True) or exclude (False) streams with dynamic
            range compression.

        :param str audio_track_name:
            (optional) The name of an audio track of a dubbed video, such as
            ``"Spanish"`` or ``"Spanish (Latin America)"``, in either form
            and in any case. Streams without audio tracks don't match.
        :type audio_track_name:
            str or None

        """
        filters = []
        if res or resolution:
            if isinstance(res, str) or isinstance(resolution, str):
                filters.append(lambda s: s.resolution == (res or resolution))
            elif isinstance(res, list) or isinstance(resolution, list):
                filters.append(lambda s: s.resolution in (res or resolution))

        if fps:
            filters.append(lambda s: s.fps == fps)

        if mime_type:
            filters.append(lambda s: s.mime_type == mime_type)

        if type:
            filters.append(lambda s: s.type == type)

        if subtype or file_extension:
            filters.append(lambda s: s.subtype == (subtype or file_extension))

        if abr or bitrate:
            filters.append(lambda s: s.abr == (abr or bitrate))

        if video_codec:
            filters.append(lambda s: s.video_codec == video_codec)

        if audio_codec:
            filters.append(lambda s: s.audio_codec == audio_codec)

        if only_audio:
            filters.append(
                lambda s: (
                    s.includes_audio_track and not s.includes_video_track
                ),
            )

        if only_video:
            filters.append(
                lambda s: (
                    s.includes_video_track and not s.includes_audio_track
                ),
            )

        if progressive:
            filters.append(lambda s: s.is_progressive)

        if adaptive:
            filters.append(lambda s: s.is_adaptive)

        if custom_filter_functions:
            filters.extend(custom_filter_functions)

        if is_dash is not None:
            filters.append(lambda s: s.is_dash == is_dash)

        if is_drc is not None:
            filters.append(lambda s: s.is_drc == is_drc)

        if audio_track_name:
            wanted = audio_track_name.lower()
            filters.append(
                lambda s: wanted in (
                    (s.audio_track_name or '').lower(),
                    (s.audio_track_name_regionalized or '').lower(),
                )
            )

        return self._filter(filters)

    def _filter(self, filters: list[Callable]) -> "StreamQuery":
        fmt_streams = self.fmt_streams
        for filter_lambda in filters:
            fmt_streams = filter(filter_lambda, fmt_streams)
        return StreamQuery(list(fmt_streams))

    def order_by(self, attribute_name: str) -> "StreamQuery":
        """Apply a sort order. Filters out stream the do not have the attribute.

        :param str attribute_name:
            The name of the attribute to sort by.
        """
        has_attribute = [
            s
            for s in self.fmt_streams
            if getattr(s, attribute_name) is not None
        ]
        # Check that the attributes have string values.
        if has_attribute and isinstance(
            getattr(has_attribute[0], attribute_name), str
        ):
            # Try to return a StreamQuery sorted by the integer representations
            # of the values.
            try:
                return StreamQuery(
                    sorted(
                        has_attribute,
                        key=lambda s: int(
                            "".join(
                                filter(str.isdigit, getattr(s, attribute_name))
                            )
                        ),  # type: ignore  # noqa: E501
                    )
                )
            except ValueError:
                pass

        return StreamQuery(
            sorted(has_attribute, key=lambda s: getattr(s, attribute_name))
        )

    def desc(self) -> "StreamQuery":
        """Sort streams in descending order.

        :rtype: :class:`StreamQuery <StreamQuery>`

        """
        return StreamQuery(self.fmt_streams[::-1])

    def asc(self) -> "StreamQuery":
        """Sort streams in ascending order.

        :rtype: :class:`StreamQuery <StreamQuery>`

        """
        return self

    def get_by_itag(self, itag: int) -> Stream | None:
        """Get the corresponding :class:`Stream <Stream>` for a given itag.

        :param int itag:
            YouTube format identifier code.
        :rtype: :class:`Stream <Stream>` or None
        :returns:
            The :class:`Stream <Stream>` matching the given itag or None if
            not found.

        """
        return self.itag_index.get(int(itag))

    def get_by_resolution(
        self, resolution: str, progressive: bool = True
    ) -> Stream | MergedStream | None:
        """Get the corresponding :class:`Stream <Stream>` for a given resolution.

        A progressive mp4 stream is returned when there is one. Otherwise a
        :class:`MergedStream <pytube.MergedStream>` of the video-only stream
        at that resolution and an audio stream, which needs ffmpeg to
        download.

        :param str resolution:
            Video resolution i.e. "720p", "480p", "360p", "240p", "144p"
        :param bool progressive:
            (optional) Pass False to get the video-only (adaptive) stream
            at that resolution instead, which has no audio and needs no
            ffmpeg. Defaults to True.
        :rtype: :class:`Stream <Stream>`, :class:`MergedStream
            <pytube.MergedStream>` or None
        :returns:
            The stream at the given resolution, or None if not found.

        """
        if progressive:
            found = self.filter(
                progressive=True, subtype="mp4", resolution=resolution
            ).first()
            if found:
                return found
        return self._adaptive(
            self.filter(adaptive=True, only_video=True, resolution=resolution),
            merge=progressive,
        )

    def get_lowest_resolution(
        self, progressive: bool = True
    ) -> Stream | MergedStream | None:
        """Get the lowest resolution stream with both video and audio.

        The lowest resolution progressive mp4 stream when there is one.
        Otherwise a :class:`MergedStream <pytube.MergedStream>` of the lowest
        resolution video-only stream and an audio stream, which needs ffmpeg
        to download.

        :param bool progressive:
            (optional) Pass False to get the lowest resolution video-only
            (adaptive) stream instead, which has no audio and needs no
            ffmpeg. Defaults to True.
        :rtype: :class:`Stream <Stream>`, :class:`MergedStream
            <pytube.MergedStream>` or None
        :returns:
            The stream, or None if there is no video.

        """
        if progressive:
            found = (
                self.filter(progressive=True, subtype="mp4")
                .order_by("resolution")
                .first()
            )
            if found:
                return found
        videos = self.filter(adaptive=True, only_video=True).order_by(
            "resolution"
        )
        if not videos:
            return None
        lowest = videos.first().resolution
        return self._adaptive(videos.filter(resolution=lowest), merge=progressive)

    def get_highest_resolution(
        self, progressive: bool = True, mime_type: str | None = None
    ) -> Stream | MergedStream | None:
        """Get the highest resolution stream with both video and audio.

        The highest resolution progressive stream when there is one.
        Otherwise, as when YouTube only serves video and audio separately, a
        :class:`MergedStream <pytube.MergedStream>` of the highest resolution
        video-only stream and the best matching audio stream. Its
        ``download()`` merges them with ffmpeg, and raises
        :class:`FFmpegNotFound <pytube.exceptions.FFmpegNotFound>` if ffmpeg
        isn't installed.

        :param bool progressive:
            (optional) Pass False to get the highest resolution video-only
            (adaptive) stream instead, which has no audio and needs no
            ffmpeg. Defaults to True.
        :param str mime_type:
            (optional) Only consider streams of this mime type, such as
            ``"video/webm"``.
        :rtype: :class:`Stream <Stream>`, :class:`MergedStream
            <pytube.MergedStream>` or None
        :returns:
            The stream, or None if there is no video.

        """
        if progressive:
            found = (
                self.filter(progressive=True, mime_type=mime_type)
                .order_by("resolution")
                .last()
            )
            if found:
                return found
        videos = self.filter(
            adaptive=True, only_video=True, mime_type=mime_type
        ).order_by("resolution")
        if not videos:
            return None
        highest = videos.last().resolution
        return self._adaptive(videos.filter(resolution=highest), merge=progressive)

    def _adaptive(
        self, videos: "StreamQuery", merge: bool
    ) -> Stream | MergedStream | None:
        """The best of the video-only streams, merged with audio if asked."""
        if merge:
            return self._merged(videos)
        return self._best_video(videos)

    @staticmethod
    def _best_video(videos: "StreamQuery") -> Stream | None:
        """The best of the video-only streams of one resolution.

        mp4 is preferred, so a merged file is an mp4, then the higher frame
        rate, then H.264 (avc1), which plays almost everywhere.
        """
        if not videos:
            return None
        return max(
            videos,
            key=lambda s: (
                s.subtype == "mp4",
                getattr(s, "fps", 0) or 0,
                (s.video_codec or "").startswith("avc1"),
            ),
        )

    def _merged(self, videos: "StreamQuery") -> MergedStream | None:
        """Pair the best of the given video-only streams with an audio stream.

        The video is the :meth:`_best_video`. The audio is the highest
        bitrate audio stream in the same container, or in any container if
        there is none.
        """
        video = self._best_video(videos)
        if video is None:
            return None
        audio = self.get_audio_only(video.subtype) or _top_audio(
            self.filter(only_audio=True).order_by("abr")
        )
        if audio is None:
            return None
        return MergedStream(video_stream=video, audio_stream=audio)

    def get_audio_only(self, subtype: str = "mp4") -> Stream | None:
        """Get highest bitrate audio stream for given codec (defaults to mp4)

        Of the streams with that bitrate, the original audio track without
        dynamic range compression is preferred over dubbed tracks and DRC
        streams.

        :param str subtype:
            Audio subtype, defaults to mp4
        :rtype: :class:`Stream <Stream>` or None
        :returns:
            The :class:`Stream <Stream>` matching the given itag or None if
            not found.
        """
        return _top_audio(
            self.filter(only_audio=True, subtype=subtype).order_by("abr")
        )

    def _audio_tracks_by_default(self) -> tuple[list[Stream], list[Stream]]:
        """The audio-track streams that are of the default track, and not."""
        tracked = [s for s in self.fmt_streams if s.includes_multiple_audio_tracks]
        # The original track is the default, if any says so, since YouTube
        # marks as default the track in the viewer's language.
        if any(s.is_default_audio_track for s in tracked):
            default = [s for s in tracked if s.is_default_audio_track]
            extra = [s for s in tracked if not s.is_default_audio_track]
        else:
            # No original here (the set was filtered): a track that says it is
            # dubbed stays extra, and audioIsDefault only decides for the rest.
            default = [
                s for s in tracked
                if s._audio_content is None and s._audio_is_default
            ]
            kept = {id(s) for s in default}
            extra = [s for s in tracked if id(s) not in kept]
        return default, extra

    def get_default_audio_track(self) -> "StreamQuery":
        """Leave out the audio streams of dubbed tracks, keeping the default.

        The default track is the original one. Streams that have no audio
        track information (all video streams, and every stream of a video
        with a single audio track) are kept.

        :rtype: :class:`StreamQuery <StreamQuery>`
        """
        _, extra = self._audio_tracks_by_default()
        dropped = {id(s) for s in extra}
        return StreamQuery([s for s in self.fmt_streams if id(s) not in dropped])

    def get_extra_audio_track(self) -> "StreamQuery | None":
        """Get the audio streams of the dubbed tracks, not the default one.

        :rtype: :class:`StreamQuery <StreamQuery>` or None
        :returns:
            The streams, or None if the video has a single audio track.
        """
        _, extra = self._audio_tracks_by_default()
        return StreamQuery(extra) if extra else None

    def get_extra_audio_track_by_name(
        self, audio_track_name: str
    ) -> "StreamQuery | None":
        """Get the audio streams of the dubbed track with the given name.

        :param str audio_track_name:
            The track's name, such as ``"Spanish"`` or ``"Spanish (Latin
            America)"``, in any case.
        :rtype: :class:`StreamQuery <StreamQuery>` or None
        :returns:
            The streams, or None if there is no such track.
        """
        extra = self.get_extra_audio_track()
        if extra is None:
            return None
        named = extra.filter(audio_track_name=audio_track_name)
        return named if named else None

    def otf(self, is_otf: bool = False) -> "StreamQuery":
        """Filter stream by OTF, useful if some streams have 404 URLs

        :param bool is_otf: Set to False to retrieve only non-OTF streams
        :rtype: :class:`StreamQuery <StreamQuery>`
        :returns: A StreamQuery object with otf filtered streams
        """
        return self._filter([lambda s: s.is_otf == is_otf])

    def first(self) -> Stream | None:
        """Get the first :class:`Stream <Stream>` in the results.

        :rtype: :class:`Stream <Stream>` or None
        :returns:
            the first result of this query or None if the result doesn't
            contain any streams.

        """
        try:
            return self.fmt_streams[0]
        except IndexError:
            return None

    def last(self):
        """Get the last :class:`Stream <Stream>` in the results.

        :rtype: :class:`Stream <Stream>` or None
        :returns:
            Return the last result of this query or None if the result
            doesn't contain any streams.

        """
        try:
            return self.fmt_streams[-1]
        except IndexError:
            pass

    @deprecated("Get the size of this list directly using len()")
    def count(self, value: str | None = None) -> int:  # pragma: no cover
        """Get the count of items in the list.

        :rtype: int
        """
        if value:
            return self.fmt_streams.count(value)

        return len(self)

    @deprecated("This object can be treated as a list, all() is useless")
    def all(self) -> list[Stream]:  # pragma: no cover
        """Get all the results represented by this query as a list.

        :rtype: list

        """
        return self.fmt_streams

    def __getitem__(self, i: slice | int):
        return self.fmt_streams[i]

    def __len__(self) -> int:
        return len(self.fmt_streams)

    def __repr__(self) -> str:
        return f"{self.fmt_streams}"


class CaptionQuery(Mapping):
    """Interface for querying the available captions."""

    def __init__(self, captions: list[Caption]):
        """Construct a :class:`Caption <Caption>`.

        param list captions:
            list of :class:`Caption <Caption>` instances.

        """
        self.lang_code_index = {c.code: c for c in captions}

    @deprecated(
        "This object can be treated as a dictionary, i.e. captions['en']"
    )
    def get_by_language_code(
        self, lang_code: str
    ) -> Caption | None:  # pragma: no cover
        """Get the :class:`Caption <Caption>` for a given ``lang_code``.

        :param str lang_code:
            The code that identifies the caption language.
        :rtype: :class:`Caption <Caption>` or None
        :returns:
            The :class:`Caption <Caption>` matching the given ``lang_code`` or
            None if it does not exist.
        """
        return self.lang_code_index.get(lang_code)

    @deprecated("This object can be treated as a dictionary")
    def all(self) -> list[Caption]:  # pragma: no cover
        """Get all the results represented by this query as a list.

        :rtype: list

        """
        return list(self.lang_code_index.values())

    def __getitem__(self, i: str):
        return self.lang_code_index[i]

    def __len__(self) -> int:
        return len(self.lang_code_index)

    def __iter__(self):
        return iter(self.lang_code_index.values())

    def __repr__(self) -> str:
        return f"{self.lang_code_index}"
