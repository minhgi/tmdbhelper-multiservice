from xbmc import getCondVisibility
from xbmcgui import Dialog, DialogProgress
from jurialmunkey.parser import try_int, boolean
from jurialmunkey.window import get_property
from tmdbhelper.lib.addon.plugin import get_localized, get_setting, set_setting, executebuiltin, ADDONPATH
from tmdbhelper.lib.api.request import RequestAPI
from tmdbhelper.lib.addon.logger import kodi_log
from tmdbhelper.lib.addon.thread import has_property_lock
from tmdbhelper.lib.api.api_keys.trakt import CLIENT_ID, CLIENT_SECRET, USER_TOKEN
from tmdbhelper.lib.api.trakt.content import TraktContent
import hashlib
import time


API_URL = 'https://api.trakt.tv/'

TOKEN_EXPIRY_BUFFER = 300  # Refresh 5 minutes before actual expiry to avoid race conditions


def is_authorized(func):

    def wrapper(self, *args, **kwargs):

        # Set authorize=False to skip authorization for that method
        if not kwargs.get('authorize', True):
            return func(self, *args, **kwargs)
        # Authorization already granted but token expired so refresh proactively
        if self.authorization and self.is_token_expired():
            kodi_log('Trakt token expired, attempting proactive refresh', 2)
            if self.refresh_token():
                return func(self, *args, **kwargs)
        # Authorization already granted in this instance
        if self.authorization:
            return func(self, *args, **kwargs)
        # Authorization required ask for login if no token
        if not self.attempted_login and self.authorize(login=True):
            return func(self, *args, **kwargs)

    return wrapper


class TraktSync:
    @property
    def trakt_syncdata(self):
        try:
            return self._trakt_syncdata
        except AttributeError:
            self._trakt_syncdata = self.get_trakt_syncdata()
            return self._trakt_syncdata

    @is_authorized
    def get_trakt_syncdata(self):
        from tmdbhelper.lib.api.trakt.sync.datasync import SyncData
        return SyncData(self)

    @property
    def trakt_episodedata(self):
        try:
            return self._trakt_episodedata
        except AttributeError:
            self._trakt_episodedata = self.get_trakt_episodedata()
            return self._trakt_episodedata

    @is_authorized
    def get_trakt_episodedata(self):
        from tmdbhelper.lib.api.trakt.sync.episodes import SyncEpisodesData
        return SyncEpisodesData(self)


AUTH_URL = 'https://auth.trakt.tv'  # every oauth/... route (device code, token, refresh, revoke); Trakt enforces it from 2027-02-01
TOKEN_URL = f'{AUTH_URL}/oauth/token'
REFUSED_LOGIN = 'Trakt.RefusedLogin'      # '<fingerprint>|<time first refused>' of a refresh token Trakt answered invalid_grant to
SIGNED_OUT_NOTICE = 'Trakt.SignedOutNotice'  # fingerprint of the login already announced in this Kodi session
REFUSED_WAIT = 120                        # seconds: another add-on may renew the shared login meanwhile
AM_REPAIR = 'accountmgr.trakt.repair'     # window property of Account Manager: 'starting' until its startup sync is through, then 'ready'
REPAIR_ASKED = 'Trakt.RepairAsked'        # fingerprint of the login Account Manager was already asked to repair
AM_START_LIMIT = 600                      # seconds: how long a refusal waits for Account Manager to finish starting or become free
AM_RENEWING = 'accountmgr.trakt.renew.running'  # window property of Account Manager: start time of a renewal or repair


def _fingerprint(token):
    return hashlib.sha256(token.encode('utf-8')).hexdigest()[:16] if token else ''


def _token_error(response):
    """ The "error" of a refused token request, '' otherwise """
    if getattr(response, 'status_code', None) not in (400, 401):
        return ''
    try:
        data = response.json()
    except ValueError:
        return ''
    return str(data.get('error') or '') if isinstance(data, dict) else ''


