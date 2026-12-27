"""
This module implements the core developer interface for pytube.

The problem domain of the :class:`YouTube <YouTube> class focuses almost
exclusively on the developer interface. Pytube offloads the heavy lifting to
smaller peripheral modules and functions.

"""
import http.client
import logging
from collections.abc import Callable
from typing import Any
from urllib.error import HTTPError

import pytube
import pytube.exceptions as exceptions
from pytube import (
    Stream,
    StreamQuery,
    extract,
    playability,
    request,
    sabr,
    video_details,
)
from pytube.helpers import install_proxy
from pytube.innertube import (
    CLIENT_UNAVAILABLE_REASONS,
    DEFAULT_CLIENT,
    FALLBACK_CLIENTS,
    InnerTube,
    requires_js_player,
)
from pytube.metadata import YouTubeMetadata
from pytube.monostate import Monostate

logger = logging.getLogger(__name__)

# Seconds to wait for the watch page or the next endpoint when they are only
# needed for the description fallback or the other optional fields.
DESCRIPTION_FALLBACK_TIMEOUT = 10

# What a best-effort read of the ``next`` endpoint can fail with.
_FALLBACK_ERRORS = (
    OSError, http.client.HTTPException, ValueError, exceptions.PytubeError
)

_PRIVATE_REASONS = (
    'This is a private video. Please sign in to verify that you may see it.',
    'This video is private.',
    'This video is private',
)
_AGE_RESTRICTED_REASONS = (
    'Sign in to confirm your age',
    'This video may be inappropriate for some users.',
)


