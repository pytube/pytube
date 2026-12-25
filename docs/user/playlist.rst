.. _playlist:

Using Playlists
===============

This guide will walk you through the basics of working with pytube Playlists.

Creating a Playlist
-------------------

Using pytube to interact with playlists is very simple. 
Begin by importing the Playlist class::

    >>> from pytube import Playlist

Now let's create a playlist object. You can do this by initializing the object with a playlist URL::

    >>> p = Playlist('https://www.youtube.com/playlist?list=PLS1QulWo1RIaJECMeUT4LFwJ-ghgoSH6n')

Or you can create one from a video link in a playlist::

    >>> p = Playlist('https://www.youtube.com/watch?v=41qgdwd3zAg&list=PLS1QulWo1RIaJECMeUT4LFwJ-ghgoSH6n')

Now, we have a :class:`Playlist <pytube.Playlist>` object called ``p`` that we can do some work with.

Interacting with a playlist
---------------------------

Fundamentally, a Playlist object is just a container for YouTube objects.

If, for example, we wanted to download all of the videos in a playlist, we would do the following::

    >>> print(f'Downloading: {p.title}')
    Downloading: Python Tutorial for Beginers (For Absolute Beginners)
    >>> for video in p.videos:
    >>>     video.streams.first().download()

Or, if we're only interested in the URLs for the videos, we can look at those as well::

    >>> for url in p.video_urls[:3]:
    >>>     print(url)
    ['https://www.youtube.com/watch?v=41qgdwd3zAg',
    'https://www.youtube.com/watch?v=Lbs7vmx3YwU',
    'https://www.youtube.com/watch?v=YtX-Rmoea0M']

Long playlists are read page after page through the playlist's continuations.
When YouTube stops offering them after a full page of 100 videos, or after an
empty page, pytube reads the rest from the playlist's watch panel. That fallback makes at most 30 requests, so a
playlist of many thousands of videos can still come back incomplete; pytube
logs a warning (logger ``pytube.contrib.playlist``) when it stops there.
Playlists made of Shorts work too.

``p.thumbnail_url`` is the playlist's thumbnail. To make the videos with another
InnerTube client, or with a PO token verifier, pass ``client`` and
``po_token_verifier`` when you create the playlist; the ``YouTube`` objects of
``p.videos`` use them::

    >>> p = Playlist('https://www.youtube.com/playlist?list=PLS1QulWo1RIaJECMeUT4LFwJ-ghgoSH6n', client='ANDROID_VR')

``ANDROID_VR`` downloads can be refused with HTTP 403 without a PO token, so
pass a ``po_token_verifier`` as well if you plan to download with it.

And that's basically all there is to it!