def _note_refused_login(refresh):
    """ Trakt answered invalid_grant to this refresh token. Only noted here: another add-on that shares the login may have renewed it
    first, and Account Manager then repairs the stored login. The service shows the notice if the same login is still stored later. """
    fingerprint = _fingerprint(refresh)
    if fingerprint and not str(get_property(REFUSED_LOGIN) or '').startswith(f'{fingerprint}|'):
        get_property(REFUSED_LOGIN, set_property=f'{fingerprint}|{int(time.time())}')


def _account_manager_busy():
    """ Account Manager ignores a repair request while a settings window is open or its own renewal is running. """
    if getCondVisibility('Window.IsVisible(addonsettings)'):
        return True
    try:
        started = float(get_property(AM_RENEWING, prefix=-1) or 0)
    except ValueError:
        return False
    return bool(started) and time.time() - started < 120


def _account_manager_repairs(fingerprint, age):
    """ True while Account Manager may still repair the stored login: look again at the next poll. """
    state = str(get_property(AM_REPAIR, prefix=-1) or '')  # not set without an Account Manager that knows the repair
    if state == 'starting':
        return age < AM_START_LIMIT
    if state != 'ready' or get_property(REPAIR_ASKED) == fingerprint:
        return False
    if age < AM_START_LIMIT and _account_manager_busy():
        return True
    get_property(REPAIR_ASKED, set_property=fingerprint)
    kodi_log('Trakt: the saved login was refused, asking Account Manager to repair it', 1)
    executebuiltin('RunScript(script.module.accountmgr,action=traktRepair)')
    return True


def show_refused_login_notice(min_age=REFUSED_WAIT):
    """ Say once per Kodi session that Trakt refused the saved login. The login itself is never touched here. """
    value = str(get_property(REFUSED_LOGIN) or '')
    if not value:
        return
    fingerprint, _, since = value.partition('|')
    try:
        since = int(since)
    except ValueError:
        get_property(REFUSED_LOGIN, clear_property=True)
        return
    if time.time() - since < min_age:
        return
    from tmdbhelper.lib.addon.plugin import _new_plugin
    from tmdbhelper.lib.files.futils import json_loads
    plugin = _new_plugin()
    if plugin is None:
        return  # the settings file is being written: look again at the next poll
    try:
        stored = (json_loads(plugin.get_setting('trakt_token', 'str') or '{}') or {}).get('refresh_token')
    except (ValueError, AttributeError):
        stored = None
    if _fingerprint(stored) != fingerprint:
        get_property(REFUSED_LOGIN, clear_property=True)
        kodi_log('Trakt: the refused login was replaced, no notice needed', 1)
        return
    if get_property(SIGNED_OUT_NOTICE) == fingerprint:
        get_property(REFUSED_LOGIN, clear_property=True)
        return
    if _account_manager_repairs(fingerprint, time.time() - since):
        return  # the record stays: the next poll sees whether the login was replaced
    get_property(REFUSED_LOGIN, clear_property=True)
    get_property(SIGNED_OUT_NOTICE, set_property=fingerprint)
    kodi_log('Trakt: the saved login was refused (invalid_grant), login kept', 1)
    Dialog().notification('TMDbHelper', 'Trakt sign-in expired - authorize again in the settings', icon=f'{ADDONPATH}/icon.png')



