"""Module for interacting with a user's youtube channel."""
import json
import logging
import re
from collections.abc import Callable, Iterable, Iterator

from pytube import Playlist, YouTube, extract, request
from pytube.contrib.playlist import _continuation_token, _short_id
from pytube.helpers import DeferredGeneratorList, uniqueify
from pytube.innertube import DEFAULT_CLIENT, InnerTube

logger = logging.getLogger(__name__)

_LOCKUP_KINDS = {
    'LOCKUP_CONTENT_TYPE_VIDEO': 'video',
    'LOCKUP_CONTENT_TYPE_PLAYLIST': 'playlist',
    'LOCKUP_CONTENT_TYPE_PODCAST': 'playlist',
    'LOCKUP_CONTENT_TYPE_COURSE': 'playlist',
    'LOCKUP_CONTENT_TYPE_CHANNEL': 'channel',
}
_COUNT_SUFFIXES = {'K': 10**3, 'M': 10**6, 'B': 10**9}


def _entry(key: str, value: dict) -> tuple[str, str] | None:
    """Return ``(kind, id)`` if a channel page item is a video, short,
    playlist or channel, where kind is one of those words.

    ``key`` is the renderer's name and ``value`` its contents, in any layout
    of the channel's tabs.
    """
    if not isinstance(value, dict):
        return None
    if key in ('videoRenderer', 'gridVideoRenderer', 'channelVideoPlayerRenderer'):
        return ('video', value['videoId']) if value.get('videoId') else None
    if key == 'reelItemRenderer':
        return ('short', value['videoId']) if value.get('videoId') else None
    if key == 'shortsLockupViewModel':
        video_id = _short_id(value)
        return ('short', video_id) if video_id else None
    if key in ('playlistRenderer', 'gridPlaylistRenderer'):
        return ('playlist', value['playlistId']) if value.get('playlistId') else None
    if key == 'gridShowRenderer':
        # A show is a playlist; its browse id is the playlist id after "VL".
        browse_id = value.get('navigationEndpoint', {}).get(
            'browseEndpoint', {}).get('browseId', '')
        return ('playlist', browse_id.removeprefix('VL')) if browse_id else None
    if key in ('channelRenderer', 'gridChannelRenderer'):
        return ('channel', value['channelId']) if value.get('channelId') else None
    if key == 'lockupViewModel':
        kind = _LOCKUP_KINDS.get(value.get('contentType'))
        return (kind, value['contentId']) if kind and value.get('contentId') else None
    return None


def _scan(node, found: list[tuple[str, str]]) -> None:
    """Add the entries of everything below ``node`` to ``found``, in order."""
    if isinstance(node, dict):
        for key, value in node.items():
            entry = _entry(key, value)
            if entry:
                found.append(entry)
            else:
                _scan(value, found)
    elif isinstance(node, list):
        for value in node:
            _scan(value, found)


def _last_continuation(node) -> str | None:
    """Return the token of the last continuation item below ``node``."""
    token = None
    if isinstance(node, dict):
        for key, value in node.items():
            if key in ('continuationItemRenderer', 'continuationItemViewModel'):
                token = _continuation_token({key: value}) or token
            else:
                token = _last_continuation(value) or token
    elif isinstance(node, list):
        for value in node:
            token = _last_continuation(value) or token
    return token


def _find_key(node, key: str):
    """Return the first value of ``key`` anywhere below ``node``, or None."""
    if isinstance(node, dict):
        if key in node:
            return node[key]
        node = list(node.values())
    if isinstance(node, list):
        for value in node:
            found = _find_key(value, key)
            if found is not None:
                return found
    return None


def _scan_published(node, found: list[str]) -> None:
    """Add the "2 days ago" texts of the videos below ``node`` to ``found``."""
    if isinstance(node, dict):
        for key, value in node.items():
            if key in ('videoRenderer', 'gridVideoRenderer') and isinstance(value, dict):
                text = value.get('publishedTimeText', {}).get('simpleText')
            elif key == 'lockupViewModel' and isinstance(value, dict):
                text = next((
                    label for label in _ago_labels(value) if label), None)
            else:
                _scan_published(value, found)
                continue
            if text:
                found.append(text)
    elif isinstance(node, list):
        for value in node:
            _scan_published(value, found)


