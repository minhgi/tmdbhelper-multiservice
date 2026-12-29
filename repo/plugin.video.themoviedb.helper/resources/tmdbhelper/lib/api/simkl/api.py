import time
from threading import RLock
from jurialmunkey.window import get_property
from tmdbhelper.lib.api.request import RequestAPI
from tmdbhelper.lib.api.api_keys.simkl import V2_CLIENT_ID, USER_TOKEN, REFRESH_TOKEN, TOKEN_EXPIRES, AUTH_VERSION
from tmdbhelper.lib.addon.plugin import ADDONPATH
from tmdbhelper.lib.addon.logger import kodi_log
from tmdbhelper.lib.addon import simkl_pages

def saved_pages_folder():
    """Where the list answers kept for later pages are (addon/simkl_pages.py)."""
    import xbmcvfs
    return xbmcvfs.translatePath('special://profile/addon_data/plugin.video.themoviedb.helper/simkl_pages')


BASE_URL = 'https://api.simkl.com'
APP_NAME = 'tmdbhelper'
APP_VERSION = '1.0'
V2_SCOPE = 'media:read media:write'
V2_DEVICE_GRANT = 'urn:ietf:params:oauth:grant-type:device_code'
REFRESH_MARGIN = 24 * 3600  # Simkl: renew an access token (valid 7 days) when about a day is left
CATALOG_PATHS = ('/movies/', '/tv/', '/anime/', '/redirect')  # Simkl's public catalog reads: answered without a user token (and cached), so sent with the client id only
SIGNED_OUT_NOTICE = 'Simkl.SignedOutNotice'  # Home window property: the "sign in again" notice is shown once per Kodi session


def _to_int(value, default=0):
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def _error_code(response):
    """ The `error` of a Simkl JSON error body, '' when there is none """
    try:
        body = response.json()
    except Exception:
        return ''
    return f'{body.get("error") or ""}' if isinstance(body, dict) else ''


