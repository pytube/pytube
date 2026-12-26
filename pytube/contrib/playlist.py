"""Module to download a complete playlist from a youtube channel."""
import http.client
import json
import logging
from collections.abc import Callable, Iterable, Sequence
from datetime import date, datetime

from pytube import YouTube, exceptions, extract, request
from pytube.helpers import DeferredGeneratorList, cache, install_proxy, uniqueify
from pytube.innertube import DEFAULT_CLIENT, InnerTube

logger = logging.getLogger(__name__)

# Videos per page of a playlist, and the most /next requests made to read the
# rest of one that browsing cut short.
_PAGE_SIZE = 100
_MAX_PANEL_REQUESTS = 30


class Playlist(Sequence):
    """Load a YouTube playlist with URL"""

    # Whether the watch panel can list what browsing cut short; it can't for
    # a channel's video list, which has no playlist id.
    _has_watch_panel = True

    def __init__(
        self,
        url: str,
        proxies: dict[str, str] | None = None,
        client: str = DEFAULT_CLIENT,
        po_token_verifier: Callable[[], tuple[str, str]] | None = None,
    ):
        """Construct a :class:`Playlist <Playlist>`.

        :param str url:
            A valid YouTube playlist URL.
        :param proxies:
            (Optional) A dictionary of proxies to use for web requests.
        :param str client:
            (Optional) InnerTube client the :class:`YouTube` objects of
            ``videos`` use to fetch their streams.
        :param callable po_token_verifier:
            (Optional) Passed on to the :class:`YouTube` objects of ``videos``.
        """
        if proxies:
            install_proxy(proxies)

        self._input_url = url
        self.client = client
        self.po_token_verifier = po_token_verifier

        # These need to be initialized as None for the properties.
        self._html = None
        self._ytcfg = None
        self._initial_data = None
        self._sidebar_info = None

        self._playlist_id = None

    @property
    def playlist_id(self):
        """Get the playlist id.

        :rtype: str
        """
        if self._playlist_id:
            return self._playlist_id
        self._playlist_id = extract.playlist_id(self._input_url)
        return self._playlist_id

    @property
    def playlist_url(self):
        """Get the base playlist url.

        :rtype: str
        """
        return f"https://www.youtube.com/playlist?list={self.playlist_id}"

    @property
    def html(self):
        """Get the playlist page html.

        :rtype: str
        """
        if self._html:
            return self._html
        self._html = request.get(self.playlist_url)
        return self._html

    @property
    def ytcfg(self):
        """Extract the ytcfg from the playlist page html.

        :rtype: dict
        """
        if self._ytcfg:
            return self._ytcfg
        self._ytcfg = extract.get_ytcfg(self.html)
        return self._ytcfg

    @property
    def initial_data(self):
        """Extract the initial data from the playlist page html.

        :rtype: dict
        """
        if self._initial_data:
            return self._initial_data
        else:
            self._initial_data = extract.initial_data(self.html)
            return self._initial_data

    @property
    def sidebar_info(self):
        """Extract the sidebar info from the playlist page html.

        :rtype: dict
        """
        if self._sidebar_info:
            return self._sidebar_info
        try:
            self._sidebar_info = self.initial_data['sidebar'][
                'playlistSidebarRenderer']['items']
        except KeyError:
            error = self._page_error()
            if error is not None:
                raise exceptions.PlaylistUnavailable(
                    self.playlist_id, error or 'YouTube reported an error'
                ) from None
            raise
        return self._sidebar_info

    def _page_error(self) -> str | None:
        """Return the text of an error alert on the playlist page, if any."""
        for alert in self.initial_data.get('alerts', []):
            renderer = alert.get('alertRenderer') or alert.get(
                'alertWithButtonRenderer') or {}
            if renderer.get('type') != 'ERROR':
                continue
            text = renderer.get('text', {})
            if 'simpleText' in text:
                return text['simpleText']
            return ''.join(run.get('text', '') for run in text.get('runs', []))
        return None

    def _unavailable_id(self) -> str:
        try:
            return self.playlist_id
        except exceptions.PytubeError:
            return self._input_url

    def _has_metadata_only(self) -> bool:
        """True when the page has no sidebar and shows no error alert."""
        return 'sidebar' not in self.initial_data and self._page_error() is None

    def _metadata(self) -> dict:
        """Playlist metadata from the page, used when it has no sidebar."""
        return self.initial_data.get('metadata', {}).get(
            'playlistMetadataRenderer', {})

    @property
    def yt_api_key(self):
        """Extract the INNERTUBE_API_KEY from the playlist ytcfg.

        :rtype: str
        """
        return self.ytcfg['INNERTUBE_API_KEY']

    @property
    def visitor_data(self) -> str | None:
        """The ``visitorData`` of the page, which YouTube wants back with
        each continuation request.

        :rtype: Optional[str]
        """
        return self._visitor_data_of(self.ytcfg, self.initial_data)

    @staticmethod
    def _visitor_data_of(ytcfg: dict, initial_data: dict) -> str | None:
        client = ytcfg.get('INNERTUBE_CONTEXT', {}).get('client', {})
        return (
            ytcfg.get('VISITOR_DATA')
            or client.get('visitorData')
            or initial_data.get('responseContext', {}).get('visitorData')
        )

    def _paginate(
        self, until_watch_id: str | None = None
    ) -> Iterable[list[str]]:
        """Parse the video links from the page source, yields the /watch?v=
        part from video link

        :param until_watch_id Optional[str]: YouTube video watch id until
            which the playlist should be read.

        :rtype: Iterable[List[str]]
        :returns: Iterable of lists of YouTube watch ids
        """
        stop = f"/watch?v={until_watch_id}"
        for page in self._pages():
            if until_watch_id and stop in page:
                yield page[:page.index(stop)]
                return
            yield page

    def _pages(self) -> Iterable[list[str]]:
        """Yield the /watch?v= paths of each page of the playlist."""
        page = extract.initial_data(self.html)
        videos_urls, continuation = self._extract_videos(page)
        if not videos_urls and continuation is None:
            # An error page has no videos; say why instead of yielding none.
            error = self._page_error()
            if error is not None:
                raise exceptions.PlaylistUnavailable(
                    self._unavailable_id(), error or 'YouTube reported an error')
        yield videos_urls
        seen = set(videos_urls)
        last_path = videos_urls[-1] if videos_urls else None

        # A page holds up to 100 videos; if it ends with a continuation there
        # are more.
        innertube = InnerTube('WEB')
        while continuation:
            logger.debug("loading more videos: %s", continuation)
            page = innertube.browse(
                continuation=continuation, visitor_data=self.visitor_data
            )
            videos_urls, continuation = self._extract_videos(page)
            seen.update(videos_urls)
            last_path = videos_urls[-1] if videos_urls else last_path
            yield videos_urls

        # Browsing is known to stop early on long playlists, with a full last
        # page and no continuation, or a response with nothing in it. Ask the
        # watch panel for the rest; it ends at once when nothing is left.
        if (
            self._has_watch_panel
            and last_path
            # Repeated videos count towards a full page.
            and (self._page_size(page) >= _PAGE_SIZE or not videos_urls)
        ):
            yield from self._watch_panel_pages(last_path, seen)

    def _watch_panel_pages(
        self, last_path: str, seen: set[str]
    ) -> Iterable[list[str]]:
        """Yield the videos after ``last_path`` from the playlist's watch panel.

        The panel is what the player shows next to a video playing from the
        playlist. It lists a few hundred videos around the playing one, so
        walking it from the last known video reaches the rest of a playlist
        that browsing cut short.

        :param str last_path: ``/watch?v=`` path of the last video found.
        :param set seen: Paths found so far; new ones are added to it.
        """
        innertube = InnerTube('WEB')
        innertube.insert_visitor_data(self.visitor_data)
        for _ in range(_MAX_PANEL_REQUESTS):
            try:
                panel = innertube.next(
                    video_id=last_path.split('=', 1)[1],
                    playlist_id=self.playlist_id,
                )
            except (OSError, http.client.HTTPException, ValueError) as e:
                # The videos found so far stand: the list may well be whole.
                logger.warning(
                    'Could not ask the watch panel of %s for more videos: %s',
                    self.playlist_id, e,
                )
                return
            paths = uniqueify([
                f"/watch?v={video_id}"
                for video_id in _panel_video_ids(panel)
            ])
            new = [path for path in paths if path not in seen]
            if not new:
                return
            seen.update(new)
            yield new
            last_path = new[-1]
        logger.warning(
            'Stopped reading the watch panel of %s after %d requests; the '
            'playlist may have more videos.',
            self.playlist_id, _MAX_PANEL_REQUESTS,
        )

    @staticmethod
    def _page_items(raw_json: str | dict) -> list:
        """The entries of a page or continuation response, as they came."""
        initial_data = (
            json.loads(raw_json) if isinstance(raw_json, str) else raw_json
        )
        videos = _playlist_page_items(initial_data)
        if videos is None:
            try:
                # this is the json tree structure, if the json was directly sent
                # by the server in a continuation response
                # no longer a list and no longer has the "response" key
                videos = initial_data['onResponseReceivedActions'][0][
                    'appendContinuationItemsAction']['continuationItems']
            except (KeyError, IndexError, TypeError) as p:
                logger.info(p)
                return []
        return videos

    def _page_size(self, raw_json: str | dict) -> int:
        """How many videos a page listed, repeated ones included."""
        return sum(1 for item in self._page_items(raw_json) if _video_id(item))

    @staticmethod
    def _extract_videos(raw_json: str | dict) -> tuple[list[str], str | None]:
        """Extracts videos from a raw json page

        :param raw_json: Input json (text or parsed) extracted from the page
            or the last server response
        :rtype: Tuple[List[str], Optional[str]]
        :returns: Tuple containing a list of up to 100 video watch ids and
            a continuation token, if more videos are available
        """
        videos = Playlist._page_items(raw_json)

        continuation = None
        if videos:
            continuation = _continuation_token(videos[-1])
            if continuation:
                videos = videos[:-1]
            elif _is_continuation_marker(videos[-1]):
                # YouTube says there are more videos, but in a shape this
                #  version can't read: say so rather than stop silently.
                logger.warning(
                    'Playlist has more videos, but the continuation token '
                    'could not be read; the video list is incomplete.'
                )

        # remove duplicates
        return (
            uniqueify(
                [
                    f"/watch?v={video_id}"
                    for video_id in map(_video_id, videos)
                    if video_id
                ]
            ),
            continuation,
        )

    def trimmed(self, video_id: str) -> Iterable[str]:
        """Retrieve a list of YouTube video URLs trimmed at the given video ID

        i.e. if the playlist has video IDs 1,2,3,4 calling trimmed(3) returns
        [1,2]
        :type video_id: str
            video ID to trim the returned list of playlist URLs at
        :rtype: List[str]
        :returns:
            List of video URLs from the playlist trimmed at the given ID
        """
        for page in self._paginate(until_watch_id=video_id):
            yield from (self._video_url(watch_path) for watch_path in page)

    def url_generator(self):
        """Generator that yields video URLs.

        :Yields: Video URLs
        """
        for page in self._paginate():
            for video in page:
                yield self._video_url(video)

    @property  # type: ignore
    @cache
    def video_urls(self) -> DeferredGeneratorList:
        """Complete links of all the videos in playlist

        :rtype: List[str]
        :returns: List of video URLs
        """
        # Check before the list is cached, so every call on an unavailable
        # playlist raises rather than only the first.
        if 'sidebar' not in self.initial_data:
            error = self._page_error()
            if error is not None:
                raise exceptions.PlaylistUnavailable(
                    self._unavailable_id(), error or 'YouTube reported an error')
        return DeferredGeneratorList(self.url_generator())

    def videos_generator(self):
        for url in self.video_urls:
            yield YouTube(
                url, client=self.client,
                po_token_verifier=self.po_token_verifier,
            )

    @property
    def videos(self) -> Iterable[YouTube]:
        """Yields YouTube objects of videos in this playlist

        :rtype: List[YouTube]
        :returns: List of YouTube
        """
        return DeferredGeneratorList(self.videos_generator())

    def __getitem__(self, i: slice | int) -> str | list[str]:
        return self.video_urls[i]

    def __len__(self) -> int:
        return len(self.video_urls)

    def __repr__(self) -> str:
        return f"{repr(self.video_urls)}"

    @property
    @cache
    def last_updated(self) -> date | None:
        """Extract the date that the playlist was last updated.

        For some playlists, this will be a specific date, which is returned as a datetime
        object. For other playlists, this is an estimate such as "1 week ago". Due to the
        fact that this value is returned as a string, pytube does a best-effort parsing
        where possible, and returns the raw string where it is not possible.

        :return: Date of last playlist update where possible, else the string provided
        :rtype: datetime.date
        """
        last_updated_text = self.sidebar_info[0]['playlistSidebarPrimaryInfoRenderer'][
            'stats'][2]['runs'][1]['text']
        try:
            date_components = last_updated_text.split()
            month = date_components[0]
            day = date_components[1].strip(',')
            year = date_components[2]
            return datetime.strptime(
                f"{month} {day:0>2} {year}", "%b %d %Y"
            ).date()
        except (IndexError, KeyError):
            return last_updated_text

    @property
    @cache
    def title(self) -> str | None:
        """Extract playlist title

        :return: playlist title (name)
        :rtype: Optional[str]
        """
        if self._has_metadata_only() and self._metadata().get('title'):
            return self._metadata()['title']
        return self.sidebar_info[0]['playlistSidebarPrimaryInfoRenderer'][
            'title']['runs'][0]['text']

    @property
    def description(self) -> str:
        if self._has_metadata_only() and 'title' in self._metadata():
            return self._metadata().get('description', '')
        description = self.sidebar_info[0]['playlistSidebarPrimaryInfoRenderer'][
            'description']
        if len(description) == 0:
            return ""

        return description['simpleText']

    @property
    def length(self):
        """Extract the number of videos in the playlist.

        :return: Playlist video count
        :rtype: int
        """
        count_text = self.sidebar_info[0]['playlistSidebarPrimaryInfoRenderer'][
            'stats'][0]['runs'][0]['text']
        count_text = count_text.replace(',','')
        return int(count_text)

    @property
    def views(self):
        """Extract view count for playlist.

        :return: Playlist view count
        :rtype: int
        """
        # "1,234,567 views" or "No views"
        views_text = self.sidebar_info[0]['playlistSidebarPrimaryInfoRenderer'][
            'stats'][1]['simpleText']
        if views_text == "No views":
            return 0
        # "1,234,567"
        count_text = views_text.split()[0]
        # "1234567"
        count_text = count_text.replace(',', '')
        return int(count_text)

    @property
    def owner(self):
        """Extract the owner of the playlist.

        :return: Playlist owner name.
        :rtype: str
        """
        return self.sidebar_info[1]['playlistSidebarSecondaryInfoRenderer'][
            'videoOwner']['videoOwnerRenderer']['title']['runs'][0]['text']

    @property
    def owner_id(self):
        """Extract the channel_id of the owner of the playlist.

        :return: Playlist owner's channel ID.
        :rtype: str
        """
        return self.sidebar_info[1]['playlistSidebarSecondaryInfoRenderer'][
            'videoOwner']['videoOwnerRenderer']['title']['runs'][0][
            'navigationEndpoint']['browseEndpoint']['browseId']

    @property
    def owner_url(self):
        """Create the channel url of the owner of the playlist.

        :return: Playlist owner's channel url.
        :rtype: str
        """
        return f'https://www.youtube.com/channel/{self.owner_id}'

    @property
    def thumbnail_url(self) -> str | None:
        """Get the thumbnail of the playlist, which is its first video's.

        :return: Thumbnail url, or None if the page has none
        :rtype: Optional[str]
        """
        try:
            thumbnails = self.initial_data['microformat'][
                'microformatDataRenderer']['thumbnail']['thumbnails']
            return thumbnails[-1]['url']
        except (KeyError, IndexError, TypeError):
            pass
        try:
            thumbnails = self.sidebar_info[0]['playlistSidebarPrimaryInfoRenderer'][
                'thumbnailRenderer']['playlistVideoThumbnailRenderer'][
                'thumbnail']['thumbnails']
            return thumbnails[-1]['url']
        except (KeyError, IndexError, TypeError):
            return None

    @staticmethod
    def _video_url(watch_path: str):
        return f"https://www.youtube.com{watch_path}"


