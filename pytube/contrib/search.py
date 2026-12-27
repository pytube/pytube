"""Module for interacting with YouTube search."""
# Native python imports
import base64
import logging
from collections.abc import Callable
from enum import IntEnum

# Local imports
from pytube import Channel, Playlist, YouTube
from pytube.contrib.channel import _short_id
from pytube.helpers import install_proxy
from pytube.innertube import DEFAULT_CLIENT, InnerTube

_PLAYLIST_LOCKUPS = (
    'LOCKUP_CONTENT_TYPE_PLAYLIST',
    'LOCKUP_CONTENT_TYPE_COURSE',
)
_PLAYLIST_SEARCH_PARAMS = 'EgIQAw=='
_CHANNEL_SEARCH_PARAMS = 'EgIQAg=='


logger = logging.getLogger(__name__)


def _varint(number: int) -> bytes:
    out = bytearray()
    while number > 0x7F:
        out.append(number & 0x7F | 0x80)
        number >>= 7
    out.append(number)
    return bytes(out)


def _field(number: int, value: int | bytes) -> bytes:
    """Encode one protobuf field: a varint, or a length-delimited message."""
    if isinstance(value, bytes):
        return _varint(number << 3 | 2) + _varint(len(value)) + value
    return _varint(number << 3) + _varint(value)


class Filter:
    """Build the ``params`` of a search that filters and sorts its results.

    Each method sets one part of the filter and returns the filter, so they
    chain::

        filters = (
            Filter.create()
            .type(Filter.Type.VIDEO)
            .duration(Filter.Duration.UNDER_4_MINUTES)
            .sort_by(Filter.SortBy.VIEW_COUNT)
        )
        Search('python', filters=filters)

    The values of the enums are the numbers YouTube uses for them in its
    encoded search parameters.
    """

    class SortBy(IntEnum):
        RELEVANCE = 0
        RATING = 1
        UPLOAD_DATE = 2
        VIEW_COUNT = 3

    class UploadDate(IntEnum):
        LAST_HOUR = 1
        TODAY = 2
        THIS_WEEK = 3
        THIS_MONTH = 4
        THIS_YEAR = 5

    class Type(IntEnum):
        VIDEO = 1
        CHANNEL = 2
        PLAYLIST = 3
        MOVIE = 4

    class Duration(IntEnum):
        UNDER_4_MINUTES = 1
        OVER_20_MINUTES = 2
        BETWEEN_4_20_MINUTES = 3

    class Features(IntEnum):
        # The value is the number of the feature's flag in the encoded filter.
        HD = 4
        SUBTITLES_CC = 5
        CREATIVE_COMMONS = 6
        _3D = 7
        LIVE = 8
        PURCHASED = 9
        _4K = 14
        _360 = 15
        LOCATION = 23
        HDR = 25
        VR180 = 26

    def __init__(self):
        self._sort_by = Filter.SortBy.RELEVANCE
        self._upload_date = None
        self._type = None
        self._duration = None
        self._features = set()

    @classmethod
    def create(cls) -> 'Filter':
        """Start a filter that changes nothing."""
        return cls()

    def type(self, type_: 'Filter.Type') -> 'Filter':
        """Only return results of this type."""
        self._type = Filter.Type(type_)
        return self

    def upload_date(self, upload_date: 'Filter.UploadDate') -> 'Filter':
        """Only return videos uploaded within this time."""
        self._upload_date = Filter.UploadDate(upload_date)
        return self

    def duration(self, duration: 'Filter.Duration') -> 'Filter':
        """Only return videos of this length."""
        self._duration = Filter.Duration(duration)
        return self

    def sort_by(self, sort_by: 'Filter.SortBy') -> 'Filter':
        """Order the results this way."""
        self._sort_by = Filter.SortBy(sort_by)
        return self

    def feature(self, features: 'Filter.Features | list[Filter.Features]') -> 'Filter':
        """Only return videos with this feature, or all of these features."""
        if isinstance(features, Filter.Features):
            features = [features]
        self._features.update(Filter.Features(f) for f in features)
        return self

    def merge(self) -> str:
        """Return the encoded ``params`` for :class:`Search`."""
        options = b''
        if self._upload_date:
            options += _field(1, self._upload_date)
        if self._type:
            options += _field(2, self._type)
        if self._duration:
            options += _field(3, self._duration)
        for feature in sorted(self._features):
            options += _field(feature, 1)
        encoded = b''
        if self._sort_by:
            encoded += _field(1, self._sort_by)
        if options:
            encoded += _field(2, options)
        return base64.b64encode(encoded).decode()



