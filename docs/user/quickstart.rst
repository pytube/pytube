.. _quickstart:

Quickstart
==========

This guide will walk you through the basic usage of pytube.

Let's get started with some examples.

Downloading a Video
-------------------

Downloading a video from YouTube with pytube is incredibly easy.

Begin by importing the YouTube class::

    >>> from pytube import YouTube

Now, let's try to download a video. For this example, let's take something
like the YouTube Rewind video for 2019::

    >>> yt = YouTube('http://youtube.com/watch?v=2lAe1cqCOXo')

Now, we have a :class:`YouTube <pytube.YouTube>` object called ``yt``.

The pytube API makes all information intuitive to access. For example, this is
how you would get the video's title::

    >>> yt.title
    YouTube Rewind 2019: For the Record | #YouTubeRewind

And this would be how you would get the thumbnail url::

    >>> yt.thumbnail_url
    'https://i.ytimg.com/vi/2lAe1cqCOXo/maxresdefault.jpg'

Neat, right? For advanced use cases, you can provide some additional arguments
when you create a YouTube object::

    >>> yt = YouTube(
            'http://youtube.com/watch?v=2lAe1cqCOXo',
            on_progress_callback=progress_func,
            on_complete_callback=complete_func,
            proxies=my_proxies,
            use_oauth=False,
            allow_oauth_cache=True,
            client='VISION_OS',
            po_token_verifier=my_po_token_verifier,
        )

When instantiating a YouTube object, these named arguments can be passed in to
improve functionality. 

The on_progress_callback function will run whenever a chunk is downloaded from
a video, and is called with three arguments: the stream, the data chunk, and
the bytes remaining in the video. This could be used, for example, to display a
progress bar.

The on_complete_callback function will run after a video has been fully
downloaded, and is called with two arguments: the stream and the file path.
This could be used, for example, to perform post-download processing on a video
like trimming the length of it.

The use_oauth and allow_oauth_cache flags allow you to authorize pytube to
interact with YouTube using your account, and can be used to bypass age
restrictions or access private videos and playlists. If allow_oauth_cache is
set to True, you should only be prompted to do so once, after which point
pytube will cache the tokens it needs to act on your behalf. Otherwise, you
will be prompted again for each action that requires you to be authenticated.

To store cached OAuth tokens outside the package directory (for example, in
frozen apps built with PyInstaller or py2exe), set the
``PYTUBE_OAUTH_CACHE_DIR`` environment variable or pass ``cache_dir`` to
``InnerTube``. Cache directories are created with mode ``0700``, token files
are written atomically with mode ``0600``, and symlinked targets are rejected
when saving tokens.

The optional ``po_token_verifier`` parameter accepts a zero-argument callable
returning ``(visitor_data, po_token)`` for BotGuard-gated clients. Pytube
calls it lazily once per ``YouTube`` instance and sends both values with
InnerTube player requests, keeping the core library dependency-free::

    >>> def po_token_verifier():
    ...     return (visitor_data, po_token)
    >>> yt = YouTube(url, client='ANDROID_VR', po_token_verifier=po_token_verifier)

The token is added to the stream urls as the ``pot`` parameter, which the
clients that need a PO token require to download. It is also ``yt.po_token``,
and you can set that yourself, before reading ``yt.streams``, if you get the
token some other way. Each ``Stream`` has it as ``stream.po_token``.

``client`` is the seventh parameter of ``YouTube``, so pass it by keyword:
``YouTube(url, client='WEB')``. A client name where a callback goes raises a
``TypeError`` that says so.

Chapters and Key Moments
------------------------

You can read video chapters and key moments directly from a ``YouTube``
object::

    >>> yt.chapters
    [<Chapter: Intro | 0:00:00>, <Chapter: Next topic | 0:01:07>, ...]
    >>> yt.key_moments
    [<KeyMoment: Highlight | 0:00:45>, ...]

Each item exposes ``title``, ``start_seconds``, ``start_label``, ``duration``,
and ``thumbnails``. Both return ``[]`` when a video has none.

Heatmap, Thumbnails, and Storyboards
------------------------------------

You can also read the "Most Replayed" heatmap, all available thumbnail sizes,
and scrubbing preview storyboard sprite sheets::

    >>> yt.heatmap
    [HeatmapMarker(start_seconds=0.0, duration_seconds=3.37, value=0.12), ...]
    >>> yt.thumbnails
    [ChapterThumbnail(url='https://i.ytimg.com/...', width=168, height=94), ...]
    >>> yt.storyboards
    [StoryboardLevel(level=0, width=48, height=27, count=100, cols=10, rows=10, interval_ms=2000, sheet_urls=['https://...']), ...]

Each property returns ``[]`` when the video does not include that metadata.

``yt.replayed_heatmap`` returns the same heatmap as plain dicts, each with
``start_seconds``, ``duration`` and ``norm_intensity`` keys.

Likes and Other Watch Page Details
----------------------------------

Some details only come from the watch page's data. pytube reads them from
YouTube's ``next`` endpoint, except ``original_title``, which takes a request
to the player endpoint as the ``WEB`` client::

    >>> yt.likes
    '576069'
    >>> yt.original_title
    'But what is a neural network? | Deep learning chapter 1'

``likes`` is the exact count as digits, or ``''`` when the video hides it.
``original_title`` is the title as the uploader wrote it, where ``title`` can
be translated for the client's language. The raw ``next`` response is
``yt.vid_details`` and the renderers of the watch page's main column are
``yt.vid_details_content()``.

When the player response lacks a title, view count or description, pytube
reads them from the same response.

Bug Reports
-----------

``pytube.info()`` returns the platform, Python version and pytube version as a
dict, to paste into a bug report::

    >>> import pytube
    >>> pytube.info()
    {'OS': 'linux', 'Python': '3.12.1 (main, ...)', 'Pytube': '17.0.0'}

Once you have a YouTube object set up, you're ready to start looking at
different media streams for the video, which is discussed in the next section.