class TraktAPI(RequestAPI, TraktContent, TraktSync):

    client_id = CLIENT_ID
    client_secret = CLIENT_SECRET
    user_token = USER_TOKEN

    def __init__(
            self,
            client_id=None,
            client_secret=None,
            user_token=None,
            force=False,
            page_length=1):
        super(TraktAPI, self).__init__(req_api_url=API_URL, req_api_name='TraktAPI', timeout=20)
        self.authorization = ''
        self.attempted_login = boolean(get_property('TraktAttemptedLogin'))
        self.dialog_noapikey_header = f'{get_localized(32007)} {self.req_api_name} {get_localized(32011)}'
        self.dialog_noapikey_text = get_localized(32012)
        TraktAPI.client_id = client_id or self.client_id
        TraktAPI.client_secret = client_secret or self.client_secret
        TraktAPI.user_token = user_token or self.user_token
        self.headers = {'trakt-api-version': '2', 'trakt-api-key': self.client_id, 'Content-Type': 'application/json'}
        self._retire_old_login()
        self.last_activities = {}
        self.sync_activities = {}
        self.sync = {}
        self.sync_item_limit = 20 * max(get_setting('pagemulti_sync', 'int'), page_length)
        self.item_limit = 20 * max(get_setting('pagemulti_trakt', 'int'), page_length)
        self.login() if force else self.authorize()

    def _retire_old_login(self):
        """A Trakt login only refreshes with the app id that made it. Builds before 7.5.97 signed in with the Development app (or, earlier, the deleted one),
        so a login saved by one of them is removed once and the user signs in again. `trakt_app_id` records the app this install signs in with: it is set
        on the first start (nothing saved yet) and by Account Manager whenever it pushes a login, so a fresh login is never removed. A custom app id
        (passed in by a caller) is not touched."""
        try:
            if self.client_id != CLIENT_ID or not self.client_id:
                return
            if get_setting('trakt_app_id', 'str') == self.client_id:
                return
            if self.user_token.value:
                kodi_log('Trakt: the saved login was made with a retired Trakt app id - removing it, sign in again', 1)
                self.user_token.value = ''
            set_setting('trakt_app_id', self.client_id, 'str')
        except Exception as exc:
            kodi_log(f'Trakt: app id check failed: {exc}', 1)

    def authorize(self, login=False, confirmation=False):
        # Already got authorization so return credentials
        if not confirmation and self.authorization:
            return self.authorization

        # Check for saved credentials from previous login
        token = self.get_token()

        # No saved credentials and user trying to use a feature that requires authorization so ask them to login
        if not token and login:
            self.ask_for_login()

        if not confirmation:
            return self.authorization

        return self.confirm_authorization()

    def ask_for_login(self):
        # We only ask once per instance to avoid spamming user with login prompts
        if self.attempted_login:
            return
        self.attempted_login = True
        x = Dialog().yesnocustom(
            self.dialog_noapikey_header,
            self.dialog_noapikey_text,
            nolabel=get_localized(222),
            yeslabel=get_localized(186),
            customlabel=get_localized(13170)
        )
        routes = {
            1: self.login,  # Yes (OK)
            2: lambda: get_property('TraktAttemptedLogin', 'True')  # Custom (Never)
        }
        try:
            return routes[x]()
        except KeyError:
            return

    def confirm_authorization(self):
        from tmdbhelper.lib.addon.tmdate import get_timestamp
        from jurialmunkey.window import WindowProperty

        if not self.authorization:
            return
        if boolean(get_property('TraktIsAuth')) and not self.is_token_expired():
            return self.authorization
        if get_timestamp(get_property('TraktRefreshTimeStamp', is_type=float) or 0):
            return self.authorization

        if has_property_lock('TraktCheckingAuth'):  # Wait if another thread is checking authorization
            if boolean(get_property('TraktIsDown')):  # Check if other instance reported Trakt down
                return  # Trakt is down so do nothing
            self.get_token()  # Get the token set in the other thread
            return self.authorization  # Another thread checked token so return

        def _check_authorization(attempt=1):
            # If token is expired, skip the network check and go straight to refresh
            if attempt == 1 and self.is_token_expired():
                kodi_log('Trakt token expired, refreshing before authorization check', 1)
                if not self.refresh_token():
                    return
                return _check_authorization(attempt=attempt + 1)

            response = self.check_authorization()

            # Unauthorised so attempt a refresh
            if attempt == 1 and response in [None, 401]:
                kodi_log('Trakt unauthorized!', 1)
                if not self.refresh_token():
                    return
                return _check_authorization(attempt=attempt + 1)

            # Trakt database is down
            if response in [500, 503]:
                kodi_log('Trakt is currently down!', 1)
                get_property('TraktIsDown', 'True')
                return

            if not self.authorization:
                return

            kodi_log('Trakt user account authorized', 1)
            get_property('TraktIsDown', clear_property=True)
            return get_property('TraktIsAuth', 'True')

        def _confirm_authorization():
            from timeit import default_timer as timer
            from tmdbhelper.lib.addon.logger import TimerFunc
            with TimerFunc('Trakt authorization check took', inline=True) as tf:
                if not _check_authorization():
                    return
                if not get_setting('startup_notifications'):
                    return
                total_time = timer() - tf.timer_a
                notification = f'Trakt authorized in {total_time:.3f}s'
                Dialog().notification('TMDbHelper', notification, icon=f'{ADDONPATH}/icon.png')

        # Set a thread lock property
        with WindowProperty(('TraktCheckingAuth', 1)):
            _confirm_authorization()

        return self.authorization

    def check_authorization(self):
        url = 'https://api.trakt.tv/sync/last_activities'
        response = self.get_simple_api_request(url, headers=self.headers)
        try:
            return response.status_code
        except AttributeError:
            return

    def get_stored_token(self):
        from tmdbhelper.lib.files.futils import json_loads as data_loads
        try:
            token = data_loads(self.user_token.value) or {}
        except Exception as exc:
            token = {}
            kodi_log(exc, 1)
        return token

    def is_token_expired(self):
        """Check if the current access token has expired or is about to expire.
        Uses created_at + expires_in from the stored token data.
        Returns True if expired or expiry cannot be determined."""
        if not self.authorization or not isinstance(self.authorization, dict):
            return True
        try:
            created_at = self.authorization.get('created_at', 0)
            expires_in = self.authorization.get('expires_in', 0)
            if not created_at or not expires_in:
                return False  # Legacy tokens without expiry info; fall back to 401-based refresh
            expiry_time = float(created_at) + float(expires_in)
            return time.time() >= (expiry_time - TOKEN_EXPIRY_BUFFER)
        except (ValueError, TypeError):
            return False  # Cannot determine expiry; fall back to 401-based refresh

    def get_token(self):
        token = self.get_stored_token()
        if not token.get('access_token'):
            return
        self.authorization = token
        self.headers['Authorization'] = f'Bearer {self.authorization.get("access_token")}'

        # Proactively refresh if token is expired or about to expire
        if self.is_token_expired():
            kodi_log('Trakt token expired or expiring soon, refreshing proactively', 2)
            if self.refresh_token():
                return self.authorization
            # Refresh failed but we still have a token; return it and let 401 handling deal with it
            kodi_log('Proactive Trakt token refresh failed, continuing with existing token', 1)

        return token

    def _secret_data(self):
        """The app has no client secret (PKCE style app): send one only when a caller supplied one"""
        return {'client_secret': self.client_secret} if self.client_secret else {}

    def logout(self):
        token = self.get_stored_token()

        if not Dialog().yesno(get_localized(32212), get_localized(32213)):
            return

        if token:
            response = self.get_api_request(f'{AUTH_URL}/oauth/revoke', postdata={
                'token': token.get('access_token', ''),
                'client_id': self.client_id,
                **self._secret_data()})
            if response and response.status_code == 200:
                msg = get_localized(32216)
                self.user_token.value = ''
                # Audit fix v6.0.29 — Bug #9: clear in-memory auth state so the
                # cached TraktAPI instance (held by CronJobMonitor.trakt_api and
                # other callers) doesn't keep stale credentials after logout.
                # Without this, the cached instance has authorization=<old token>
                # in memory until Kodi restarts, even though the disk token is gone.
                self.authorization = ''
                self.headers.pop('Authorization', None)
                self.attempted_login = False
                from tmdbhelper.lib.addon.consts import LASTACTIVITIES_DATA
                get_property(LASTACTIVITIES_DATA, clear_property=True)
                get_property('TraktIsAuth', clear_property=True)
                # Item 6: Delete on-disk TraktSync_v2.db so stale sync data doesn't survive re-login
                # AUDIT v6.0.28: invalidate cached _trakt_syncdata first so subsequent
                # access doesn't re-use the soon-to-be-stale connection (Linux/macOS would
                # otherwise hold a handle to the unlinked inode and silently write to dead bytes).
                try:
                    if hasattr(self, '_trakt_syncdata'):
                        del self._trakt_syncdata
                    if hasattr(self, '_trakt_episodedata'):
                        del self._trakt_episodedata
                    import xbmcvfs
                    import xbmcaddon
                    import os
                    profile = xbmcvfs.translatePath(xbmcaddon.Addon().getAddonInfo('profile'))
                    db_path = os.path.join(profile, 'TraktSync_v2.db')
                    if xbmcvfs.exists(db_path):
                        xbmcvfs.delete(db_path)
                        kodi_log('TraktAPI.logout: deleted TraktSync_v2.db', 1)
                except Exception as exc:
                    kodi_log(f'TraktAPI.logout: could not delete TraktSync_v2.db: {exc}', 1)
                from tmdbhelper.lib.script.method.kodi_utils import container_refresh
                container_refresh()
            else:
                msg = get_localized(32215)
        else:
            msg = get_localized(32214)

        Dialog().ok(get_localized(32212), msg)

    def login(self, force=True):
        if not force:
            return

        self.code = self.get_api_request_json(f'{AUTH_URL}/oauth/device/code', postdata={'client_id': self.client_id})
        if not self.code.get('user_code') or not self.code.get('device_code'):
            return  # TODO: DIALOG: Authentication Error

        self.progress = 0
        self.interval = self.code.get('interval', 5)
        self.expires_in = self.code.get('expires_in', 0)
        from tmdbhelper.lib.api.wetrakr.authdialog import WeTrakrAuthDialog  # the QR dialog of the WeTrakr sign-in, used for every device sign-in (the text dialog when it cannot be shown)
        verification_url = self.code.get('verification_url') or f'{AUTH_URL}/activate'
        self.auth_dialog = WeTrakrAuthDialog(
            verification_url, self.code.get('user_code'), service='Trakt',
            qr_link=f'{verification_url.rstrip("/")}/{self.code.get("user_code")}')  # auth.trakt.tv/activate/<code> opens with the code filled in
        self.auth_dialog.create()
        self.poller()

    def get_simple_api_request(self, request=None, postdata=None, headers=None, method=None):
        """ get_api_request answers None for a refused request, so the token endpoint's reason is kept here """
        response = super().get_simple_api_request(request=request, postdata=postdata, headers=headers, method=method)
        if request == TOKEN_URL:
            self._refusal.token_error = _token_error(response)
        return response

    def refresh_token(self):
        # Check we haven't attempted too many refresh attempts
        from tmdbhelper.lib.addon.tmdate import set_timestamp
        refresh_attempts = try_int(get_property('TraktRefreshAttempts')) + 1
        if refresh_attempts > 5:
            kodi_log('Trakt Unauthorised!\nExceeded refresh_token attempt limit\nSuppressing retries for 10 minutes', 1)
            get_property('TraktRefreshTimeStamp', set_timestamp(600))
            get_property('TraktRefreshAttempts', 0)  # Reset refresh attempts
            return
        get_property('TraktRefreshAttempts', refresh_attempts)

        kodi_log('Attempting to refresh Trakt token', 2)
        if not self.authorization or not self.authorization.get('refresh_token'):
            kodi_log('Trakt refresh token not found!', 1)
            return
        sent_refresh_token = self.authorization.get('refresh_token')
        postdata = {
            'refresh_token': sent_refresh_token,
            'client_id': self.client_id,
            **self._secret_data(),
            'redirect_uri': 'urn:ietf:wg:oauth:2.0:oob',
            'grant_type': 'refresh_token'}
        self._refusal.token_error = ''  # a held request never reaches get_simple_api_request
        self.authorization = self.get_api_request_json(TOKEN_URL, postdata=postdata)
        if not self.authorization or not self.authorization.get('access_token'):
            if self._refusal.token_error == 'invalid_grant':
                _note_refused_login(sent_refresh_token)
            kodi_log('Failed to refresh Trakt token!', 2)
            return
        self.on_authenticated(auth_dialog=False)
        get_property('TraktRefreshAttempts', 0)  # Reset refresh attempts on success
        get_property('TraktIsAuth', clear_property=True)  # Clear so confirm_authorization re-validates
        kodi_log('Trakt token refreshed', 1)
        return self.authorization

    def poller(self):
        if not self.on_poll():
            self.on_aborted()
            return
        if self.expires_in <= self.progress:
            self.on_expired()
            return
        self.authorization = self.get_api_request_json(f'{AUTH_URL}/oauth/device/token', postdata={'code': self.code.get('device_code'), 'client_id': self.client_id, **self._secret_data()})
        if self.authorization:
            self.on_authenticated()
            return
        from xbmc import Monitor
        Monitor().waitForAbort(self.interval)
        if Monitor().abortRequested():
            return
        self.poller()

    def on_aborted(self):
        """Triggered when device authentication was aborted"""
        kodi_log(u'Trakt authentication aborted!', 1)
        self.auth_dialog.close()

    def on_expired(self):
        """Triggered when the device authentication code has expired"""
        kodi_log(u'Trakt authentication expired!', 1)
        self.auth_dialog.close()

    def on_authenticated(self, auth_dialog=True):
        """Triggered when device authentication has been completed"""
        kodi_log(u'Trakt authenticated successfully!', 1)
        from tmdbhelper.lib.files.futils import json_dumps as data_dumps
        self.user_token.value = data_dumps(self.authorization)
        self.headers['Authorization'] = f'Bearer {self.authorization.get("access_token")}'
        if auth_dialog:
            self.auth_dialog.close()
            Dialog().notification('TMDbHelper', 'Trakt authorized', icon=f'{ADDONPATH}/icon.png')

    def on_poll(self):
        """Triggered before each poll"""
        if self.auth_dialog.iscanceled():
            self.auth_dialog.close()
            return False
        else:
            self.progress += self.interval
            progress = (self.progress * 100) / self.expires_in
            self.auth_dialog.update(int(progress), max(int(self.expires_in - self.progress), 0))
            return True

    def _handle_401_retry(self, response):
        """Check for 401 response, refresh token and return True if caller should retry."""
        try:
            if response is not None and response.status_code == 401 and self.authorization:
                kodi_log('Trakt 401 received, attempting token refresh and retry', 1)
                if self.refresh_token():
                    return True
        except AttributeError:
            pass
        return False

    def delete_response(self, *args, **kwargs):
        response = self.get_simple_api_request(
            self.get_request_url(*args, **kwargs),
            headers=self.headers,
            method='delete')
        if self._handle_401_retry(response):
            response = self.get_simple_api_request(
                self.get_request_url(*args, **kwargs),
                headers=self.headers,
                method='delete')
        return response

    def post_response(self, *args, postdata=None, response_method='post', **kwargs):
        from tmdbhelper.lib.files.futils import json_dumps as data_dumps
        response = self.get_simple_api_request(
            self.get_request_url(*args, **kwargs),
            headers=self.headers,
            postdata=data_dumps(postdata) if postdata else None,
            method=response_method)
        if self._handle_401_retry(response):
            response = self.get_simple_api_request(
                self.get_request_url(*args, **kwargs),
                headers=self.headers,
                postdata=data_dumps(postdata) if postdata else None,
                method=response_method)
        return response

    def get_response(self, *args, **kwargs):
        response = self.get_api_request(self.get_request_url(*args, **kwargs), headers=self.headers)
        if self._handle_401_retry(response):
            response = self.get_api_request(self.get_request_url(*args, **kwargs), headers=self.headers)
        return response

    def get_response_json(self, *args, **kwargs):
        try:
            response = self.get_api_request(self.get_request_url(*args, **kwargs), headers=self.headers)
            if self._handle_401_retry(response):
                response = self.get_api_request(self.get_request_url(*args, **kwargs), headers=self.headers)
            return response.json()
        except ValueError:
            return {}
        except AttributeError:
            return {}