def _playlist_page_items(initial_data: dict) -> list[dict] | None:
    """Return the video items of a playlist page, or None if it has none.

    Older pages wrap the videos in a ``playlistVideoListRenderer``; current
    pages list ``lockupViewModel`` items directly in the item section. Pages
    with submenus put the videos in a later section.
    """
    try:
        section_contents = initial_data["contents"][
            "twoColumnBrowseResultsRenderer"][
            "tabs"][0]["tabRenderer"]["content"][
            "sectionListRenderer"]["contents"]
    except (KeyError, IndexError, TypeError):
        return None

    for section in section_contents:
        items = section.get("itemSectionRenderer", {}).get("contents") or []
        for item in items:
            if "playlistVideoListRenderer" in item:
                return item["playlistVideoListRenderer"].get("contents", [])
            if "richGridRenderer" in item:
                # Playlists of Shorts list them in a grid.
                return item["richGridRenderer"].get("contents", [])
        if any(_video_id(item) for item in items):
            return items
    return None


def _video_id(item: dict) -> str | None:
    """Return the video id of a playlist item, in any page layout."""
    if "richItemRenderer" in item:
        item = item["richItemRenderer"].get("content") or {}
    if "playlistVideoRenderer" in item:
        return item["playlistVideoRenderer"].get("videoId")
    if "reelItemRenderer" in item:
        return item["reelItemRenderer"].get("videoId")
    short = item.get("shortsLockupViewModel")
    if short:
        return _short_id(short)
    lockup = item.get("lockupViewModel")
    if lockup and lockup.get("contentType") == "LOCKUP_CONTENT_TYPE_VIDEO":
        return lockup.get("contentId")
    return None