class Search:
    def __init__(
        self,
        query,
        params: str | None = None,
        filters: Filter | None = None,
        proxies: dict[str, str] | None = None,
        client: str = DEFAULT_CLIENT,
        po_token_verifier: Callable[[], tuple[str, str]] | None = None,
    ):
        """Initialize Search object.

        :param str query:
            Search query provided by the user.
        :param Optional[str] params:
            Additional InnerTube search params (e.g. sort or filter token).
        :param Optional[Filter] filters:
            A :class:`Filter` to filter and sort the results with, instead of
            ``params``.
        :param proxies:
            (Optional) A dictionary of proxies to use for web requests.
        :param str client:
            (Optional) InnerTube client the :class:`YouTube` objects of the
            results use to fetch their streams.
        :param callable po_token_verifier:
            (Optional) Passed on to the :class:`YouTube` objects of the
            results.
        """
        if filters is not None:
            if params:
                raise ValueError('pass either params or filters, not both')
            params = filters.merge()
        if proxies:
            install_proxy(proxies)
        self.query = query
        self.params = params
        self.client = client
        self.po_token_verifier = po_token_verifier
        self._innertube_client = InnerTube(client='WEB')

        # The first search, without a continuation, is structured differently
        #  and contains completion suggestions, so we must store this separately
        self._initial_results = None

        self._results = None
        # Whether the first page is loaded, which it is also when it has no
        #  videos but Shorts, playlists or channels.
        self._loaded = False
        # What the same results hold besides videos, filled in as they load
        self._shorts: list[YouTube] = []
        self._playlist_results: list[Playlist] = []
        self._channel_results: list[Channel] = []
        self._all: list[YouTube | Playlist | Channel] = []
        self._playlists: list[Playlist] | None = None
        self._channels: list[Channel] | None = None
        self._completion_suggestions = None

        # Used for keeping track of query continuations so that new results
        #  are always returned when get_next_results() is called
        self._current_continuation = None

    @property
    def completion_suggestions(self):
        """Return query autocompletion suggestions for the query.

        :rtype: list
        :returns:
            A list of autocomplete suggestions provided by YouTube for the query.
        """
        if self._completion_suggestions:
            return self._completion_suggestions
        if self.results:
            # YouTube only sends refinements for some queries.
            self._completion_suggestions = self._initial_results.get(
                'refinements', [])
        return self._completion_suggestions

    @property
    def results(self):
        """Return search results.

        On first call, will generate and return the first set of results.
        Additional results can be generated using ``.get_next_results()``.

        :rtype: list
        :returns:
            A list of YouTube objects.
        """
        if self._loaded:
            return self._results

        videos, continuation = self._parse_page()
        self._results = videos
        self._current_continuation = continuation
        self._loaded = True
        return self._results

    @property
    def videos(self) -> list[YouTube]:
        """Return the videos of the search results, like ``results``, but
        an empty list where ``results`` is None.

        :rtype: List[YouTube]
        """
        results = self.results
        return [] if results is None else results

    @property
    def shorts(self) -> list[YouTube]:
        """Return the Shorts of the search results.

        :rtype: List[YouTube]
        """
        self._load()
        return self._shorts

    @property
    def playlist(self) -> list[Playlist]:
        """Return the playlists among the search results.

        Unlike ``playlists`` this makes no request of its own, so it follows
        the query and ``params`` the results were made with.

        :rtype: List[Playlist]
        """
        self._load()
        return self._playlist_results

    @property
    def channel(self) -> list[Channel]:
        """Return the channels among the search results.

        Unlike ``channels`` this makes no request of its own, so it follows
        the query and ``params`` the results were made with.

        :rtype: List[Channel]
        """
        self._load()
        return self._channel_results

    @property
    def all(self) -> list[YouTube | Playlist | Channel]:
        """Return the videos, Shorts, playlists and channels of the search
        results, in the order YouTube gave them.

        :rtype: List[Union[YouTube, Playlist, Channel]]
        """
        self._load()
        return self._all

    def _load(self) -> None:
        """Fetch the first page of results unless that's done."""
        _ = self.results

    def _youtube(self, video_id: str) -> YouTube:
        return YouTube(
            f'https://www.youtube.com/watch?v={video_id}',
            client=self.client,
            po_token_verifier=self.po_token_verifier,
        )

    def _collect(self, item: dict) -> None:
        """Note the shorts, playlists and channels of a result item."""
        shorts = []
        if 'gridShelfViewModel' in item:
            shorts = [
                _short_id(entry['shortsLockupViewModel'])
                for entry in item['gridShelfViewModel'].get('contents', [])
                if 'shortsLockupViewModel' in entry
            ]
        elif 'reelShelfRenderer' in item:
            for entry in item['reelShelfRenderer'].get('items', []):
                if 'reelItemRenderer' in entry:
                    shorts.append(entry['reelItemRenderer'].get('videoId'))
                elif 'shortsLockupViewModel' in entry:
                    shorts.append(_short_id(entry['shortsLockupViewModel']))
        for video_id in filter(None, shorts):
            short = self._youtube(video_id)
            self._shorts.append(short)
            self._all.append(short)

        playlist_id = None
        if 'playlistRenderer' in item:
            playlist_id = item['playlistRenderer'].get('playlistId')
        elif 'lockupViewModel' in item:
            lockup = item['lockupViewModel']
            if lockup.get('contentType') in _PLAYLIST_LOCKUPS:
                playlist_id = lockup.get('contentId')
        if playlist_id:
            playlist = Playlist(
                f'https://www.youtube.com/playlist?list={playlist_id}',
                client=self.client,
                po_token_verifier=self.po_token_verifier,
            )
            self._playlist_results.append(playlist)
            self._all.append(playlist)

        channel_id = item.get('channelRenderer', {}).get('channelId')
        if channel_id:
            channel = Channel(
                f'https://www.youtube.com/channel/{channel_id}',
                client=self.client,
                po_token_verifier=self.po_token_verifier,
            )
            self._channel_results.append(channel)
            self._all.append(channel)

    def get_next_results(self):
        """Use the stored continuation string to fetch the next set of results.

        This method does not return the results, but instead updates the results property.
        """
        if self._current_continuation:
            videos, continuation = self._parse_page(self._current_continuation)
            if self._results is None:  # no result section until now
                self._results = videos
            else:
                self._results.extend(videos or [])
            self._current_continuation = continuation
        else:
            raise IndexError

    def _parse_page(self, continuation=None):
        """Parse a page of results and add it to the typed views.

        They are left as they were if it fails: the next try asks for the same
        page, which would add its items twice.
        """
        sizes = [len(view) for view in self._typed_views()]
        try:
            return self._collect_page(continuation)
        except BaseException:
            self._trim_typed_views(sizes)
            raise

    def _typed_views(self) -> tuple[list, ...]:
        return (self._shorts, self._playlist_results, self._channel_results, self._all)

    def _trim_typed_views(self, sizes: list[int]) -> None:
        for view, size in zip(self._typed_views(), sizes, strict=True):
            del view[size:]

    def fetch_and_parse(self, continuation=None):
        """Fetch from the innertube API and parse the results.

        :param str continuation:
            Continuation string for fetching results.
        :rtype: tuple
        :returns:
            A tuple of a list of YouTube objects and a continuation string.
        """
        # Only the results and get_next_results() add to the typed views.
        sizes = [len(view) for view in self._typed_views()]
        try:
            return self._collect_page(continuation)
        finally:
            self._trim_typed_views(sizes)

    def _collect_page(self, continuation=None):
        """:meth:`fetch_and_parse`, adding the items to the typed views."""
        # Begin by executing the query and identifying the relevant sections
        #  of the results
        raw_results = self.fetch_query(continuation)

        # Initial result is handled by try block, continuations by except block
        try:
            sections = raw_results['contents']['twoColumnSearchResultsRenderer'][
                'primaryContents']['sectionListRenderer']['contents']
        except KeyError:
            sections = raw_results['onResponseReceivedCommands'][0][
                'appendContinuationItemsAction']['continuationItems']
        item_renderers = []
        continuation_renderer = None
        for s in sections:
            if 'itemSectionRenderer' in s:
                item_renderers.append(s['itemSectionRenderer'])
            if 'continuationItemRenderer' in s:
                continuation_renderer = s['continuationItemRenderer']

        # If the continuationItemRenderer doesn't exist, assume no further results
        if continuation_renderer:
            next_continuation = continuation_renderer['continuationEndpoint'][
                'continuationCommand']['token']
        else:
            next_continuation = None

        # If the itemSectionRenderer doesn't exist, assume no results.
        if item_renderers:
            videos = []
            raw_video_list = [
                item
                for renderer in item_renderers
                for item in renderer.get('contents', [])
            ]
            for video_details in raw_video_list:
                self._collect(video_details)

                # Skip over ads
                if 'adSlotRenderer' in video_details or \
                        video_details.get('searchPyvRenderer', {}).get('ads', None):
                    continue

                # Skip "recommended" type videos e.g. "people also watched" and "popular X"
                #  that break up the search results
                if 'shelfRenderer' in video_details:
                    continue

                # Skip Shorts results
                if 'reelShelfRenderer' in video_details:
                    continue

                # Skip auto-generated "mix" playlist results
                if 'radioRenderer' in video_details:
                    continue

                # Skip playlist results
                if 'playlistRenderer' in video_details:
                    continue

                # Skip channel results
                if 'channelRenderer' in video_details:
                    continue

                # Skip 'people also searched for' results
                if 'horizontalCardListRenderer' in video_details:
                    continue

                # Can't seem to reproduce, probably related to typo fix suggestions
                if 'didYouMeanRenderer' in video_details:
                    continue

                # Seems to be the renderer used for the image shown on a no results page
                if 'backgroundPromoRenderer' in video_details:
                    continue

                # "Showing results for <corrected query>" banner on misspelled queries
                if 'showingResultsForRenderer' in video_details:
                    continue

                # Movies to buy or rent
                if 'movieRenderer' in video_details:
                    continue

                # Shorts shelf in the current layout
                if 'gridShelfViewModel' in video_details:
                    continue

                # Current layout for playlists, mixes and courses. A video in
                #  this layout carries only its id, so build it from that.
                if 'lockupViewModel' in video_details:
                    lockup = video_details['lockupViewModel']
                    if lockup.get('contentType') == 'LOCKUP_CONTENT_TYPE_VIDEO':
                        video = self._youtube(lockup['contentId'])
                        videos.append(video)
                        self._all.append(video)
                    continue

                if 'videoRenderer' not in video_details:
                    logger.warning('Unexpected renderer encountered.')
                    logger.warning(f'Renderer name: {video_details.keys()}')
                    logger.warning(f'Search term: {self.query}')
                    logger.warning(
                        'Please open an issue at '
                        'https://github.com/pytube/pytube/issues '
                        'and provide this log output.'
                    )
                    continue

                # Extract relevant video information from the details.
                # Some of this can be used to pre-populate attributes of the
                #  YouTube object.
                vid_renderer = video_details['videoRenderer']
                vid_id = vid_renderer['videoId']
                vid_url = f'https://www.youtube.com/watch?v={vid_id}'
                vid_title = vid_renderer['title']['runs'][0]['text']
                vid_channel_name = vid_renderer['ownerText']['runs'][0]['text']
                vid_channel_uri = (
                    vid_renderer['ownerText']['runs'][0]
                    .get('navigationEndpoint', {})
                    .get('commandMetadata', {})
                    .get('webCommandMetadata', {})
                    .get('url')
                )
                # Livestreams have "runs", non-livestreams have "simpleText",
                #  and scheduled releases do not have 'viewCountText'
                if 'viewCountText' in vid_renderer:
                    if 'runs' in vid_renderer['viewCountText']:
                        vid_view_count_text = vid_renderer['viewCountText']['runs'][0]['text']
                    else:
                        vid_view_count_text = vid_renderer['viewCountText']['simpleText']
                    # Strip ' views' text, then remove commas
                    stripped_text = vid_view_count_text.split()[0].replace(',','')
                    if stripped_text == 'No':
                        vid_view_count = 0
                    else:
                        vid_view_count = int(stripped_text)
                else:
                    vid_view_count = 0
                if 'lengthText' in vid_renderer:
                    vid_length = vid_renderer['lengthText']['simpleText']
                else:
                    vid_length = None

                vid_metadata = {
                    'id': vid_id,
                    'url': vid_url,
                    'title': vid_title,
                    'channel_name': vid_channel_name,
                    'channel_url': vid_channel_uri,
                    'view_count': vid_view_count,
                    'length': vid_length
                }

                # Construct YouTube object from metadata and append to results
                vid = self._youtube(vid_id)
                vid.author = vid_metadata['channel_name']
                vid.title = vid_metadata['title']
                videos.append(vid)
                self._all.append(vid)
        else:
            videos = None

        return videos, next_continuation

    def fetch_query(self, continuation=None):
        """Fetch raw results from the innertube API.

        :param str continuation:
            Continuation string for fetching results.
        :rtype: dict
        :returns:
            The raw json object returned by the innertube API.
        """
        # The continuation token already holds the filter.
        query_results = self._innertube_client.search(
            self.query, continuation, None if continuation else self.params
        )
        if not self._initial_results:
            self._initial_results = query_results
        return query_results  # noqa:R504

    @staticmethod
    def _extract_item_contents(raw_results: dict) -> list:
        """Return flattened itemSectionRenderer contents from search JSON."""
        try:
            sections = raw_results['contents'][
                'twoColumnSearchResultsRenderer'
            ]['primaryContents']['sectionListRenderer']['contents']
        except (KeyError, TypeError):
            return []
        items = []
        for section in sections:
            if not isinstance(section, dict):
                continue
            contents = section.get('itemSectionRenderer', {}).get('contents')
            if isinstance(contents, list):
                items.extend(contents)
        return items

    @property
    def playlists(self) -> list[Playlist]:
        """Return playlist search results as :class:`Playlist` objects.

        Supports both current ``lockupViewModel`` entries
        (``LOCKUP_CONTENT_TYPE_PLAYLIST`` / ``LOCKUP_CONTENT_TYPE_COURSE``)
        and legacy ``playlistRenderer`` entries.

        :rtype: List[Playlist]
        """
        if self._playlists is not None:
            return self._playlists
        params = self.params or _PLAYLIST_SEARCH_PARAMS
        raw = self._innertube_client.search(
            self.query, None, params
        )
        playlists: list[Playlist] = []
        seen = set()
        for item in self._extract_item_contents(raw):
            if not isinstance(item, dict):
                continue
            playlist_id = None
            if 'playlistRenderer' in item:
                playlist_id = item['playlistRenderer'].get('playlistId')
            elif 'lockupViewModel' in item:
                lockup = item['lockupViewModel']
                if isinstance(lockup, dict) and lockup.get('contentType') in (
                    'LOCKUP_CONTENT_TYPE_PLAYLIST',
                    'LOCKUP_CONTENT_TYPE_COURSE',
                ):
                    playlist_id = lockup.get('contentId')
            if playlist_id and playlist_id not in seen:
                seen.add(playlist_id)
                playlists.append(Playlist(
                    f'https://www.youtube.com/playlist?list={playlist_id}',
                    client=self.client,
                    po_token_verifier=self.po_token_verifier,
                ))
        self._playlists = playlists
        return self._playlists

    @property
    def channels(self) -> list[Channel]:
        """Return channel search results as :class:`Channel` objects.

        :rtype: List[Channel]
        """
        if self._channels is not None:
            return self._channels
        params = self.params or _CHANNEL_SEARCH_PARAMS
        raw = self._innertube_client.search(
            self.query, None, params
        )
        channels: list[Channel] = []
        seen = set()
        for item in self._extract_item_contents(raw):
            if not isinstance(item, dict):
                continue
            renderer = item.get('channelRenderer')
            if not isinstance(renderer, dict):
                continue
            channel_id = renderer.get('channelId')
            if channel_id and channel_id not in seen:
                seen.add(channel_id)
                channels.append(Channel(
                    f'https://www.youtube.com/channel/{channel_id}',
                    client=self.client,
                    po_token_verifier=self.po_token_verifier,
                ))
        self._channels = channels
        return self._channels
