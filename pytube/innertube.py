"""This module is designed to interact with the innertube API.

This module is NOT intended to be used directly by end users, as each of the
interfaces returns raw results. These should instead be parsed to extract
the useful information for the end user.
"""
# Native python imports
import copy
import json
import os
import pathlib
import socket
import tempfile
import time
from urllib import parse

# Local imports
from pytube import request

# YouTube on TV client secrets
_client_id = '861556708454-d6dlm3lh05idd8npek18k6be8ba3oc68.apps.googleusercontent.com'
_client_secret = 'SboVhoG9s0rNafixCSGGKXAT'

# Extracted API keys -- unclear what these are linked to.
_api_keys = [
    'AIzaSyAO_FJ2SlqU8Q4STEHLGCilw_Y9_11qcW8',
    'AIzaSyCtkvNIR1HCEwzsqK6JuE6KqpyjusIRI30',
    'AIzaSyA8eiZmM1FaDVjRy-df2KTyQ_vz_yYM39w',
    'AIzaSyC8UYZpvA2eknNex0Pjid0_eTLJoDu6los',
    'AIzaSyCjc_pVEDi4qsv5MtC2dMXzpIaDoRFLsxw',
    'AIzaSyDHQ9ipnphqTzDqZsbtd8_Ru4_kiKVQe2k'
]