class SimklAPI(RequestAPI):
    """ Simkl client. The only login is AUTH V2 (device code sign-in with TMDb Helper's own V2 app: simkl_token holds a 7 day access token,
    simkl_refresh_token a 180 day refresh token that Simkl does not rotate, simkl_auth_version is v2). AUTH V1 was removed in 7.5.94. """

    user_token = USER_TOKEN

    def __init__(self):
        self._lock = RLock()
        super(SimklAPI, self).__init__(
            req_api_key='',
            req_api_name='Simkl',
            req_api_url=BASE_URL)
        self._drop_v1_login()

    # -- stored login ----------------------------------------------------------------------------------------------------

    @staticmethod
    def _is_v2():
        return f'{AUTH_VERSION.value or ""}'.strip() == 'v2' and bool(V2_CLIENT_ID)

    def _drop_v1_login(self):
        """ A simkl_token with no simkl_auth_version and no refresh token is an old AUTH V1 login: it cannot work with the V2 app id, so it is
        erased (once: the check is false afterwards). A login being written by Account Manager has its version or refresh token first. """
        try:
            if V2_CLIENT_ID and f'{USER_TOKEN.value or ""}'.strip() and not f'{AUTH_VERSION.value or ""}'.strip() and not self.refresh_token:
                USER_TOKEN.value = ''
                kodi_log('Simkl: the old AUTH V1 login was removed - sign in again', 1)
        except Exception as exc:
            kodi_log(f'Simkl: V1 login check failed - {type(exc).__name__}', 1)

    @property
    def client_id(self):
        """ The id of TMDb Helper's Simkl app (a property so the shared request class, which assigns req_api_key, always gets the current value). """
        return V2_CLIENT_ID

    @property
    def req_api_key(self):
        return f'client_id={self.client_id}'

    @req_api_key.setter
    def req_api_key(self, value):
        pass  # the shared request class assigns it in __init__; it always follows the login (client_id above)

    @property
    def refresh_token(self):
        return f'{REFRESH_TOKEN.value or ""}'.strip()

    def _expiring(self, margin=REFRESH_MARGIN):
        """ True when the access token is known to expire within `margin` seconds (an unknown expiry counts as fine) """
        expires = _to_int(TOKEN_EXPIRES.value)
        return bool(expires) and expires - time.time() < margin

    def _clear_v2_login(self):
        USER_TOKEN.value = ''
        REFRESH_TOKEN.value = ''
        TOKEN_EXPIRES.value = ''
        AUTH_VERSION.value = ''

    @property
    def authorization(self):
        return self.user_token.value or ''

    @property
    def auth_headers(self):
        token = self._usable_token() if self._is_v2() else ''
        if not token:
            return {}
        return {
            'Authorization': f'Bearer {token}',
            'simkl-api-key': self.client_id,
        }

    # -- V2 tokens ---------------------------------------------------------------------------------------------------------

    def _oauth_post(self, path, form):
        """ POST a form to a Simkl /oauth2/ endpoint: no Authorization header, never through the shared request class (which logs request
        headers on an error). Returns the Response (any status) or None when Simkl could not be reached. """
        import requests
        try:
            return requests.post(
                f'{BASE_URL}{path}', data=form, params={'app-name': APP_NAME, 'app-version': APP_VERSION},
                headers={'User-Agent': f'{APP_NAME}/{APP_VERSION}', 'Accept': 'application/json'}, timeout=15)
        except requests.exceptions.RequestException as exc:
            kodi_log(f'Simkl {path}: request failed - {type(exc).__name__}', 1)
            return None

    def _store_tokens(self, response):
        """ Save the tokens of a 200 answer from /oauth2/token. Simkl does not rotate the refresh token (the answer repeats it), so an answer
        without one keeps the stored value. """
        try:
            data = response.json()
        except ValueError:
            return False
        access = f'{data.get("access_token") or ""}'
        if not access:
            return False
        AUTH_VERSION.value = 'v2'  # first: another process that finds a token with no version takes it for an old V1 login and erases it (_drop_v1_login)
        refresh = f'{data.get("refresh_token") or ""}'
        if refresh:
            REFRESH_TOKEN.value = refresh
        TOKEN_EXPIRES.value = f'{int(time.time()) + _to_int(data.get("expires_in"), 604800)}'
        USER_TOKEN.value = access
        if 'media:write' not in f'{data.get("scope") or ""}':
            kodi_log(f'Simkl login has no media:write scope: {data.get("scope")}', 1)
        return True

    def _usable_token(self):
        """ The access token of a V2 login, renewed first when it is about to expire (or when only the refresh token is stored) """
        token = f'{USER_TOKEN.value or ""}'.strip()
        if (not token or self._expiring()) and self.refresh_token:
            self._refresh(seen_access=token)
            token = f'{USER_TOKEN.value or ""}'.strip()
        return token

    def _refresh(self, seen_access):
        """ Trade the stored refresh token for a new access token. seen_access is the access token the caller used (empty if it had none).
        True when a usable access token is stored afterwards. Simkl ends the old access token the moment a new one is issued, so the login is read
        again inside the lock (another process may have renewed it meanwhile). The login is cleared only when Simkl answers 400 invalid_grant
        (the refresh token is gone); a network failure, 429 or 5xx keeps it for the next try. """
        with self._lock:
            access, refresh = f'{USER_TOKEN.value or ""}'.strip(), self.refresh_token
            if access and access != seen_access and not self._expiring():
                return True  # another process (service or script) renewed it meanwhile
            if not refresh:
                return False
            response = self._oauth_post('/oauth2/token', {'grant_type': 'refresh_token', 'client_id': V2_CLIENT_ID, 'refresh_token': refresh})
            if response is None:
                return False
            if response.status_code == 200:
                if self._store_tokens(response):
                    kodi_log('Simkl token refreshed', 1)
                    return True
                kodi_log('Simkl token refresh: no access token in the answer, login kept', 1)
                return False
            if response.status_code == 400 and _error_code(response) == 'invalid_grant':
                self._signed_out('refresh token refused (invalid_grant)')
            else:
                kodi_log(f'Simkl token refresh: HTTP {response.status_code}, login kept', 1)
            return False

    def _signed_out(self, reason):
        self._clear_v2_login()
        kodi_log(f'Simkl signed out locally: {reason}', 1)
        if get_property(SIGNED_OUT_NOTICE):
            return
        get_property(SIGNED_OUT_NOTICE, set_property='1')
        from xbmcgui import Dialog
        Dialog().notification('TMDbHelper', 'Simkl: sign in again (the saved login was refused)', icon=f'{ADDONPATH}/icon.png')

    def _with_token(self, request, headers):
        """ A V2 client id demands a user token on every request except the public catalog reads (Simkl answers 401 user_token_required otherwise).
        Some callers build a request with the client id only (the title search and episode lists of the numbering check): they get the token here. """
        if not self._is_v2() or (headers and headers.get('Authorization')) or not (request or '').startswith(BASE_URL):
            return headers
        path = request[len(BASE_URL):].split('?')[0]
        if any(path.startswith(prefix) for prefix in CATALOG_PATHS):
            return headers
        token = self._usable_token()
        if not token:
            return headers
        return {**(headers or {}), 'Authorization': f'Bearer {token}', 'simkl-api-key': self.client_id}

    def get_simple_api_request(self, request=None, postdata=None, headers=None, method=None):
        """ Every request to Simkl passes here. A change (postdata or a method) throws away the list answers kept for later pages,
        unless Simkl refused it for too many requests: then nothing changed. """
        response = None
        try:
            response = self._send(request=request, postdata=postdata, headers=headers, method=method)
            return response
        finally:
            if (postdata or method) and getattr(response, 'status_code', None) != 429:
                simkl_pages.note_change(saved_pages_folder())

    def _send(self, request=None, postdata=None, headers=None, method=None):
        """ One request, repaired once on a 401. A V2 request that answers 401 is repaired once: invalid_client / user_token_required are
        configuration problems (never touched), anything else means the access token was replaced or has run out, so it is renewed (or the
        renewed one another process stored is used) and the request is sent again. The login is never cleared by a 401 itself. """
        headers = self._with_token(request, headers)
        response = super().get_simple_api_request(request=request, postdata=postdata, headers=headers, method=method)
        if response is None or getattr(response, 'status_code', 0) != 401 or not self._is_v2() or not headers:
            return response
        sent = f'{headers.get("Authorization") or ""}'
        if not sent.startswith('Bearer '):
            return response
        if _error_code(response) in ('invalid_client', 'user_token_required'):
            return response
        if not self._refresh(seen_access=sent[7:]):
            return response
        retry_headers = dict(headers)
        retry_headers['Authorization'] = f'Bearer {USER_TOKEN.value}'
        return super().get_simple_api_request(request=request, postdata=postdata, headers=retry_headers, method=method)

    # -- sign in / out -----------------------------------------------------------------------------------------------------

    def login(self, force=True):
        if not force:
            return
        from xbmcgui import Dialog
        import xbmc

        response = self._oauth_post('/oauth2/device', {'client_id': V2_CLIENT_ID, 'scope': V2_SCOPE})
        try:
            device = response.json() if response is not None and response.status_code == 200 else None
        except ValueError:
            device = None
        if not device or not device.get('user_code') or not device.get('device_code'):
            Dialog().ok('Simkl', 'Authorization request failed.')
            return

        user_code = device['user_code']
        device_code = device['device_code']
        expires_in = _to_int(device.get('expires_in'), 900)
        interval = max(_to_int(device.get('interval'), 5), 1)

        from tmdbhelper.lib.api.wetrakr.authdialog import WeTrakrAuthDialog  # the QR dialog of the WeTrakr sign-in, used for every device sign-in (the text dialog when it cannot be shown)
        verification_url = device.get('verification_uri') or device.get('verification_url') or 'https://simkl.com/pin'
        auth_dialog = WeTrakrAuthDialog(
            verification_url, user_code, service='Simkl',
            qr_link=device.get('verification_uri_complete') or f'{verification_url.rstrip("/")}?user_code={user_code}')  # opens the page with the code filled in
        auth_dialog.create()

        deadline = time.monotonic() + expires_in
        signed_in = False
        while time.monotonic() < deadline and not signed_in:
            if auth_dialog.iscanceled():
                auth_dialog.close()
                return
            xbmc.Monitor().waitForAbort(interval)
            if xbmc.Monitor().abortRequested():
                auth_dialog.close()
                return
            left = max(deadline - time.monotonic(), 0)
            auth_dialog.update(int((expires_in - left) * 100 / expires_in), left)

            result = self._oauth_post('/oauth2/token', {'grant_type': V2_DEVICE_GRANT, 'client_id': V2_CLIENT_ID, 'device_code': device_code})
            if result is None:
                continue
            if result.status_code == 200:
                signed_in = self._store_tokens(result)
                continue
            code = _error_code(result)
            if code == 'slow_down':
                interval += 5  # Simkl: add 5 seconds, retrying sooner extends the lockout
            elif code == 'expired_token' or result.status_code == 401:
                break  # the code is dead (or the app id was refused): no point in polling on

        auth_dialog.close()

        if not signed_in:
            Dialog().ok('Simkl', 'Authorization failed or timed out.')
            return

        kodi_log('Simkl authenticated successfully (AUTH V2)', 1)
        Dialog().notification('TMDbHelper', 'Simkl authorized', icon=f'{ADDONPATH}/icon.png')

    def logout(self):
        from xbmcgui import Dialog
        if not Dialog().yesno('Simkl', 'Logout of Simkl account?'):
            return
        if self._is_v2():  # a V2 login is also revoked on simkl.com (best effort)
            token = self.refresh_token or f'{USER_TOKEN.value or ""}'.strip()
            if token:
                self._oauth_post('/oauth2/revoke', {'client_id': V2_CLIENT_ID, 'token': token})
        self.user_token.value = ''
        self._clear_v2_login()
        simkl_pages.note_change(saved_pages_folder())
        self.simkl_syncdata.clear_all()  # Nothing of this account may survive into the next login
        kodi_log('Simkl logged out', 1)
        from tmdbhelper.lib.script.method.kodi_utils import container_refresh
        container_refresh()
        Dialog().ok('Simkl', 'Simkl account logged out.')

    @property
    def simkl_syncdata(self):
        try:
            return self._simkl_syncdata
        except AttributeError:
            from tmdbhelper.lib.api.simkl.sync.datasync import SimklSyncData
            self._simkl_syncdata = SimklSyncData(self)
            return self._simkl_syncdata

    def get_paginated(self, response, page=1, limit=None, permitted_types=None, trakt_style=False):
        from tmdbhelper.lib.items.itemlist import ItemListPagination
        if isinstance(response, dict):
            response = {k: v for k, v in response.items() if isinstance(v, list)}
        return ItemListPagination(response or {}, page=page, limit=limit,
                                  permitted_types=permitted_types, trakt_style=trakt_style, global_sort=not trakt_style,
                                  shown_titles=True)  # Simkl's titles are not always the ones shown

    def account_read(self, path, method=None):
        """ One read for the account window: the Response of any status, or None. Not through get_simple_api_request: Simkl's stats read is a
        POST, which would throw away the saved list pages. A pause still holds it (RequestAPI.get_simple_api_request). """
        return self._send(f'{BASE_URL}{path}', headers={**self.auth_headers, 'Content-Type': 'application/json'}, method=method)