class YouTube:
    """Core developer interface for pytube."""

    def __init__(
        self,
        url: str,
        on_progress_callback: Callable[[Any, bytes, int], None] | None = None,
        on_complete_callback: Callable[[Any, str | None], None] | None = None,
        proxies: dict[str, str] = None,
        use_oauth: bool = False,
        allow_oauth_cache: bool = True,
        client: str = DEFAULT_CLIENT,
        po_token_verifier: Callable[[], tuple[str, str]] | None = None,
    ):
        """Construct a :class:`YouTube <YouTube>`.

        :param str url:
            A valid YouTube watch URL.
        :param func on_progress_callback:
            (Optional) User defined callback function for stream download
            progress events.
        :param func on_complete_callback:
            (Optional) User defined callback function for stream download
            complete events.
        :param dict proxies:
            (Optional) A dict mapping protocol to proxy address which will be used by pytube.
        :param bool use_oauth:
            (Optional) Prompt the user to authenticate to YouTube.
            If allow_oauth_cache is set to True, the user should only be prompted once.
        :param bool allow_oauth_cache:
            (Optional) Cache OAuth tokens locally on the machine. Defaults to True.
            These tokens are only generated if use_oauth is set to True as well.
        :param str client:
            (Optional) InnerTube client used to fetch the streams. Defaults to
            VISION_OS, which returns adaptive streams only. If YouTube says
            the video isn't available to it, the clients in
            ``YouTube.fallback_clients`` are tried in turn (none by default).
            Formats a client gets no url for (IOS, for one) are downloaded
            through SABR; see :mod:`pytube.sabr`.
        :param callable po_token_verifier:
            (Optional) Zero-arg callable returning ``(visitor_data, po_token)``
            for BotGuard-gated clients. Called once lazily on first player
            request so core pytube stays dependency-free.
        """
        for name, callback in (
            ('on_progress_callback', on_progress_callback),
            ('on_complete_callback', on_complete_callback),
        ):
            if callback is not None and not callable(callback):
                raise TypeError(
                    f'{name} must be a function or None, not '
                    f'{type(callback).__name__} ({callback!r}). '
                    "Pass the client by keyword: YouTube(url, client='WEB')."
                )

        self._js: str | None = None  # js fetched by js_url
        self._js_url: str | None = None  # the url to the js, parsed from watch html

        self._vid_info: dict | None = None  # content fetched from innertube/player
        # InnerTube client that produced _vid_info
        self._vid_info_client: str | None = None
        self._visitor_data: str | None = None
        self._po_token: str | None = None
        self._po_token_fetched: bool = False
        self.po_token_verifier = po_token_verifier

        self._watch_html: str | None = None  # the html of /watch?v=<video_id>
        self._embed_html: str | None = None
        self._player_config_args: dict | None = None  # inline js in the html containing
        self._age_restricted: bool | None = None

        self._fmt_streams: list[Stream] | None = None

        self._initial_data = None
        self._metadata: YouTubeMetadata | None = None
        self._chapters: list | None = None
        self._key_moments: list | None = None
        self._vid_details: dict | None = None  # content fetched from innertube/next
        self._web_player_response: dict | None = None
        # The InnerTube of each client's player request, for its OAuth tokens
        self._player_innertubes: dict[str, InnerTube] = {}
        self._web_caption_tracks: list[pytube.Caption] | None = None

        # video_id part of /watch?v=<video_id>
        self.video_id = extract.video_id(url)

        self.watch_url = f"https://youtube.com/watch?v={self.video_id}"
        self.embed_url = f"https://www.youtube.com/embed/{self.video_id}"

        # Shared between all instances of `Stream` (Borg pattern).
        self.stream_monostate = Monostate(
            on_progress=on_progress_callback, on_complete=on_complete_callback,
            video_id=self.video_id,
        )

        if proxies:
            install_proxy(proxies)

        self._author = None
        self._title = None
        self._publish_date = None

        self.use_oauth = use_oauth
        self.allow_oauth_cache = allow_oauth_cache

        self.client = client
        self.fallback_clients = [c for c in FALLBACK_CLIENTS if c != client]

    def __repr__(self):
        return f'<pytube.__main__.YouTube object: videoId={self.video_id}>'

    def __eq__(self, o: object) -> bool:
        # Compare types and urls, if they're same return true, else return false.
        return type(o) is type(self) and o.watch_url == self.watch_url

    @property
    def watch_html(self):
        if self._watch_html:
            return self._watch_html
        self._watch_html = request.get(url=self.watch_url)
        return self._watch_html

    @property
    def embed_html(self):
        if self._embed_html:
            return self._embed_html
        self._embed_html = request.get(url=self.embed_url)
        return self._embed_html

    @property
    def age_restricted(self):
        if self._age_restricted:
            return self._age_restricted
        self._age_restricted = extract.is_age_restricted(self.watch_html)
        return self._age_restricted

    @property
    def js_url(self):
        if self._js_url:
            return self._js_url

        if self.age_restricted:
            self._js_url = extract.js_url(self.embed_html)
        else:
            self._js_url = extract.js_url(self.watch_html)

        return self._js_url

    @property
    def js(self):
        if self._js:
            return self._js

        # If the js_url doesn't match the cached url, fetch the new js and update
        #  the cache; otherwise, load the cache.
        if pytube.__js_url__ != self.js_url:
            self._js = request.get(self.js_url)
            pytube.__js__ = self._js
            pytube.__js_url__ = self.js_url
        else:
            self._js = pytube.__js__

        return self._js

    @property
    def initial_data(self):
        if self._initial_data:
            return self._initial_data
        self._initial_data = extract.initial_data(self.watch_html)
        return self._initial_data

    @property
    def streaming_data(self):
        """Return streamingData from video info."""
        if 'streamingData' in self.vid_info:
            return self.vid_info['streamingData']

        # Say why YouTube won't play the video, rather than asking the
        # age-gate client about a video that isn't age gated.
        self.check_availability()

        self.bypass_age_gate()
        if 'streamingData' not in self.vid_info:
            raise exceptions.InnerTubeResponseError(
                self.video_id, self._vid_info_client
            )
        return self.vid_info['streamingData']

    @property
    def fmt_streams(self):
        """Returns a list of streams if they have been initialized.

        If the streams have not been initialized, finds all relevant
        streams and initializes them.
        """
        self.check_availability()
        if self._fmt_streams:
            return self._fmt_streams

        self._fmt_streams = []

        stream_manifest = extract.apply_descrambler(self.streaming_data)

        # Clients such as VISION_OS return stream urls that work as
        # they are, so base.js is only fetched for clients that need it.
        if self._requires_js_player:
            # If the cached js doesn't work, try fetching a new js file
            # https://github.com/pytube/pytube/issues/1054
            try:
                extract.apply_signature(
                    stream_manifest, self.vid_info, self.js, self.js_url
                )
            except exceptions.ExtractError:
                # To force an update to the js file, we clear the cache and retry
                self._js = None
                self._js_url = None
                pytube.__js__ = None
                pytube.__js_url__ = None
                extract.apply_signature(
                    stream_manifest, self.vid_info, self.js, self.js_url
                )

        if self._po_token:
            extract.apply_po_token(stream_manifest, self.vid_info, self._po_token)

        # Formats with no url are served through server ABR (SABR), if the
        # response says how to reach its server.
        sabr_source = self._sabr_source()

        # build instances of :class:`Stream <Stream>`
        # Initialize stream objects
        for stream in stream_manifest:
            if 'url' not in stream:
                if sabr_source is None:
                    logger.debug('skipping itag %s with no url', stream.get('itag'))
                    continue
                stream = {**stream, 'sabr': sabr_source}
            video = Stream(
                stream=stream,
                monostate=self.stream_monostate,
                po_token=self._po_token,
            )
            self._fmt_streams.append(video)

        self.stream_monostate.title = self.title
        self.stream_monostate.duration = self.length

        return self._fmt_streams

    def _sabr_source(self) -> sabr.SabrSource | None:
        """How to download url-less formats, or None if vid_info has no SABR."""
        client = self._vid_info_client
        source = sabr.SabrSource.from_player_response(
            self.vid_info,
            InnerTube(client=client) if client else None,
            po_token=self._po_token,
        )
        if source is not None and self._requires_js_player:
            # Web clients' SABR server urls carry an ``n`` too.
            source.url = extract.apply_n_to_url(source.url, self.js, self.js_url)
        if source is not None and client:
            source.reload = lambda token: self._reload_sabr_source(source, token)
        return source

    def _reload_sabr_source(self, source: sabr.SabrSource, token: str) -> None:
        """Fetch the player response again, as a SABR server asked.

        :param SabrSource source:
            The source to update; every stream of the video shares it.
        :param str token:
            The server's ``reloadPlaybackParams`` token.
        """
        client = self._vid_info_client
        innertube = InnerTube(
            client=client,
            use_oauth=self.use_oauth,
            allow_cache=self.allow_oauth_cache
        )
        # Without a token cache, signing in again would stop to ask the user.
        signed_in = self._player_innertubes.get(client)
        if signed_in is not None and not innertube.access_token:
            innertube.access_token = signed_in.access_token
            innertube.refresh_token = signed_in.refresh_token
            innertube.expires = signed_in.expires
        self._player_innertubes[client] = innertube
        # Only what is at hand: looking it up takes requests with no timeout.
        innertube.insert_visitor_data(self._visitor_data)
        innertube.insert_po_token(self._po_token)
        if requires_js_player(client):
            innertube.insert_signature_timestamp(self._sts_or_none())
        timeout = (
            {} if source.timeout is None else {'timeout': source.timeout}
        )
        fresh = sabr.SabrSource.from_player_response(
            innertube.player(self.video_id, reload_token=token, **timeout),
            innertube,
        )
        if fresh is None:
            raise exceptions.SABRReloadRequired(token.encode('utf-8'))
        if self._requires_js_player:
            # As for the first url, in _sabr_source.
            fresh.url = extract.apply_n_to_url(fresh.url, self.js, self.js_url)
        source.update(fresh)

    def check_availability(self):
        """Check whether the video is available.

        Raises different exceptions based on why the video is unavailable,
        otherwise does nothing. Reads the playability status of the
        player response, so the watch page isn't needed. All of them are
        :class:`VideoUnavailable <pytube.exceptions.VideoUnavailable>`:
        for instance ``VideoPrivate``, ``MembersOnly``, ``AgeRestrictedError``,
        ``VideoRegionBlocked``, ``VideoBlockedByCopyright``, ``BotDetection``
        (YouTube wants to confirm you are not a bot) and ``LoginRequired``.
        """
        status, messages = extract.playability_status(self.vid_info)
        player_status = self.vid_info.get('playabilityStatus', {})
        if status is None:
            # No reason or messages, but there can still be a status.
            status = player_status.get('status')
        if (
            status not in playability.FAILING_STATUSES
            and 'streamingData' in self.vid_info
        ):
            # Playable, or a status pytube doesn't know that has streams.
            status = 'OK'

        error = playability.playability_error(
            self.video_id, status, playability.reason_text(player_status, messages)
        )
        # With OAuth the age check is passed, so it isn't an error.
        if error and not (type(error) is exceptions.AgeRestrictedError and self.use_oauth):
            raise error

    @property
    def _requires_js_player(self) -> bool:
        """Whether the streams in vid_info need deciphering with base.js.

        vid_info set from elsewhere (no known client) is deciphered as before.
        """
        if self._vid_info_client is None:
            return True
        return InnerTube(client=self._vid_info_client).require_js_player

    def _sts_or_none(self) -> int | None:
        """:attr:`signature_timestamp`, or None if the player can't be had.

        Sent without it, YouTube may refuse the request, so it is not fatal.
        """
        try:
            return self.signature_timestamp
        except _FALLBACK_ERRORS as e:
            logger.debug('No signatureTimestamp: %s', e)
            return None

    @property
    def signature_timestamp(self) -> int | None:
        """The ``signatureTimestamp`` of the player's base.js, which clients
        that decipher stream urls send in their player requests.

        :rtype: int
        """
        return extract.signature_timestamp(self.js)

    @property
    def server_abr_streaming_url(self) -> str | None:
        """The ``serverAbrStreamingUrl`` of the player response, where SABR
        streams are downloaded from; None if it has none.

        :rtype: str
        """
        return _as_dict(self.vid_info.get('streamingData')).get(
            'serverAbrStreamingUrl'
        )

    @property
    def video_playback_ustreamer_config(self) -> str | None:
        """The ``videoPlaybackUstreamerConfig`` of the player response, as
        sent (base64) to the SABR server; None if it has none.

        :rtype: str
        """
        config = self.vid_info
        for key in ('playerConfig', 'mediaCommonConfig',
                    'mediaUstreamerRequestConfig'):
            config = _as_dict(config.get(key))
        return config.get('videoPlaybackUstreamerConfig')

    @property
    def po_token(self) -> str | None:
        """The PO token the streams' urls carry as ``pot``.

        Set by ``po_token_verifier`` when the first player request is made, or
        assign it before using :attr:`streams`.

        :rtype: str
        """
        return self._po_token

    @po_token.setter
    def po_token(self, value: str | None):
        self._po_token = value

    @property
    def visitor_data(self) -> str | None:
        """The visitorData YouTube expects with player requests.

        Taken from a WEB client player response, or else from the watch
        page. Returns None if neither has one, and the request is then sent
        without it.

        :rtype: str
        """
        if self._visitor_data:
            return self._visitor_data

        try:
            response = InnerTube(client='WEB').player(self.video_id)
            self._visitor_data = extract.visitor_data(response['responseContext'])
        except Exception as e:  # noqa: B902 -- best effort, request still sent
            logger.debug('No visitorData from the WEB client: %s', e)
            self._visitor_data = None
        if self._visitor_data:
            return self._visitor_data

        try:
            self._visitor_data = extract.visitor_data(
                self.initial_data['responseContext']
            )
        except Exception as e:  # noqa: B902 -- the watch page can be blocked
            logger.debug('No visitorData in the watch page: %s', e)
            self._visitor_data = None
        return self._visitor_data

    def _player_response(self, client: str) -> dict:
        """Call the innertube player endpoint with the given client."""
        innertube = InnerTube(
            client=client,
            use_oauth=self.use_oauth,
            allow_cache=self.allow_oauth_cache
        )
        if self.po_token_verifier and not self._po_token_fetched:
            visitor_data, po_token = self.po_token_verifier()
            self._po_token_fetched = True
            if visitor_data:
                self._visitor_data = visitor_data
            if po_token:
                self._po_token = po_token
        innertube.insert_visitor_data(self.visitor_data)
        innertube.insert_po_token(self._po_token)
        if requires_js_player(client):
            innertube.insert_signature_timestamp(self._sts_or_none())
        self._player_innertubes[client] = innertube
        return innertube.player(self.video_id)

    @property
    def vid_info(self):
        """Parse the raw vid info and return the parsed result.

        :rtype: Dict[Any, Any]
        """
        if self._vid_info:
            return self._vid_info

        client = self.client
        innertube_response = self._player_response(client)

        # Some clients can't play some videos; YouTube then says so in
        # playabilityStatus, and the next client is tried.
        for fallback in self.fallback_clients:
            status = innertube_response.get('playabilityStatus', {})
            if (
                status.get('status') == 'UNPLAYABLE'
                and status.get('reason') in CLIENT_UNAVAILABLE_REASONS
            ):
                logger.warning(
                    '%s client returned "%s", trying %s',
                    client, status.get('reason'), fallback
                )
                client = fallback
                innertube_response = self._player_response(client)
            elif 'streamingData' not in innertube_response:
                # The response says nothing more than that it has no streams
                # (a PO token or bot check, say); another client may have.
                logger.warning(
                    '%s client returned no streams, trying %s',
                    client, fallback
                )
                try:
                    other = self._player_response(fallback)
                except (HTTPError, *_FALLBACK_ERRORS) as e:
                    logger.debug('%s client failed: %s', fallback, e)
                    continue
                if 'streamingData' in other:
                    client, innertube_response = fallback, other
            else:
                break

        self._vid_info = innertube_response
        self._vid_info_client = client
        return self._vid_info

    def bypass_age_gate(self):
        """Attempt to update the vid_info by bypassing the age gate."""
        innertube = InnerTube(
            client='ANDROID_EMBED',
            use_oauth=self.use_oauth,
            allow_cache=self.allow_oauth_cache
        )
        try:
            innertube_response = innertube.player(self.video_id)
        except HTTPError as e:
            # The age-gate client is often turned away outright, which says
            # nothing about the video.
            raise exceptions.InnerTubeResponseError(
                self.video_id, 'ANDROID_EMBED'
            ) from e

        playability_status = innertube_response['playabilityStatus'].get('status', None)

        # If we still can't access the video, raise an exception
        # (tier 3 age restriction)
        if playability_status == 'UNPLAYABLE':
            raise exceptions.AgeRestrictedError(self.video_id)

        self._vid_info = innertube_response
        self._vid_info_client = 'ANDROID_EMBED'
        self._player_innertubes['ANDROID_EMBED'] = innertube

    @property
    def caption_tracks(self) -> list[pytube.Caption]:
        """Get a list of :class:`Caption <Caption>`.

        :rtype: List[Caption]
        """
        tracks = self._caption_tracks_of(self.vid_info)
        if tracks:
            return tracks
        # The stream client may serve no captions for a video that has some;
        # the WEB client is then asked, once.
        if self._web_caption_tracks is None:
            try:
                self._web_caption_tracks = self._caption_tracks_of(
                    self._web_player()
                )
            except _FALLBACK_ERRORS as e:
                logger.debug('No captions from the WEB client: %s', e)
                return []
        return self._web_caption_tracks

    @staticmethod
    def _caption_tracks_of(player_response: dict) -> list[pytube.Caption]:
        raw_tracks = (
            player_response.get("captions", {})
            .get("playerCaptionsTracklistRenderer", {})
            .get("captionTracks", [])
        )
        return [pytube.Caption(track) for track in raw_tracks]

    def _web_player(self) -> dict:
        """The WEB client's player response, fetched once."""
        if self._web_player_response is None:
            innertube = InnerTube(
                client='WEB',
                use_oauth=self.use_oauth,
                allow_cache=self.allow_oauth_cache,
            )
            innertube.insert_signature_timestamp(self._sts_or_none())
            innertube.insert_visitor_data(self.visitor_data)
            self._web_player_response = innertube.player(
                self.video_id, timeout=DESCRIPTION_FALLBACK_TIMEOUT
            )
        return self._web_player_response

    @property
    def vid_details(self) -> dict:
        """The response of the InnerTube ``next`` endpoint, the data behind
        the watch page. Can be set to a response fetched elsewhere.

        :rtype: Dict[Any, Any]
        """
        if self._vid_details is None:
            self._vid_details = InnerTube(
                client='WEB',
                use_oauth=self.use_oauth,
                allow_cache=self.allow_oauth_cache,
            ).next(self.video_id, timeout=DESCRIPTION_FALLBACK_TIMEOUT)
        return self._vid_details

    @vid_details.setter
    def vid_details(self, value: dict):
        self._vid_details = value

    def vid_details_content(self) -> list:
        """The renderers in the watch page's primary column (video info,
        description, comments entry point, ...), from :attr:`vid_details`.

        :rtype: List[Dict[Any, Any]]
        """
        return video_details.contents(self.vid_details)

    def _from_next(self, reader):
        """Apply ``reader`` to the ``next`` response; None if it can't be had."""
        try:
            return reader(self.vid_details)
        except _FALLBACK_ERRORS as e:
            logger.debug('No usable next response: %s', e)
            return None

    @property
    def likes(self) -> str:
        """Get the number of likes, as digits.

        Empty when the video hides its likes.

        :rtype: str
        """
        return video_details.likes(self.vid_details)

    @property
    def original_title(self) -> str:
        """Get the title as the uploader wrote it, not translated for the
        client's language.

        :rtype: str
        """
        renderer = _as_dict(
            _as_dict(self._web_player().get('microformat')).get(
                'playerMicroformatRenderer'
            )
        )
        text = _as_dict(renderer.get('title')).get('simpleText')
        return text if isinstance(text, str) else self.title

    @property
    def captions(self) -> pytube.CaptionQuery:
        """Interface to query caption tracks.

        :rtype: :class:`CaptionQuery <CaptionQuery>`.
        """
        return pytube.CaptionQuery(self.caption_tracks)

    @property
    def streams(self) -> StreamQuery:
        """Interface to query both adaptive (DASH) and progressive streams.

        :rtype: :class:`StreamQuery <StreamQuery>`.
        """
        self.check_availability()
        return StreamQuery(self.fmt_streams)

    @property
    def thumbnail_url(self) -> str:
        """Get the thumbnail url image.

        :rtype: str
        """
        thumbnail_details = (
            self.vid_info.get("videoDetails", {})
            .get("thumbnail", {})
            .get("thumbnails")
        )
        if thumbnail_details:
            thumbnail_details = thumbnail_details[-1]  # last item has max size
            return thumbnail_details["url"]

        return f"https://img.youtube.com/vi/{self.video_id}/maxresdefault.jpg"

    @property
    def publish_date(self):
        """Get the publish date.

        :rtype: datetime
        """
        if self._publish_date:
            return self._publish_date
        self._publish_date = extract.publish_date(self.watch_html)
        return self._publish_date

    @publish_date.setter
    def publish_date(self, value):
        """Sets the publish date."""
        self._publish_date = value

    @property
    def title(self) -> str:
        """Get the video title.

        :rtype: str
        """
        if self._title:
            return self._title

        try:
            self._title = self.vid_info['videoDetails']['title']
        except KeyError:
            # Check_availability will raise the correct exception in most cases
            #  if it doesn't, try the title of the watch page, and then
            #  ask for a report.
            self.check_availability()
            self._title = self._from_next(video_details.title)
            if self._title:
                return self._title
            raise exceptions.PytubeError(
                f'Exception while accessing title of {self.watch_url}. '
                'Please file a bug report at https://github.com/pytube/pytube'
            ) from None

        return self._title

    @title.setter
    def title(self, value):
        """Sets the title value."""
        self._title = value

    @property
    def description(self) -> str | None:
        """Get the video description.

        :rtype: Optional[str]
        """
        description = self.vid_info.get("videoDetails", {}).get("shortDescription")
        if description is not None:
            return description
        return self._watch_page_description() or self._from_next(
            video_details.description
        )

    def _watch_page_description(self) -> str | None:
        # Some player clients leave shortDescription out; the watch page's
        # own player response still carries it.
        # This is only a fallback, so a watch page that can't be fetched,
        # decoded or parsed means "no description" rather than an error.
        try:
            if not self._watch_html:
                # Bounded, so an optional field can't hold the caller up.
                self._watch_html = request.get(
                    url=self.watch_url, timeout=DESCRIPTION_FALLBACK_TIMEOUT
                )
            player_response = extract.initial_player_response(self._watch_html)
        except (exceptions.RegexMatchError, exceptions.HTMLParseError,
                IndexError, ValueError, RecursionError, OSError,
                http.client.HTTPException):
            return None
        details = _as_dict(_as_dict(player_response).get("videoDetails"))
        if isinstance(details.get("shortDescription"), str):
            return details["shortDescription"]
        microformat = _as_dict(_as_dict(player_response).get("microformat"))
        description = _as_dict(_as_dict(
            microformat.get("playerMicroformatRenderer")).get("description"))
        text = description.get("simpleText")
        return text if isinstance(text, str) else None

    @property
    def rating(self) -> float | None:
        """Get the video average rating.

        :rtype: Optional[float]

        """
        return self.vid_info.get("videoDetails", {}).get("averageRating")

    @property
    def length(self) -> int | None:
        """Get the video length in seconds.

        :rtype: Optional[int]
        """
        video_details = (self.vid_info or {}).get('videoDetails') or {}
        length_seconds = video_details.get('lengthSeconds')
        if length_seconds is None or length_seconds == '':
            return None
        return int(length_seconds)

    @property
    def views(self) -> int:
        """Get the number of the times the video has been viewed.

        :rtype: int
        """
        raw = self.vid_info.get("videoDetails", {}).get("viewCount")
        count = int(raw) if raw else 0
        if not count:
            # Missing, or reported as 0 by clients that don't know it: the
            # watch page states it.
            from_next = self._from_next(video_details.view_count)
            if from_next is not None:
                return from_next
        return count

    @property
    def author(self) -> str:
        """Get the video author.
        :rtype: str
        """
        if self._author:
            return self._author
        self._author = self.vid_info.get("videoDetails", {}).get(
            "author", "unknown"
        )
        return self._author

    @author.setter
    def author(self, value):
        """Set the video author."""
        self._author = value

    @property
    def keywords(self) -> list[str]:
        """Get the video keywords.

        :rtype: List[str]
        """
        return self.vid_info.get('videoDetails', {}).get('keywords', [])

    @property
    def channel_id(self) -> str:
        """Get the video poster's channel id.

        :rtype: str
        """
        return self.vid_info.get('videoDetails', {}).get('channelId', None)

    @property
    def channel_url(self) -> str:
        """Construct the channel url for the video's poster from the channel id.

        :rtype: str
        """
        return f'https://www.youtube.com/channel/{self.channel_id}'

    @property
    def metadata(self) -> YouTubeMetadata | None:
        """Get the metadata for the video.

        :rtype: YouTubeMetadata
        """
        if self._metadata:
            return self._metadata
        else:
            self._metadata = extract.metadata(self.initial_data)
            return self._metadata

    def _markers_source(self) -> dict:
        """Return initial_data, falling back to InnerTube /next."""
        try:
            return self.initial_data
        except exceptions.RegexMatchError:
            # Cached with the other readers of the next endpoint.
            return self.vid_details

    @property
    def chapters(self) -> list:
        """Get the chapters for the video.

        :rtype: List[pytube.chapters.Chapter]
        """
        if self._chapters is None:
            self._chapters = extract.chapters(
                self._markers_source(), self.length
            )
        return self._chapters

    @property
    def key_moments(self) -> list:
        """Get the key moments for the video.

        :rtype: List[pytube.chapters.KeyMoment]
        """
        if self._key_moments is None:
            self._key_moments = extract.key_moments(
                self._markers_source(), self.length
            )
        return self._key_moments

    @property
    def heatmap(self) -> list:
        """Get 'Most Replayed' heatmap markers for the video.

        :rtype: List[pytube.chapters.HeatmapMarker]
        """
        return extract.heatmap(self._markers_source())

    @property
    def replayed_heatmap(self) -> list[dict[str, float]]:
        """Get 'Most Replayed' heatmap markers as plain dicts with the keys
        ``start_seconds``, ``duration`` and ``norm_intensity``.

        Same data as :attr:`heatmap`.

        :rtype: List[Dict[str, float]]
        """
        return [
            {
                'start_seconds': marker.start_seconds,
                'duration': marker.duration_seconds,
                'norm_intensity': marker.value,
            }
            for marker in self.heatmap
        ]

    @property
    def thumbnails(self) -> list:
        """Get all available thumbnail URLs and dimensions for the video.

        :rtype: List[pytube.chapters.ChapterThumbnail]
        """
        return extract.thumbnails(self.vid_info)

    @property
    def storyboards(self) -> list:
        """Get scrubbing preview storyboard sprite-sheet levels for the video.

        :rtype: List[pytube.chapters.StoryboardLevel]
        """
        return extract.storyboards(self.vid_info)

    def register_on_progress_callback(self, func: Callable[[Any, bytes, int], None]):
        """Register a download progress callback function post initialization.

        :param callable func:
            A callback function that takes ``stream``, ``chunk``,
             and ``bytes_remaining`` as parameters.

        :rtype: None

        """
        self.stream_monostate.on_progress = func

    def register_on_complete_callback(self, func: Callable[[Any, str | None], None]):
        """Register a download complete callback function post initialization.

        :param callable func:
            A callback function that takes ``stream`` and  ``file_path``.

        :rtype: None

        """
        self.stream_monostate.on_complete = func

    @staticmethod
    def from_id(video_id: str) -> "YouTube":
        """Construct a :class:`YouTube <YouTube>` object from a video id.

        :param str video_id:
            The video id of the YouTube video.

        :rtype: :class:`YouTube <YouTube>`

        """
        return YouTube(f"https://www.youtube.com/watch?v={video_id}")


def _as_dict(value) -> dict:
    return value if isinstance(value, dict) else {}