# Client settings for WEB, IOS, VISION_OS and ANDROID_VR follow pytubefix
# (https://github.com/JuanBindez/pytubefix), which is under the MIT License:
#
#   Copyright (c) 2023 - 2026 Juan Bindez <juanbindez780@gmail.com>
#
#   Permission is hereby granted, free of charge, to any person obtaining a
#   copy of this software and associated documentation files (the
#   "Software"), to deal in the Software without restriction, including
#   without limitation the rights to use, copy, modify, merge, publish,
#   distribute, sublicense, and/or sell copies of the Software, and to
#   permit persons to whom the Software is furnished to do so, subject to
#   the following conditions:
#
#   The above copyright notice and this permission notice shall be included
#   in all copies or substantial portions of the Software.
#
#   THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS
#   OR IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF
#   MERCHANTABILITY, FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT.
#   IN NO EVENT SHALL THE AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY
#   CLAIM, DAMAGES OR OTHER LIABILITY, WHETHER IN AN ACTION OF CONTRACT,
#   TORT OR OTHERWISE, ARISING FROM, OUT OF OR IN CONNECTION WITH THE
#   SOFTWARE OR THE USE OR OTHER DEALINGS IN THE SOFTWARE.
#
# ``require_js_player`` marks clients whose stream urls need the signature
# and ``n`` parameter deciphered with the player's base.js. Clients without
# the key are treated as needing it.
_default_clients = {
    'WEB': {
        'context': {
            'client': {
                'clientName': 'WEB',
                'osName': 'Windows',
                'osVersion': '10.0',
                'clientVersion': '2.20260708.00.00',
                'platform': 'DESKTOP'
            }
        },
        'header': {
            'User-Agent': 'Mozilla/5.0',
            'X-Youtube-Client-Name': '1',
            'X-Youtube-Client-Version': '2.20260708.00.00'
        },
        'api_key': 'AIzaSyAO_FJ2SlqU8Q4STEHLGCilw_Y9_11qcW8',
        'require_js_player': True
    },
    'ANDROID': {
        'context': {
            'client': {
                'clientName': 'ANDROID',
                'clientVersion': '17.31.35',
                'androidSdkVersion': 30
            }
        },
        'header': {
            'User-Agent': 'com.google.android.youtube/',
        },
        'api_key': 'AIzaSyAO_FJ2SlqU8Q4STEHLGCilw_Y9_11qcW8'
    },
    'IOS': {
        'context': {
            'client': {
                'clientName': 'IOS',
                'clientVersion': '21.26.4',
                'deviceMake': 'Apple',
                'platform': 'MOBILE',
                'osName': 'iPhone',
                'osVersion': '18.1.0.22B83',
                'deviceModel': 'iPhone16,2'
            }
        },
        'header': {
            'User-Agent': (
                'com.google.ios.youtube/21.26.4 '
                '(iPhone16,2; U; CPU iOS 18_1_0 like Mac OS X;)'
            ),
            'X-Youtube-Client-Name': '5'
        },
        'api_key': 'AIzaSyB-63vPrdThhKuerbB2N_l7Kwwcxj6yUAc',
        'require_js_player': False
    },
    'VISION_OS': {
        'context': {
            'client': {
                'clientName': 'VISIONOS',
                'clientVersion': '1.02',
                'deviceMake': 'Apple',
                'platform': 'MOBILE',
                'osName': 'visionOS',
                'osVersion': '26.5.23O471',
                'deviceModel': 'RealityDevice17,1'
            }
        },
        'header': {
            'User-Agent': (
                'Mozilla/5.0 (Macintosh; Intel Mac OS X 15_7_3) '
                'AppleWebKit/605.1.15 (KHTML, like Gecko) '
                'Version/26.0 Safari/605.1.15'
            ),
            'X-Youtube-Client-Name': '101'
        },
        'api_key': 'AIzaSyB-63vPrdThhKuerbB2N_l7Kwwcxj6yUAc',
        'require_js_player': False
    },
    'ANDROID_VR': {
        'context': {
            'client': {
                'clientName': 'ANDROID_VR',
                'clientVersion': '1.65.10',
                'deviceMake': 'Oculus',
                'deviceModel': 'Quest 3',
                'osName': 'Android',
                'osVersion': '12L',
                'androidSdkVersion': '32'
            }
        },
        'header': {
            'User-Agent': (
                'com.google.android.apps.youtube.vr.oculus/1.65.10 '
                '(Linux; U; Android 12L; eureka-user Build/SQ3A.220605.009.A1) '
                'gzip'
            ),
            'X-Youtube-Client-Name': '28'
        },
        'api_key': 'AIzaSyAO_FJ2SlqU8Q4STEHLGCilw_Y9_11qcW8',
        'require_js_player': False
    },

    'WEB_EMBED': {
        'context': {
            'client': {
                'clientName': 'WEB_EMBEDDED_PLAYER',
                'clientVersion': '2.20210721.00.00',
                'clientScreen': 'EMBED'
            }
        },
        'header': {
            'User-Agent': 'Mozilla/5.0'
        },
        'api_key': 'AIzaSyAO_FJ2SlqU8Q4STEHLGCilw_Y9_11qcW8'
    },
    'ANDROID_EMBED': {
        'context': {
            'client': {
                'clientName': 'ANDROID_EMBEDDED_PLAYER',
                'clientVersion': '17.31.35',
                'clientScreen': 'EMBED',
                'androidSdkVersion': 30,
            }
        },
        'header': {
            'User-Agent': 'com.google.android.youtube/'
        },
        'api_key': 'AIzaSyAO_FJ2SlqU8Q4STEHLGCilw_Y9_11qcW8'
    },
    'IOS_EMBED': {
        'context': {
            'client': {
                'clientName': 'IOS_MESSAGES_EXTENSION',
                'clientVersion': '17.33.2',
                'deviceModel': 'iPhone14,3'
            }
        },
        'header': {
            'User-Agent': 'com.google.ios.youtube/'
        },
        'api_key': 'AIzaSyAO_FJ2SlqU8Q4STEHLGCilw_Y9_11qcW8'
    },

    'WEB_MUSIC': {
        'context': {
            'client': {
                'clientName': 'WEB_REMIX',
                'clientVersion': '1.20220727.01.00',
            }
        },
        'header': {
            'User-Agent': 'Mozilla/5.0'
        },
        'api_key': 'AIzaSyAO_FJ2SlqU8Q4STEHLGCilw_Y9_11qcW8'
    },
    'ANDROID_MUSIC': {
        'context': {
            'client': {
                'clientName': 'ANDROID_MUSIC',
                'clientVersion': '5.16.51',
                'androidSdkVersion': 30
            }
        },
        'header': {
            'User-Agent': 'com.google.android.apps.youtube.music/'
        },
        'api_key': 'AIzaSyAO_FJ2SlqU8Q4STEHLGCilw_Y9_11qcW8'
    },
    'IOS_MUSIC': {
        'context': {
            'client': {
                'clientName': 'IOS_MUSIC',
                'clientVersion': '5.21',
                'deviceModel': 'iPhone14,3'
            }
        },
        'header': {
            'User-Agent': 'com.google.ios.youtubemusic/'
        },
        'api_key': 'AIzaSyAO_FJ2SlqU8Q4STEHLGCilw_Y9_11qcW8'
    },

    'WEB_CREATOR': {
        'context': {
            'client': {
                'clientName': 'WEB_CREATOR',
                'clientVersion': '1.20220726.00.00',
            }
        },
        'header': {
            'User-Agent': 'Mozilla/5.0'
        },
        'api_key': 'AIzaSyAO_FJ2SlqU8Q4STEHLGCilw_Y9_11qcW8'
    },
    'ANDROID_CREATOR': {
        'context': {
            'client': {
                'clientName': 'ANDROID_CREATOR',
                'clientVersion': '22.30.100',
                'androidSdkVersion': 30,
            }
        },
        'header': {
            'User-Agent': 'com.google.android.apps.youtube.creator/',
        },
        'api_key': 'AIzaSyAO_FJ2SlqU8Q4STEHLGCilw_Y9_11qcW8'
    },
    'IOS_CREATOR': {
        'context': {
            'client': {
                'clientName': 'IOS_CREATOR',
                'clientVersion': '22.33.101',
                'deviceModel': 'iPhone14,3',
            }
        },
        'header': {
            'User-Agent': 'com.google.ios.ytcreator/'
        },
        'api_key': 'AIzaSyAO_FJ2SlqU8Q4STEHLGCilw_Y9_11qcW8'
    },

    'MWEB': {
        'context': {
            'client': {
                'clientName': 'MWEB',
                'clientVersion': '2.20220801.00.00',
            }
        },
        'header': {
            'User-Agent': 'Mozilla/5.0'
        },
        'api_key': 'AIzaSyAO_FJ2SlqU8Q4STEHLGCilw_Y9_11qcW8'
    },

    'TV_EMBED': {
        'context': {
            'client': {
                'clientName': 'TVHTML5_SIMPLY_EMBEDDED_PLAYER',
                'clientVersion': '2.0',
            }
        },
        'header': {
            'User-Agent': 'Mozilla/5.0'
        },
        'api_key': 'AIzaSyAO_FJ2SlqU8Q4STEHLGCilw_Y9_11qcW8'
    },
    # The YouTube TV (Cobalt) app. Needs the player's signatureTimestamp.
    'TV': {
        'context': {
            'client': {
                'clientName': 'TVHTML5',
                'clientVersion': '7.20260114.12.00',
            }
        },
        'header': {
            'User-Agent': 'Mozilla/5.0 (ChromiumStylePlatform) Cobalt/Version',
            'X-Youtube-Client-Name': '7',
            'X-Youtube-Client-Version': '7.20260114.12.00',
        },
        'api_key': 'AIzaSyAO_FJ2SlqU8Q4STEHLGCilw_Y9_11qcW8',
        'require_js_player': True
    },
    'TV_SIMPLY': {
        'context': {
            'client': {
                'clientName': 'TVHTML5_SIMPLY',
                'clientVersion': '1.0',
            }
        },
        'header': {
            'User-Agent': 'Mozilla/5.0 (ChromiumStylePlatform) Cobalt/Version',
            'X-Youtube-Client-Name': '75',
            'X-Youtube-Client-Version': '1.0',
        },
        'api_key': 'AIzaSyAO_FJ2SlqU8Q4STEHLGCilw_Y9_11qcW8',
        'require_js_player': True
    },
    # WEB as Safari on macOS sends it, which gets different formats.
    'WEB_SAFARI': {
        'context': {
            'client': {
                'clientName': 'WEB',
                'clientVersion': '2.20260708.00.00',
                'platform': 'DESKTOP',
            }
        },
        'header': {
            'User-Agent': (
                'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) '
                'AppleWebKit/605.1.15 (KHTML, like Gecko) Version/15.5 '
                'Safari/605.1.15'
            ),
            'X-Youtube-Client-Name': '1',
            'X-Youtube-Client-Version': '2.20260708.00.00',
        },
        'api_key': 'AIzaSyAO_FJ2SlqU8Q4STEHLGCilw_Y9_11qcW8',
        'require_js_player': True
    },
}
# Client used for video playback by default, and the clients tried in turn
# when YouTube says the video is not available to the one before.
#
# VISION_OS is pytubefix's default. Its stream urls download without a PO
# token or base.js, but it returns adaptive formats only, so there is no
# progressive stream. pytubefix's other fallbacks don't work without its
# Node.js: TV needs base.js deciphering. IOS returns only server ABR (SABR)
# formats with no urls, which pytube downloads through ``pytube.sabr``, but
# YouTube serves only the first minute or so of nearly every video that way
# without a PO token (26 Dec 2026), so it isn't a default fallback. ANDROID_VR
# returns direct urls, but they answered 403 when downloaded (21 Dec 2026),
# so no fallback is set by default. Set ``YouTube.fallback_clients`` to try
# others.
DEFAULT_CLIENT = 'VISION_OS'
# Live-tested order as of Dec 2026:
# 1. VISION_OS: OK, direct adaptive URLs, downloads HTTP 200 without PO token
# 2. ANDROID_VR: OK, direct URLs (incl. progressive), needs PO token (HTTP 403)
# 3. IOS: OK, SABR-only (no direct URLs); downloads in full for the few videos
#    YouTube doesn't attest, otherwise stops after about a minute
# All other 13 built-in clients return UNPLAYABLE/LOGIN_REQUIRED/ERROR/400/403/404.
RECOMMENDED_FALLBACK_ORDER = ('VISION_OS', 'ANDROID_VR', 'IOS')
FALLBACK_CLIENTS = ()