def _short_id(short: dict) -> str | None:
    """Return the video id of a ``shortsLockupViewModel``."""
    try:
        return short["onTap"]["innertubeCommand"]["reelWatchEndpoint"]["videoId"]
    except (KeyError, TypeError):
        entity_id = short.get("entityId") or ""
        return entity_id.removeprefix("shorts-shelf-item-") or None


def _panel_video_ids(next_response: dict) -> list[str]:
    """Return the video ids of the playlist panel of a ``next`` response."""
    try:
        panel = next_response["contents"]["twoColumnWatchNextResults"][
            "playlist"]["playlist"]["contents"]
    except (KeyError, TypeError):
        return []
    ids = []
    for entry in panel:
        renderer = entry.get("playlistPanelVideoRenderer")
        if renderer is None:
            renderer = entry.get("playlistPanelVideoWrapperRenderer", {}).get(
                "primaryRenderer", {}).get("playlistPanelVideoRenderer")
        if renderer and renderer.get("videoId"):
            ids.append(renderer["videoId"])
    return ids


def _is_continuation_marker(item: dict) -> bool:
    return (
        "continuationItemRenderer" in item
        or "continuationItemViewModel" in item
    )


def _continuation_token(item: dict) -> str | None:
    """Return the continuation token of a playlist's last item, if it has one."""
    try:
        if "continuationItemViewModel" in item:
            return item["continuationItemViewModel"]["continuationCommand"][
                "innertubeCommand"]["continuationCommand"]["token"]
        endpoint = item["continuationItemRenderer"]["continuationEndpoint"]
    except (KeyError, TypeError):
        return None
    try:
        # When querying the first page this seems to be the json tree structure
        return endpoint['commandExecutorCommand']['commands'][-1][
            'continuationCommand']['token']
    except (KeyError, IndexError, TypeError):
        pass
    try:
        # All pages following the first seem to have the json tree structure
        return endpoint['continuationCommand']['token']
    except (KeyError, TypeError):
        return None
