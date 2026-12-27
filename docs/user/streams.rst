.. _streams:

Working with Streams and StreamQuery
====================================

The next section will explore the various options available for working with
media streams, but before we can dive in, we need to review a new-ish streaming
technique adopted by YouTube. It assumes that you have already created a
YouTube object in your code called "yt".

DASH vs Progressive Streams
---------------------------

Begin by running the following to list all streams::

    >>> yt.streams
    [<Stream: itag="18" mime_type="video/mp4" res="360p" fps="30fps" vcodec="avc1.42001E" acodec="mp4a.40.2" progressive="True" type="video">,
    <Stream: itag="22" mime_type="video/mp4" res="720p" fps="30fps" vcodec="avc1.64001F" acodec="mp4a.40.2" progressive="True" type="video">,
    <Stream: itag="137" mime_type="video/mp4" res="1080p" fps="30fps" vcodec="avc1.640028" progressive="False" type="video">,
    ...
    <Stream: itag="250" mime_type="audio/webm" abr="70kbps" acodec="opus" progressive="False" type="audio">,
    <Stream: itag="251" mime_type="audio/webm" abr="160kbps" acodec="opus" progressive="False" type="audio">]


You may notice that some streams listed have both a video codec and audio
codec, while others have just video or just audio, this is a result of YouTube
supporting a streaming technique called Dynamic Adaptive Streaming over HTTP
(DASH).

In the context of pytube, the implications are for the highest quality streams;
you now need to download both the audio and video tracks and then post-process
them with software like FFmpeg to merge them.

The legacy streams that contain the audio and video in a single file (referred
to as "progressive download") are only available for resolutions 720p and
below, and for many videos not at all.

:meth:`get_highest_resolution() <pytube.query.StreamQuery.get_highest_resolution>`,
:meth:`get_lowest_resolution() <pytube.query.StreamQuery.get_lowest_resolution>`
and :meth:`get_by_resolution() <pytube.query.StreamQuery.get_by_resolution>`
take care of this. They return a progressive stream when there is one, and
otherwise a :class:`MergedStream <pytube.MergedStream>`, whose ``download()``
fetches the video and audio streams and merges them into one file with
FFmpeg::

    >>> yt.streams.get_highest_resolution()
    <MergedStream: video itag="137" res="1080p" audio itag="140" abr="128kbps" container="mp4">
    >>> yt.streams.get_highest_resolution().download()

FFmpeg has to be installed and on your ``PATH``; otherwise ``download()``
raises :class:`FFmpegNotFound <pytube.exceptions.FFmpegNotFound>` and nothing
is downloaded.

All three return ``None`` when there is no matching stream, for example when
``get_by_resolution()`` is asked for a resolution the video doesn't have, so
check the result before downloading::

    >>> stream = yt.streams.get_by_resolution('1080p')
    >>> if stream is not None:
    ...     stream.download()

The three also take ``progressive=False``, which returns the best video-only
(adaptive) :class:`Stream <pytube.Stream>` instead of a merged one, with no audio
and no need for FFmpeg. ``get_highest_resolution()`` takes a ``mime_type`` too,
to pick among the streams of one type::

    >>> yt.streams.get_highest_resolution(progressive=False)
    <Stream: itag="137" mime_type="video/mp4" res="1080p" fps="30fps" vcodec="avc1.640028" progressive="False" type="video">
    >>> yt.streams.get_highest_resolution(mime_type='video/webm')
    <MergedStream: video itag="248" res="1080p" audio itag="251" abr="160kbps" container="webm">

A download that fails or is cut off leaves no file behind, whether or not its
size is known, and it has to be started again. pytube writes into a temporary
``.part`` file next to the destination and moves it into place only once all of
it has arrived, so a file already there stays until then. A process that is
killed outright can leave that hidden ``.pytube-*.part`` file.

