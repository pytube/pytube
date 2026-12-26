.. _search:

Using the search feature
========================

Pytube includes functionality to search YouTube and return results almost
identical to those you would find using the search bar on YouTube's website.
The integration into pytube means that we can directly provide you with
YouTube objects that can be inspected and dowloaded, instead of needing to do
additional processing.

Using the Search object is really easy::

    >>> from pytube import Search
    >>> s = Search('YouTube Rewind')
    >>> len(s.results)
    17
    >>> s.results
    [\
        <pytube.__main__.YouTube object: videoId=YbJOTdZBX1g>, \
        <pytube.__main__.YouTube object: videoId=PKtnafFtfEo>, \
        ...\
    ]
    >>> 

Due to the potential for an endless stream of results, and in order to prevent
a user from accidentally entering an infinite loop of requesting additional
results, the ``.results`` attribute will only ever request the first set of
search results. Additional results can be explicitly requested by using the
``.get_next_results()`` method, which will append any additional results to
the ``.results`` attribute::

    >>> s.get_next_results()
    >>> len(s.results)
    34
    >>> 

Additional functionality
========================

In addition to the basic search functionality which returns YouTube objects,
searches also have associated autocomplete suggestions. These can be accessed
as follows::

    >>> s.completion_suggestions
    [\
        'can this video get 1 million dislikes', \
        'youtube rewind 2020 musical', \
        ...\
    ]

You can also pass raw InnerTube ``params`` to filter or sort results (for
example, ``'EgIQAQ=='`` filters to videos only)::

    >>> s = Search('python tutorial', params='EgIQAQ==')
    >>> len(s.results)
    20

Filtering and sorting
---------------------

Instead of encoded ``params``, build the filter with
:class:`Filter <pytube.contrib.search.Filter>`::

    >>> from pytube.contrib.search import Filter, Search
    >>> filters = (
    ...     Filter.create()
    ...     .type(Filter.Type.VIDEO)
    ...     .duration(Filter.Duration.UNDER_4_MINUTES)
    ...     .upload_date(Filter.UploadDate.THIS_WEEK)
    ...     .feature([Filter.Features._4K, Filter.Features.HDR])
    ...     .sort_by(Filter.SortBy.VIEW_COUNT)
    ... )
    >>> s = Search('python tutorial', filters=filters)

``filters`` and ``params`` can't be used together. The filter is sent with the
first request only, because the token for the next results already holds it.

All kinds of results
--------------------

``.results`` (also ``.videos``) holds the videos only. The same search also
returns Shorts, playlists and channels, which are kept apart in
``.shorts``, ``.playlist`` and ``.channel``, and all together, in the order
YouTube gave them, in ``.all``. They make no further requests and grow with
``.get_next_results()`` as ``.results`` does::

    >>> s = Search('minecraft')
    >>> s.results
    >>> len(s.videos), len(s.shorts), len(s.playlist), len(s.channel)
    (20, 25, 0, 1)
    >>> s.all[0]
    <pytube.contrib.channel.Channel object>

``Search`` also takes ``proxies``, and ``client`` and ``po_token_verifier``,
which the objects it makes use to fetch their streams.

Searching Playlists and Channels
--------------------------------

Use ``.playlists`` and ``.channels`` to retrieve :class:`Playlist <pytube.contrib.playlist.Playlist>`
and :class:`Channel <pytube.contrib.channel.Channel>` objects from search::

    >>> s = Search('python tutorial')
    >>> [p.playlist_id for p in s.playlists]
    ['PL...', ...]
    >>> [c.channel_url for c in s.channels]
    ['https://www.youtube.com/channel/UC...', ...]