# playabilityStatus reasons that mean "try another client" rather than
# "this video can't be played".
CLIENT_UNAVAILABLE_REASONS = (
    'This video is not available',
    'The page needs to be reloaded.',
)



def requires_js_player(client: str) -> bool:
    """Whether the stream urls of ``client`` need deciphering with base.js."""
    return _default_clients[client].get('require_js_player', True)


_token_timeout = 1800
_cache_dir = pathlib.Path(__file__).parent.resolve() / '__cache__'
_token_file = os.path.join(_cache_dir, 'tokens.json')


class InnerTube:
    """Object for interacting with the innertube API."""
    def __init__(
        self,
        client=DEFAULT_CLIENT,
        use_oauth=False,
        allow_cache=True,
        cache_dir=None,
    ):
        """Initialize an InnerTube object.

        :param str client:
            Client to use for the object. Defaults to VISION_OS, which
            YouTube still serves stream urls to without a PO token or
            deciphering.
        :param bool use_oauth:
            Whether or not to authenticate to YouTube.
        :param bool allow_cache:
            Allows caching of oauth tokens on the machine.
        :param str cache_dir:
            Optional directory for OAuth token cache. Defaults to the
            ``PYTUBE_OAUTH_CACHE_DIR`` environment variable when set, or
            ``pytube/__cache__``.
        """
        self.client_name = client
        # Copied so per-request changes (visitorData) don't leak between
        # instances through the shared client table.
        self.context = copy.deepcopy(_default_clients[client]['context'])
        self.header = dict(_default_clients[client]['header'])
        self.api_key = _default_clients[client]['api_key']
        self.require_js_player = requires_js_player(client)
        self.access_token = None
        self.refresh_token = None
        self.po_token = None
        self.signature_timestamp = None
        self.use_oauth = use_oauth
        self.allow_cache = allow_cache
        resolved_cache_dir = (
            cache_dir
            or os.environ.get('PYTUBE_OAUTH_CACHE_DIR')
            or _cache_dir
        )
        self.cache_dir = pathlib.Path(resolved_cache_dir)
        self.token_file = str(self.cache_dir / 'tokens.json')

        # Stored as epoch time
        self.expires = None

        # Try to load from file if specified
        if self.use_oauth and self.allow_cache:
            # Try to load from file if possible
            if os.path.exists(self.token_file):
                with open(self.token_file) as f:
                    data = json.load(f)
                    self.access_token = data['access_token']
                    self.refresh_token = data['refresh_token']
                    self.expires = data['expires']
                    self.refresh_bearer_token()

    def insert_visitor_data(self, visitor_data):
        """Send ``visitorData`` with this client's requests.

        YouTube rejects player requests that don't carry a visitorData value.

        :param str visitor_data:
            The visitorData value, as returned in a ``responseContext``.
        """
        if visitor_data:
            self.context['client']['visitorData'] = visitor_data

    def insert_signature_timestamp(self, signature_timestamp):
        """Send the player's ``signatureTimestamp`` with player requests.

        Clients that need base.js deciphering are turned away without it.

        :param int signature_timestamp:
            The ``signatureTimestamp`` (``sts``) of the player's base.js.
        """
        if signature_timestamp:
            self.signature_timestamp = signature_timestamp

    def insert_po_token(self, po_token):
        """Send a BotGuard ``poToken`` with player requests.

        :param str po_token:
            Proof-of-origin token generated for the matching ``visitorData``.
        """
        if po_token:
            self.po_token = po_token

    def cache_tokens(self):
        """Cache tokens to file if allowed."""
        if not self.allow_cache:
            return

        data = {
            'access_token': self.access_token,
            'refresh_token': self.refresh_token,
            'expires': self.expires
        }
        os.makedirs(self.cache_dir, mode=0o700, exist_ok=True)
        if os.path.islink(self.cache_dir):
            raise PermissionError(
                f'Refusing to use symlinked OAuth cache directory: {self.cache_dir}'
            )
        os.chmod(self.cache_dir, 0o700)
        if os.path.islink(self.token_file):
            raise PermissionError(
                f'Refusing to write to symlinked OAuth token file: {self.token_file}'
            )
        fd, tmp_path = tempfile.mkstemp(
            prefix='.tokens-',
            suffix='.tmp',
            dir=self.cache_dir,
        )
        try:
            if hasattr(os, 'fchmod'):
                os.fchmod(fd, 0o600)
            with os.fdopen(fd, 'w') as f:
                fd = None
                json.dump(data, f)
            os.replace(tmp_path, self.token_file)
        except BaseException:
            if fd is not None:
                try:
                    os.close(fd)
                except OSError:
                    pass
            try:
                if os.path.exists(tmp_path):
                    os.remove(tmp_path)
            except OSError:
                pass
            raise

    def refresh_bearer_token(self, force=False):
        """Refreshes the OAuth token if necessary.

        :param bool force:
            Force-refresh the bearer token.
        """
        if not self.use_oauth:
            return
        # Skip refresh if it's not necessary and not forced
        if self.expires > time.time() and not force:
            return

        # Subtracting 30 seconds is arbitrary to avoid potential time discrepencies
        start_time = int(time.time() - 30)
        data = {
            'client_id': _client_id,
            'client_secret': _client_secret,
            'grant_type': 'refresh_token',
            'refresh_token': self.refresh_token
        }
        response = request._execute_request(
            'https://oauth2.googleapis.com/token',
            'POST',
            headers={
                'Content-Type': 'application/json'
            },
            data=data
        )
        response_data = json.loads(response.read())

        self.access_token = response_data['access_token']
        self.expires = start_time + response_data['expires_in']
        self.cache_tokens()

    def fetch_bearer_token(self):
        """Fetch an OAuth token."""
        # Subtracting 30 seconds is arbitrary to avoid potential time discrepencies
        start_time = int(time.time() - 30)
        data = {
            'client_id': _client_id,
            'scope': 'https://www.googleapis.com/auth/youtube'
        }
        response = request._execute_request(
            'https://oauth2.googleapis.com/device/code',
            'POST',
            headers={
                'Content-Type': 'application/json'
            },
            data=data
        )
        response_data = json.loads(response.read())
        verification_url = response_data['verification_url']
        user_code = response_data['user_code']
        print(f'Please open {verification_url} and input code {user_code}')
        input('Press enter when you have completed this step.')

        data = {
            'client_id': _client_id,
            'client_secret': _client_secret,
            'device_code': response_data['device_code'],
            'grant_type': 'urn:ietf:params:oauth:grant-type:device_code'
        }
        response = request._execute_request(
            'https://oauth2.googleapis.com/token',
            'POST',
            headers={
                'Content-Type': 'application/json'
            },
            data=data
        )
        response_data = json.loads(response.read())

        self.access_token = response_data['access_token']
        self.refresh_token = response_data['refresh_token']
        self.expires = start_time + response_data['expires_in']
        self.cache_tokens()

    @property
    def base_url(self):
        """Return the base url endpoint for the innertube API."""
        return 'https://www.youtube.com/youtubei/v1'

    @property
    def base_data(self):
        """Return the base json data to transmit to the innertube API."""
        return {
            'context': self.context
        }

    @property
    def base_params(self):
        """Return the base query parameters to transmit to the innertube API."""
        return {
            'key': self.api_key,
            'contentCheckOk': True,
            'racyCheckOk': True
        }

    def _call_api(
        self, endpoint, query, data, timeout=socket._GLOBAL_DEFAULT_TIMEOUT
    ):
        """Make a request to a given endpoint with the provided query parameters and data."""
        # Remove the API key if oauth is being used.
        if self.use_oauth:
            query.pop('key', None)

        endpoint_url = f'{endpoint}?{parse.urlencode(query)}'
        headers = {
            'Content-Type': 'application/json',
        }
        # Add the bearer token if applicable
        if self.use_oauth:
            if self.access_token:
                self.refresh_bearer_token()
                headers['Authorization'] = f'Bearer {self.access_token}'
            else:
                self.fetch_bearer_token()
                headers['Authorization'] = f'Bearer {self.access_token}'

        headers.update(self.header)

        response = request._execute_request(
            endpoint_url,
            'POST',
            headers=headers,
            data=data,
            timeout=timeout,
        )
        return json.loads(response.read())

    def browse(
        self,
        continuation=None,
        visitor_data=None,
        browse_id=None,
        params=None,
    ):
        """Make a request to the browse endpoint.

        Either fetch a page with ``browse_id`` (and optionally the tab's
        ``params``), or the next page of a list with ``continuation``.

        :param Optional[str] continuation:
            Continuation token from the previous response.
        :param Optional[str] visitor_data:
            The ``visitorData`` of the page the continuation came from.
            YouTube may ignore continuations sent without it.
        :param Optional[str] browse_id:
            Id of a channel (``UC...``) or playlist (``VL...``) to browse.
        :param Optional[str] params:
            Encoded tab or filter parameters for ``browse_id``.
        :rtype: dict
        :returns:
            Raw browse results.
        """
        endpoint = f'{self.base_url}/browse'
        query = {'key': self.api_key, 'prettyPrint': 'false'}
        self.insert_visitor_data(visitor_data)
        data = {}
        if continuation:
            data['continuation'] = continuation
        if browse_id:
            data['browseId'] = browse_id
        if params:
            data['params'] = params
        data.update(self.base_data)
        return self._call_api(endpoint, query, data)

    def config(self):
        """Make a request to the config endpoint.

        TODO: Figure out how we can use this
        """
        # endpoint = f'{self.base_url}/config'  # noqa:E800
        ...
        # return self._call_api(endpoint, query, self.base_data)  # noqa:E800

    def guide(self):
        """Make a request to the guide endpoint.

        TODO: Figure out how we can use this
        """
        # endpoint = f'{self.base_url}/guide'  # noqa:E800
        ...
        # return self._call_api(endpoint, query, self.base_data)  # noqa:E800

    def next(
        self,
        video_id=None,
        continuation=None,
        playlist_id=None,
        timeout=socket._GLOBAL_DEFAULT_TIMEOUT,
    ):
        """Make a request to the next endpoint.

        :param Optional[str] video_id:
            The video id to get next info for.
        :param Optional[str] continuation:
            Continuation token for the next page of a watch panel.
        :param Optional[str] playlist_id:
            Playlist to load the watch panel for, with ``video_id`` as the
            current video.
        :param Optional[float] timeout:
            Seconds before the request times out. Defaults to no limit.
        :rtype: dict
        :returns:
            Raw next info results.
        """
        endpoint = f'{self.base_url}/next'
        data = {}
        if video_id:
            data['videoId'] = video_id
        if playlist_id:
            data['playlistId'] = playlist_id
        if continuation:
            data['continuation'] = continuation
        data.update(self.base_data)
        return self._call_api(endpoint, self.base_params, data, timeout)

    def player(
        self,
        video_id,
        reload_token=None,
        timeout=socket._GLOBAL_DEFAULT_TIMEOUT,
    ):
        """Make a request to the player endpoint.

        :param str video_id:
            The video id to get player info for.
        :param str reload_token:
            (Optional) The ``reloadPlaybackParams`` token of a SABR server's
            request to reload the player response.
        :param Optional[float] timeout:
            Seconds before the request times out. Defaults to no limit.
        :rtype: dict
        :returns:
            Raw player info results.
        """
        endpoint = f'{self.base_url}/player'
        query = {
            'prettyPrint': 'false',
        }
        data = {
            'videoId': video_id,
            'contentCheckOk': True,
            'racyCheckOk': True,
        }
        if self.po_token:
            data['serviceIntegrityDimensions'] = {'poToken': self.po_token}
        playback_context = {}
        if self.signature_timestamp:
            playback_context['contentPlaybackContext'] = {
                'signatureTimestamp': self.signature_timestamp,
            }
        if reload_token:
            playback_context['reloadPlaybackContext'] = {
                'reloadPlaybackParams': {'token': reload_token}
            }
        if playback_context:
            data['playbackContext'] = playback_context
        data.update(self.base_data)
        if timeout is socket._GLOBAL_DEFAULT_TIMEOUT:
            return self._call_api(endpoint, query, data)
        return self._call_api(endpoint, query, data, timeout=timeout)

    def search(self, search_query, continuation=None, search_params=None):
        """Make a request to the search endpoint.

        :param str search_query:
            The query to search.
        :param Optional[str] continuation:
            Continuation token for fetching the next page of results.
        :param Optional[str] search_params:
            Optional InnerTube search params (e.g. sort or filter token).
        :rtype: dict
        :returns:
            Raw search query results.
        """
        endpoint = f'{self.base_url}/search'
        query = {
            'query': search_query
        }
        query.update(self.base_params)
        data = {}
        if continuation:
            data['continuation'] = continuation
        if search_params:
            data['params'] = search_params
        data.update(self.base_data)
        return self._call_api(endpoint, query, data)

    def verify_age(self, video_id):
        """Make a request to the age_verify endpoint.

        Notable examples of the types of video this verification step is for:
        * https://www.youtube.com/watch?v=QLdAhwSBZ3w
        * https://www.youtube.com/watch?v=hc0ZDaAZQT0

        :param str video_id:
            The video id to get player info for.
        :rtype: dict
        :returns:
            Returns information that includes a URL for bypassing certain restrictions.
        """
        endpoint = f'{self.base_url}/verify_age'
        data = {
            'nextEndpoint': {
                'urlEndpoint': {
                    'url': f'/watch?v={video_id}'
                }
            },
            'setControvercy': True
        }
        data.update(self.base_data)
        result = self._call_api(endpoint, self.base_params, data)
        return result

    def get_transcript(self, video_id):
        """Make a request to the get_transcript endpoint.

        This is likely related to captioning for videos, but is currently untested.
        """
        endpoint = f'{self.base_url}/get_transcript'
        query = {
            'videoId': video_id,
        }
        query.update(self.base_params)
        result = self._call_api(endpoint, query, self.base_data)
        return result