With :meth:`Stream.download <pytube.Stream.download>` a symlink at the path is
written through and a read-only file is refused; ``atomic=True`` replaces either
one. A pipe or device at the path is written to as the bytes arrive.
:class:`MergedStream <pytube.MergedStream>` merges in a temporary directory and
replaces the output path only after FFmpeg succeeds: it replaces a symlink
itself and refuses a read-only file, with or without ``atomic=True``.

``stream_to_buffer()`` and ``iter_chunks()`` hand over the bytes as they arrive,
so if they raise, discard what you already have. Unlike ``download()`` they
don't compare the byte count with the stream's ``filesize`` afterwards.

A SABR stream YouTube gave no size for is whole once its last numbered segment
has arrived. A direct stream whose size neither the server nor the url has said
is whole once an answer arrives in full holding less than was asked for, and the
server then has nothing more. One that stops any other way raises
:class:`UnconfirmedDownload <pytube.exceptions.UnconfirmedDownload>`, a
subclass of ``MaxRetriesExceeded``. This includes the rare stream that ends
exactly where a request does, which looks the same as one cut off there. A 404
part way through reaches ``iter_chunks()`` as an ``HTTPError``. There is no
resuming.

Filtering Streams
=================

Pytube has built-in functionality to filter the streams available in a YouTube
object with the .filter() method. You can pass it a number of different keyword
arguments, so let's review some of the different options you're most likely to
use. For a complete list of available properties to filter on, you can view the
API documentation here: :meth:`pytube.StreamQuery.filter`.

Filtering by streaming method
-----------------------------

As mentioned before, progressive streams have the video and audio in a single
file, but typically do not provide the highest quality media; meanwhile,
adaptive streams split the video and audio tracks but can provide much higher
quality. Pytube makes it easy to filter based on the type of stream that you're
interested.

For example, you can filter to only progressive streams with the following::

    >>> yt.streams.filter(progressive=True)
    [<Stream: itag="18" mime_type="video/mp4" res="360p" fps="30fps" vcodec="avc1.42001E" acodec="mp4a.40.2" progressive="True" type="video">,
    <Stream: itag="22" mime_type="video/mp4" res="720p" fps="30fps" vcodec="avc1.64001F" acodec="mp4a.40.2" progressive="True" type="video">]

Conversely, if you only want to see the DASH streams (also referred to as
"adaptive") you can do::

    >>> yt.streams.filter(adaptive=True)
    [<Stream: itag="137" mime_type="video/mp4" res="1080p" fps="30fps" vcodec="avc1.640028" progressive="False" type="video">,
    <Stream: itag="248" mime_type="video/webm" res="1080p" fps="30fps" vcodec="vp9" progressive="False" type="video">,
    <Stream: itag="399" mime_type="video/mp4" res="None" fps="30fps" vcodec="av01.0.08M.08" progressive="False" type="video">,
    ...
    <Stream: itag="250" mime_type="audio/webm" abr="70kbps" acodec="opus" progressive="False" type="audio">,
    <Stream: itag="251" mime_type="audio/webm" abr="160kbps" acodec="opus" progressive="False" type="audio">]

Filtering for audio-only streams
--------------------------------

To query the streams that contain only the audio track::

    >>> yt.streams.filter(only_audio=True)
    [<Stream: itag="140" mime_type="audio/mp4" abr="128kbps" acodec="mp4a.40.2" progressive="False" type="audio">,
    <Stream: itag="249" mime_type="audio/webm" abr="50kbps" acodec="opus" progressive="False" type="audio">,
    <Stream: itag="250" mime_type="audio/webm" abr="70kbps" acodec="opus" progressive="False" type="audio">,
    <Stream: itag="251" mime_type="audio/webm" abr="160kbps" acodec="opus" progressive="False" type="audio">]

Dubbed audio tracks and DRC audio
---------------------------------