def _ago_labels(lockup: dict) -> Iterable[str]:
    """Yield the metadata labels of a video lockup that say how old it is."""
    for row in _find_key(lockup, 'metadataRows') or []:
        for part in row.get('metadataParts', []):
            label = part.get('accessibilityLabel') or part.get('text', {}).get(
                'content', '')
            if label.endswith(' ago'):
                yield label


def _count(text: str | None) -> int | None:
    """Read a count such as "8,059 videos", "8K videos" or "No views"."""
    if not text:
        return None
    match = re.match(r'\s*([\d.,]+)\s*([KMB])?', text, re.IGNORECASE)
    if not match:
        return 0 if text.strip().lower().startswith('no ') else None
    number = float(match.group(1).replace(',', ''))
    return round(number * _COUNT_SUFFIXES.get((match.group(2) or '').upper(), 1))


class Channel(Playlist):
    # A channel's video list has no playlist id to ask the watch panel about.
    _has_watch_panel = False

    def __init__(
        self,
        url: str,
        proxies: dict[str, str] | None = None,
        client: str = DEFAULT_CLIENT,
        po_token_verifier: Callable[[], tuple[str, str]] | None = None,
    ):
        """Construct a :class:`Channel <Channel>`.

        :param str url:
            A valid YouTube channel URL.
        :param proxies:
            (Optional) A dictionary of proxies to use for web requests.
        :param str client:
            (Optional) InnerTube client the :class:`YouTube` objects made by
            the channel use to fetch their streams.
        :param callable po_token_verifier:
            (Optional) Passed on to the :class:`YouTube` objects.
        """
        super().__init__(url, proxies, client, po_token_verifier)

        self.channel_uri = extract.channel_name(url)

        self.channel_url = (
            f"https://www.youtube.com{self.channel_uri}"
        )

        self.videos_url = self.channel_url + '/videos'
        self.playlists_url = self.channel_url + '/playlists'
        self.community_url = self.channel_url + '/community'
        self.featured_channels_url = self.channel_url + '/channels'
        self.about_url = self.channel_url + '/about'
        self.shorts_url = self.channel_url + '/shorts'
        self.live_url = self.channel_url + '/streams'
        self.releases_url = self.channel_url + '/releases'
        self.featured_url = self.channel_url + '/featured'

        # Possible future additions
        self._playlists_html = None
        self._community_html = None
        self._featured_channels_html = None
        self._about_html = None
        self._about = None
        self._tabs = {}

    @property
    def channel_name(self):
        """Get the name of the YouTube channel.

        :rtype: str
        """
        return self.initial_data['metadata']['channelMetadataRenderer']['title']

    @property
    def channel_id(self):
        """Get the ID of the YouTube channel.

        This will return the underlying ID, not the vanity URL.

        :rtype: str
        """
        return self.initial_data['metadata']['channelMetadataRenderer']['externalId']

    @property
    def vanity_url(self):
        """Get the vanity URL of the YouTube channel.

        Returns None if it doesn't exist.

        :rtype: str
        """
        return self.initial_data['metadata']['channelMetadataRenderer'].get('vanityChannelUrl', None)  # noqa:E501

    @property
    def title(self):
        """Get the name of the YouTube channel.

        :rtype: str
        """
        return self.channel_name

    @property
    def description(self) -> str:
        """Get the description of the YouTube channel.

        :rtype: str
        """
        return self.initial_data['metadata']['channelMetadataRenderer'].get(
            'description', '')

    @property
    def thumbnail_url(self) -> str | None:
        """Get the url of the channel's avatar, at the largest size offered.

        :rtype: Optional[str]
        """
        try:
            return self.initial_data['metadata']['channelMetadataRenderer'][
                'avatar']['thumbnails'][-1]['url']
        except (KeyError, IndexError, TypeError):
            return None

    @property
    def _about_info(self) -> dict:
        """The channel's "about" details, or an empty dict if unavailable.

        The channel page holds them behind a continuation of its header.
        """
        if self._about is None:
            # Read the page first: if that fails, nothing is remembered.
            header = self.initial_data.get('header', {})
            self._about = {}
            token = _last_continuation(_find_key(
                header, 'engagementPanelSectionListRenderer'))
            if token:
                try:
                    response = InnerTube('WEB').browse(
                        continuation=token, visitor_data=self.visitor_data)
                    self._about = _find_key(
                        response, 'aboutChannelViewModel') or {}
                except Exception as e:  # about details are optional
                    logger.info('could not load the channel details: %s', e)
        return self._about

    @property
    def views(self) -> int | None:
        """Get the total view count of the channel's videos.

        :return: View count, or None if the page doesn't say
        :rtype: Optional[int]
        """
        return _count(self._about_info.get('viewCountText'))

    @property
    def length(self) -> int | None:
        """Get the number of videos on the channel.

        The count is exact when the channel's details load, and otherwise
        read from the rounded figure in the page header ("8K videos").

        :return: Video count, or None if the page doesn't say
        :rtype: Optional[int]
        """
        exact = _count(self._about_info.get('videoCountText'))
        if exact is not None:
            return exact
        for part in self._header_metadata_parts():
            match = re.search(r'([\d.,]+[KMB]?) videos?\b', part)
            if match:
                return _count(match.group(1))
        return None

    def _header_metadata_parts(self) -> Iterable[str]:
        """Yield the accessibility labels of the header's metadata line."""
        try:
            rows = self.initial_data['header']['pageHeaderRenderer']['content'][
                'pageHeaderViewModel']['metadata']['contentMetadataViewModel'][
                'metadataRows']
        except (KeyError, TypeError):
            return
        for row in rows:
            for part in row.get('metadataParts', []):
                yield part.get('accessibilityLabel') or part.get(
                    'text', {}).get('content', '')

    @property
    def last_updated(self) -> str | None:
        """Get when the channel last uploaded, as YouTube words it ("2 days ago").

        This is the age of the newest video on the Videos tab.

        :rtype: Optional[str]
        """
        entries = []
        try:
            content = self._selected_tab(self.initial_data)['content']
        except (KeyError, TypeError):
            return None
        _scan_published(content, entries)
        return entries[0] if entries else None

    @property
    def html(self):
        """Get the html for the /videos page.

        :rtype: str
        """
        if self._html:
            return self._html
        self._html = request.get(self.videos_url)
        return self._html

    @property
    def playlists_html(self):
        """Get the html for the /playlists page.

        Currently unused for any functionality.

        :rtype: str
        """
        if self._playlists_html:
            return self._playlists_html
        else:
            self._playlists_html = request.get(self.playlists_url)
            return self._playlists_html

    @property
    def community_html(self):
        """Get the html for the /community page.

        Currently unused for any functionality.

        :rtype: str
        """
        if self._community_html:
            return self._community_html
        else:
            self._community_html = request.get(self.community_url)
            return self._community_html

    @property
    def featured_channels_html(self):
        """Get the html for the /channels page.

        Currently unused for any functionality.

        :rtype: str
        """
        if self._featured_channels_html:
            return self._featured_channels_html
        else:
            self._featured_channels_html = request.get(self.featured_channels_url)
            return self._featured_channels_html

    @property
    def about_html(self):
        """Get the html for the /about page.

        Currently unused for any functionality.

        :rtype: str
        """
        if self._about_html:
            return self._about_html
        else:
            self._about_html = request.get(self.about_url)
            return self._about_html

    @staticmethod
    def _selected_tab(initial_data: dict) -> dict:
        """Return the tab a channel page is showing.

        :raises KeyError: If the page has no selected tab.
        """
        for tab in initial_data['contents']['twoColumnBrowseResultsRenderer'][
                'tabs']:
            renderer = tab.get('tabRenderer', {})
            if renderer.get('selected'):
                return renderer
        raise KeyError('no selected tab')

    def _tab_pages(self, tab_url: str, follow: bool) -> Iterator[list[tuple[str, str]]]:
        """Yield ``(kind, id)`` of what is on each page of a tab, as it is read.

        A channel without the tab has no pages.
        """
        html = request.get(tab_url)
        data = extract.initial_data(html)
        try:
            tab = self._selected_tab(data)
            shown = tab['endpoint']['commandMetadata']['webCommandMetadata']['url']
        except (KeyError, TypeError):
            shown = ''
        # YouTube shows another tab when the channel doesn't have this one.
        if shown.rstrip('/').rpartition('/')[2] != tab_url.rstrip('/').rpartition('/')[2]:
            return
        found: list[tuple[str, str]] = []
        _scan(tab['content'], found)
        yield found
        token = _last_continuation(tab['content'])
        innertube = InnerTube('WEB')
        visitor_data = self._visitor_data_of(extract.get_ytcfg(html), data)
        asked: set[str] = set()
        while follow and token and token not in asked:
            asked.add(token)
            response = innertube.browse(
                continuation=token, visitor_data=visitor_data)
            items = [
                action['appendContinuationItemsAction']['continuationItems']
                for action in response.get('onResponseReceivedActions', [])
                if 'appendContinuationItemsAction' in action
            ]
            found = []
            _scan(items, found)
            yield found
            token = _last_continuation(items)

    def _tab_entries(self, tab_url: str, follow: bool = True) -> Iterator[tuple[str, str]]:
        """Yield ``(kind, id)`` of everything on a tab, once each, page by page.

        The pages are remembered once they are all read, so reading only the
        first entries asks for the first page only.

        :param str tab_url: Url of the tab, such as ``shorts_url``.
        :param bool follow: Whether to load the pages after the first.
        """
        if tab_url in self._tabs:
            yield from self._tabs[tab_url]
            return
        entries: list[tuple[str, str]] = []
        seen: set[tuple[str, str]] = set()
        for page in self._tab_pages(tab_url, follow):
            for entry in page:
                kind, ident = entry
                # A Home page can list a Short among the videos as well.
                key = ('video' if kind == 'short' else kind, ident)
                if key not in seen:
                    seen.add(key)
                    entries.append(entry)
                    yield entry
        self._tabs[tab_url] = entries

    def _tab_objects(self, tab_url: str, kinds: tuple[str, ...], follow: bool = True):
        """Make the objects for the entries of the given kinds on a tab."""
        def generator():
            for kind, ident in self._tab_entries(tab_url, follow):
                if kind in kinds:
                    yield self._make(kind, ident)
        return DeferredGeneratorList(generator())

    def _make(self, kind: str, ident: str) -> "YouTube | Playlist | Channel":
        if kind == 'playlist':
            return Playlist(
                f'https://www.youtube.com/playlist?list={ident}',
                client=self.client, po_token_verifier=self.po_token_verifier)
        if kind == 'channel':
            return Channel(
                f'https://www.youtube.com/channel/{ident}',
                client=self.client, po_token_verifier=self.po_token_verifier)
        return YouTube(
            f'https://www.youtube.com/watch?v={ident}',
            client=self.client, po_token_verifier=self.po_token_verifier)

    @property
    def shorts(self) -> Iterable[YouTube]:
        """Get the channel's Shorts, as :class:`YouTube` objects.

        :rtype: List[YouTube]
        """
        return self._tab_objects(self.shorts_url, ('short',))

    @property
    def live(self) -> Iterable[YouTube]:
        """Get the channel's live streams, past and upcoming, as
        :class:`YouTube` objects.

        :rtype: List[YouTube]
        """
        return self._tab_objects(self.live_url, ('video',))

    @property
    def lives(self) -> Iterable[YouTube]:
        """Alias of :attr:`live`."""
        return self.live

    @property
    def releases(self) -> Iterable[Playlist]:
        """Get the channel's releases (albums and singles), as
        :class:`Playlist` objects.

        :rtype: List[Playlist]
        """
        return self._tab_objects(self.releases_url, ('playlist',))

    @property
    def playlists(self) -> Iterable[Playlist]:
        """Get the channel's playlists, as :class:`Playlist` objects.

        :rtype: List[Playlist]
        """
        return self._tab_objects(self.playlists_url, ('playlist',))

    @property
    def home(self) -> "list[YouTube | Playlist | Channel]":
        """Get what the channel's home page features: the videos, Shorts,
        playlists and channels on its shelves, in page order.

        :rtype: List[Union[YouTube, Playlist, Channel]]
        """
        return [
            self._make(kind, ident)
            for kind, ident in self._tab_entries(self.featured_url, follow=False)
        ]

    @staticmethod
    def _extract_videos(raw_json: str | dict) -> tuple[list[str], str | None]:
        """Extracts videos from a raw json page

        :param raw_json: Input json (text or parsed) extracted from the page
            or the last server response
        :rtype: Tuple[List[str], Optional[str]]
        :returns: Tuple containing a list of up to 100 video watch ids and
            a continuation token, if more videos are available
        """
        initial_data = (
            json.loads(raw_json) if isinstance(raw_json, str) else raw_json
        )
        # this is the json tree structure, if the json was extracted from
        # html
        try:
            tabs = initial_data["contents"][
                "twoColumnBrowseResultsRenderer"]["tabs"]
            videos = Channel._videos_from_tabs(tabs)
        except (KeyError, IndexError, TypeError):
            try:
                # this is the json tree structure, if the json was directly sent
                # by the server in a continuation response
                important_content = initial_data[1]['response']['onResponseReceivedActions'][
                    0
                ]['appendContinuationItemsAction']['continuationItems']
                videos = important_content
            except (KeyError, IndexError, TypeError):
                try:
                    # this is the json tree structure, if the json was directly sent
                    # by the server in a continuation response
                    # no longer a list and no longer has the "response" key
                    important_content = initial_data['onResponseReceivedActions'][0][
                        'appendContinuationItemsAction']['continuationItems']
                    videos = important_content
                except (KeyError, IndexError, TypeError) as p:
                    logger.info(p)
                    return [], None

        try:
            continuation = videos[-1]['continuationItemRenderer'][
                'continuationEndpoint'
            ]['continuationCommand']['token']
            videos = videos[:-1]
        except (KeyError, IndexError):
            # if there is an error, no continuation is available
            continuation = None

        # only extract the video ids from the video data, and
        # remove duplicates
        video_ids = (Channel._video_id(item) for item in videos)
        return (
            uniqueify(
                [f"/watch?v={video_id}" for video_id in video_ids if video_id]
            ),
            continuation,
        )

    @staticmethod
    def _videos_from_tabs(tabs: list[dict]) -> list[dict]:
        """Find the video items on a channel page's tabs.

        Reads the tab YouTube marks as selected (the page that was
        requested) first, in either the current ``richGridRenderer`` layout
        or the older ``gridRenderer`` layout. Without a usable selected tab,
        falls back to the older layout at the usual videos tab position, then
        to the first tab with a non-empty ``richGridRenderer``.

        :param list tabs: The tabs of the channel page's initial data.
        :rtype: List[Dict]
        :raises KeyError: If no tab holds a video grid.
        """
        def selected(tab: dict) -> bool:
            try:
                return bool(tab["tabRenderer"].get("selected"))
            except (KeyError, TypeError, AttributeError):
                return False

        for tab in tabs:
            if selected(tab):
                items = Channel._tab_items(tab)
                if items is not None:
                    return items

        # older layout: the videos tab holds a gridRenderer
        try:
            return Channel._legacy_grid_items(tabs[1])
        except (KeyError, IndexError, TypeError):
            pass

        for tab in tabs:
            items = Channel._rich_grid_items(tab)
            if items:
                return items
        raise KeyError("no video grid found on the channel page")

    @staticmethod
    def _tab_items(tab: dict) -> list[dict] | None:
        """Get a tab's video items in either layout, or None."""
        items = Channel._rich_grid_items(tab)
        if items is not None:
            return items
        try:
            return Channel._legacy_grid_items(tab)
        except (KeyError, IndexError, TypeError):
            return None

    @staticmethod
    def _rich_grid_items(tab: dict) -> list[dict] | None:
        """Get a tab's richGridRenderer contents, or None."""
        try:
            return tab["tabRenderer"]["content"][
                "richGridRenderer"]["contents"]
        except (KeyError, TypeError):
            return None

    @staticmethod
    def _legacy_grid_items(tab: dict) -> list[dict]:
        """Get a tab's gridRenderer items from the older layout.

        :raises KeyError: If the tab doesn't use the older layout.
        """
        return tab["tabRenderer"]["content"][
            "sectionListRenderer"]["contents"][0][
            "itemSectionRenderer"]["contents"][0][
            "gridRenderer"]["items"]

    @staticmethod
    def _video_id(item: dict) -> str | None:
        """Get the video id from a video item of either layout.

        Supports ``richItemRenderer`` (``videoRenderer`` or
        ``lockupViewModel``) and ``gridVideoRenderer`` (older layout).
        Returns None for items that are not videos.

        :param dict item: A single item from the videos list.
        :rtype: Optional[str]
        """
        try:
            content = item["richItemRenderer"]["content"]
        except (KeyError, TypeError):
            content = None
        if isinstance(content, dict):
            try:
                return content["videoRenderer"]["videoId"]
            except (KeyError, TypeError):
                pass
            lockup = content.get("lockupViewModel")
            if (
                isinstance(lockup, dict)
                and lockup.get("contentType") == "LOCKUP_CONTENT_TYPE_VIDEO"
            ):
                return lockup.get("contentId")
        try:
            return item["gridVideoRenderer"]["videoId"]
        except (KeyError, TypeError):
            return None
