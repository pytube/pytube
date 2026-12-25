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

To avoid leaving a partial file behind if a download is interrupted or stops
early, pass ``atomic=True``. For :class:`Stream <pytube.Stream>`, pytube
downloads into a unique temporary file in the target directory, verifies the
downloaded byte count when ``filesize`` is known, preserves existing
destination mode bits on overwrite (not POSIX ACLs), and replaces the output
path only on completion. :class:`MergedStream <pytube.MergedStream>` always merges in a
temporary directory and replaces the output path only after FFmpeg succeeds::

    >>> stream.download(atomic=True)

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
it has to return a token YouTube accepts for the video. ``WEB`` can't be used
instead: its SABR urls need the ``n`` parameter deciphered with base.js, which
takes a JavaScript runtime pytube doesn't have.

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