Some videos are dubbed: they have an audio stream, with the same itag, for each
language. Audio streams also come with and without dynamic range compression
(DRC). Streams say which they are with ``is_drc``, ``audio_track_name``
(``"Spanish"``), ``audio_track_name_regionalized`` (``"Spanish (Latin
America)"``, or ``"English (US) original"``), ``audio_track_language_id``
(``"es"``), ``audio_track_language_id_regionalized`` (``"es-US"``),
``includes_multiple_audio_tracks`` and ``is_default_audio_track``, which is
true for the original track::

    >>> yt.streams.filter(only_audio=True, is_drc=False, audio_track_name='Spanish')
    >>> yt.streams.get_extra_audio_track_by_name('Spanish').get_audio_only()
    >>> yt.streams.get_default_audio_track()  # without the dubbed audio streams
    >>> yt.streams.get_extra_audio_track()    # only the dubbed audio streams, or None

``get_audio_only()`` and ``get_by_itag()`` prefer the original track without DRC
when several streams share an itag. Streams of a video with a single audio track
have no track names, and ``is_default_audio_track`` is true. ``Stream`` also has
``xtags``, ``width``, ``height``, ``durationMs`` and ``last_Modified``.

Filtering for MP4 streams
-------------------------

To query only streams in the MP4 format::

    >>> yt.streams.filter(file_extension='mp4')
    [<Stream: itag="18" mime_type="video/mp4" res="360p" fps="30fps" vcodec="avc1.42001E" acodec="mp4a.40.2" progressive="True" type="video">,
    <Stream: itag="22" mime_type="video/mp4" res="720p" fps="30fps" vcodec="avc1.64001F" acodec="mp4a.40.2" progressive="True" type="video">,
    <Stream: itag="137" mime_type="video/mp4" res="1080p" fps="30fps" vcodec="avc1.640028" progressive="False" type="video">,
    ...
    <Stream: itag="394" mime_type="video/mp4" res="None" fps="30fps" vcodec="av01.0.00M.08" progressive="False" type="video">,
    <Stream: itag="140" mime_type="audio/mp4" abr="128kbps" acodec="mp4a.40.2" progressive="False" type="audio">]

InnerTube Client Selection and Fallback Order
---------------------------------------------

By default, pytube uses the ``VISION_OS`` InnerTube client, which returns
adaptive streams with direct URLs that download without a PO token.

Live testing of all 16 built-in clients (December 2026) shows the following
recommended order (also recorded as
``pytube.innertube.RECOMMENDED_FALLBACK_ORDER``):

1. ``VISION_OS``: returns ``OK`` with direct adaptive URLs (downloads ``HTTP 200``).
2. ``ANDROID_VR``: returns ``OK`` with direct URLs including progressive streams,
   but downloads return ``HTTP 403`` without a PO token.
3. ``IOS``: returns ``OK`` with SABR-only metadata (no direct format URLs);
   see :ref:`sabr` below.

To opt into fallback clients per ``YouTube`` instance, set
``yt.fallback_clients`` (and pass ``po_token_verifier`` if your fallback
client requires a PO token)::

    >>> yt = YouTube(url, po_token_verifier=my_po_token_verifier)
    >>> yt.fallback_clients = ['ANDROID_VR']

.. _js:

Clients that need deciphering (``pytube[js]``)
----------------------------------------------

``WEB``, ``MWEB``, ``TV``, ``TV_SIMPLY`` and ``WEB_SAFARI`` (and the other
clients not listed above) get stream urls whose signature and ``n``
parameter are computed by YouTube's player JavaScript. pytube's core stays
free of dependencies and does not run it. To decipher them, install the
extra::

    $ pip install "pytube[js]"

It installs `yt-dlp-ejs <https://github.com/yt-dlp/ejs>`_ (Unlicense, with MIT
and ISC parts), the solver yt-dlp uses. You also need one JavaScript runtime
on the ``PATH``: ``node`` (22 or later), ``deno`` (2.3 or later), ``bun`` or
``quickjs``, looked up in that order. Node and Bun are tested; deno and
quickjs are the solver's documented runtimes but unchecked here. Without the
extra, or without a runtime, pytube falls back to its own Python deciphering,
which only older players work with. When that fails too, it raises
:class:`JSSolverUnavailable <pytube.exceptions.JSSolverUnavailable>` (an
``ExtractError``) that says what to install; nothing else changes.

