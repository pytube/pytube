.. _channel:

Using Channels
==============

This guide will walk you through the basics of working with pytube Channels.

Creating a Channel
------------------

Using pytube to interact with channels is similar to interacting with playlists. 
Begin by importing the Channel class::

    >>> from pytube import Channel

Now let's create a channel object. You can do this by initializing the object with a channel URL::

    >>> c = Channel('https://www.youtube.com/c/ProgrammingKnowledge')

Or you can create one from a link to the channel's video page::

    >>> c = Channel('https://www.youtube.com/c/ProgrammingKnowledge/videos')

Now, we have a :class:`Channel <pytube.Channel>` object called ``c`` that we can do some work with.

Interacting with a channel
--------------------------

Fundamentally, a Channel object is just a container for YouTube objects.

If, for example, we wanted to download all of the videos created by a channel, we would do the following::

    >>> print(f'Downloading videos by: {c.channel_name}')
    Downloading videos by: ProgrammingKnowledge
    >>> for video in c.videos:
    >>>     video.streams.first().download()

Or, if we're only interested in the URLs for the videos, we can look at those as well::

    >>> for url in c.video_urls[:3]:
    >>>     print(url)
    ['https://www.youtube.com/watch?v=tMqMU1U2MCU',
    'https://www.youtube.com/watch?v=YBfInrtWq8Y',
    'https://www.youtube.com/watch?v=EP9WrMw6Gzg']

Channel details
---------------

A channel has a name, description, avatar and, when YouTube shows them, totals::

    >>> c.title
    'ProgrammingKnowledge'
    >>> c.description[:40]
    'Programming Knowledge is a channel for p'
    >>> c.thumbnail_url
    'https://yt3.googleusercontent.com/...'
    >>> c.views, c.length
    (337777790, 4533)
    >>> c.last_updated
    '12 days ago'

``views`` and ``length`` (the number of videos) are ``None`` when the page
doesn't give them. ``last_updated`` is how long ago the newest video was
uploaded, as YouTube words it.

Other tabs
----------

Each tab of a channel page has its own property. Like ``videos`` they load
every page of the tab, but only when you ask for them. A channel that doesn't
have the tab gives an empty list::

    >>> shorts = c.shorts        # YouTube objects
    >>> streams = c.live         # YouTube objects, also as c.lives
    >>> releases = c.releases    # Playlist objects (albums and singles)
    >>> playlists = c.playlists  # Playlist objects
    >>> featured = c.home        # YouTube, Playlist and Channel objects

``home`` lists what the channel's home page shows, in page order, without
repeats. It reads the first page only.

Like :class:`Playlist <pytube.Playlist>`, a channel takes ``client`` and
``po_token_verifier`` arguments, which the objects it makes use to fetch their
streams.

And that's basically all there is to it!
