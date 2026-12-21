# -*- coding: utf-8 -*-
"""Module for interacting with a user's youtube channel."""
import json
import logging
from typing import Dict, List, Optional, Tuple

from pytube import extract, Playlist, request
from pytube.helpers import uniqueify

logger = logging.getLogger(__name__)


class Channel(Playlist):
    def __init__(self, url: str, proxies: Optional[Dict[str, str]] = None):
        """Construct a :class:`Channel <Channel>`.

        :param str url:
            A valid YouTube channel URL.
        :param proxies:
            (Optional) A dictionary of proxies to use for web requests.
        """
        super().__init__(url, proxies)

        self.channel_uri = extract.channel_name(url)

        self.channel_url = (
            f"https://www.youtube.com{self.channel_uri}"
        )

        self.videos_url = self.channel_url + '/videos'
        self.playlists_url = self.channel_url + '/playlists'
        self.community_url = self.channel_url + '/community'
        self.featured_channels_url = self.channel_url + '/channels'
        self.about_url = self.channel_url + '/about'

        # Possible future additions
        self._playlists_html = None
        self._community_html = None
        self._featured_channels_html = None
        self._about_html = None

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
    def _extract_videos(raw_json: str) -> Tuple[List[str], Optional[str]]:
        """Extracts videos from a raw json page

        :param str raw_json: Input json extracted from the page or the last
            server response
        :rtype: Tuple[List[str], Optional[str]]
        :returns: Tuple containing a list of up to 100 video watch ids and
            a continuation token, if more videos are available
        """
        initial_data = json.loads(raw_json)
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
    def _videos_from_tabs(tabs: List[Dict]) -> List[Dict]:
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
        def selected(tab: Dict) -> bool:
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
    def _tab_items(tab: Dict) -> Optional[List[Dict]]:
        """Get a tab's video items in either layout, or None."""
        items = Channel._rich_grid_items(tab)
        if items is not None:
            return items
        try:
            return Channel._legacy_grid_items(tab)
        except (KeyError, IndexError, TypeError):
            return None

    @staticmethod
    def _rich_grid_items(tab: Dict) -> Optional[List[Dict]]:
        """Get a tab's richGridRenderer contents, or None."""
        try:
            return tab["tabRenderer"]["content"][
                "richGridRenderer"]["contents"]
        except (KeyError, TypeError):
            return None

    @staticmethod
    def _legacy_grid_items(tab: Dict) -> List[Dict]:
        """Get a tab's gridRenderer items from the older layout.

        :raises KeyError: If the tab doesn't use the older layout.
        """
        return tab["tabRenderer"]["content"][
            "sectionListRenderer"]["contents"][0][
            "itemSectionRenderer"]["contents"][0][
            "gridRenderer"]["items"]

    @staticmethod
    def _video_id(item: Dict) -> Optional[str]:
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