These clients send the player's ``signatureTimestamp`` (also available as
``YouTube.signature_timestamp``). ``YouTube.server_abr_streaming_url`` and
``YouTube.video_playback_ustreamer_config`` return what a SABR download uses.
Live results (26 Dec 2026, no PO token): ``TV``, ``TV_SIMPLY`` and
``WEB_SAFARI`` return streams, but googlevideo answers ``HTTP 403`` to every
one of them, direct or SABR, as it does for ``WEB``. They only download with
a PO token your ``po_token_verifier`` supplies, so none is a default
fallback.

If a client's answer has no ``streamingData`` (a bot check, say), the
clients in ``YouTube.fallback_clients`` are tried in turn.

.. _sabr:

Streams served through SABR
---------------------------

Some clients (``IOS``, for one) get no direct URLs. YouTube gives them a
"server ABR" (SABR) endpoint instead, which pytube talks to the way
YouTube's own player does. Those formats show up in ``yt.streams`` as
usual, flagged with ``stream.is_sabr`` (their ``url`` is ``None``), and
``download()``, ``stream_to_buffer()``, progress and complete callbacks,
``atomic=True`` and merged video+audio streams all work on them::

    >>> yt = YouTube(url, client='IOS')
    >>> stream = yt.streams.get_audio_only()
    >>> stream.is_sabr
    True
    >>> stream.download()

The downloaded file is identical to what a direct URL gives. There is one
catch. For nearly every video, YouTube lets a client without a PO token have
only the first minute or so of each stream over SABR, then reports that stream
protection isn't satisfied and stops sending media. pytube raises
:class:`SABRAttestationRequired <pytube.exceptions.SABRAttestationRequired>`
when that happens; a ``po_token_verifier`` is passed on to SABR requests, but
it has to return a token YouTube accepts for the video. A token is tied to the
kind of client it was made for (one from a web browser is no use to ``IOS``),
and often to the video too. pytube doesn't make tokens. If you don't need a
particular client, leave ``client`` alone: the default one gives direct URLs,
which download in full without a token. The web clients' SABR urls also need
their ``n`` parameter deciphered with base.js; with the ``pytube[js]`` extra
(see :ref:`js`) pytube does that.

The SABR exceptions all derive from
:class:`SABRError <pytube.exceptions.SABRError>`.

Downloading Streams
===================

After you've selected the :class:`Stream <pytube.Stream>` you're interested,
you're ready to interact with it. At this point, you can query information
about the stream, such as its filesize, whether the stream is adaptive, and
more. You can also use the download method to save the file::

    >>> stream = yt.streams.get_by_itag(140)
    >>> stream.download()

Which itags a video has depends on the video and on the client pytube asks
for it with, so :meth:`get_by_itag() <pytube.query.StreamQuery.get_by_itag>`
returns ``None`` for one that isn't there.

The download method has a number of different useful arguments, which are
documented in the API reference here: :meth:`pytube.Stream.download`.

To stop a download from outside, for instance from a GUI, pass an
``interrupt_checker``: a function that is asked before each chunk is written,
which is at most 1 MiB with one. When it returns ``True`` the download stops,
the partly written file is removed, ``on_complete`` is not called and
``download()`` returns ``None``::

    >>> cancelled = False
    >>> path = stream.download(interrupt_checker=lambda: cancelled)

To process the bytes yourself, :meth:`iter_chunks() <pytube.Stream.iter_chunks>`
yields them without writing a file, calling the progress callback as it goes.
:class:`Buffer <pytube.Buffer>` collects a stream (or a text, such as captions)
in memory, to pipe it on::

    >>> from pytube import Buffer
    >>> buffer = Buffer()
    >>> buffer.download_in_buffer(yt.streams.get_audio_only())
    >>> buffer.redirect_to_stdout()  # python script.py | ffplay -i -

Downloads that are given ``max_retries`` also try again after a 5xx error from
the server, and keep the bytes that arrived before a connection closed early.
