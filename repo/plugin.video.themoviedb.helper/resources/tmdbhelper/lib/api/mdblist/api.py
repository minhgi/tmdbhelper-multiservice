import time
import threading
from hashlib import sha256
from jurialmunkey.window import get_property
from tmdbhelper.lib.api.request import RequestAPI
from tmdbhelper.lib.addon.permissions import __access__
from tmdbhelper.lib.api.api_keys.mdblist import API_KEY, CLIENT_ID, USER_TOKEN
from tmdbhelper.lib.addon.plugin import ADDONPATH
from tmdbhelper.lib.addon.logger import kodi_log
from tmdbhelper.lib.items.itemlist import ItemListPagination, ListPagination

OAUTH_URL = 'https://api.mdblist.com/oauth/'
REFRESH_LEAD = 3 * 24 * 3600   # renew TMDb Helper's own sign-in this long before it expires (as Account Manager does)
RENEW_BACKOFF = 900            # after a failed renewal no new try for 15 min (all processes)
LOCK_PROP = 'MDBList.Renewing'          # Home property: time stamp of the process renewing right now
LOCK_STALE = 30                # a lock older than this is ignored (its process died)
LOCK_WAIT = 15                 # how long a second process waits for a renewal in progress, after a 401
BACKOFF_PROP = 'MDBList.RenewBackoff'
SIGNED_OUT_NOTICE = 'MDBList.SignedOutNotice'
LOGIN_KEYS = ('mdblist_token', 'mdblist_refresh_token', 'mdblist_token_expires', 'mdblist_token_owner')


def _fingerprint(token):
    return sha256(token.encode('utf-8')).hexdigest()[:16] if token else ''


def _num(value):
    try:
        return float(value)
    except (TypeError, ValueError):
        return 0.0


SAVE_TRIES = 5  # 0.5 s apart


def _addon():
    """ A fresh Addon object that read the whole settings file, or None: another process may have rotated the login since this process read its
    settings, and an object loaded while the file was being written reads only defaults and saves nothing """
    from tmdbhelper.lib.addon.plugin import _new_plugin
    plugin = _new_plugin()
    return plugin._addon if plugin else None


class MDbListPaginationLists(ListPagination):
    """ Paginates and configures items in a list of lists """

    owner = False  # True when the list of lists is the signed-in user's own ('Your lists')

    def map_item(self, i):
        item = {}
        item['label'] = i.get('name')
        item['infolabels'] = {'plot': i.get('description'), 'studio': [i.get('user_name')]}
        item['art'] = {'icon': f'{ADDONPATH}/resources/icons/mdblist/mdblist.png'}
        item['params'] = {
            'info': 'mdblist_userlist',
            'list_name': i.get('name'),
            'list_id': i.get('id'),
            'plugin_category': i.get('name')}
        item['unique_ids'] = {
            'mdblist': i.get('id'),
            'slug': i.get('slug'),
            'user': i.get('user_id')}
        if i.get('dynamic'):
            item['params']['dynamic'] = 'true'
        if self.owner:
            # Lets the list's items offer 'Remove from list' (only own lists can be edited). NOT named 'owner': Trakt's
            # 'Add to user list' item reads param.owner too (without checking the source) and would turn into 'Remove'.
            item['params']['mdblist_owner'] = 'true'
        return item

    @property
    def items(self):
        try:
            return self._items
        except AttributeError:
            self.update_pagination()
            return self._items

    def update_pagination(self):
        self._paginated_items = self.get_updated_pagination()
        self._items = [j for j in (self.map_item(i) for i in self.paginated_items.items) if j]


class MDbListRatingMapping():
    ratings_translation = {
        'tomatoes': 'rottentomatoes_rating',
        'tomatoesaudience': 'rottentomatoes_usermeter',
        'popcorn': 'rottentomatoes_usermeter'}

    def __init__(self, meta):
        self.meta = meta

    @property
    def meta_ratings(self):
        try:
            return self.meta['ratings']
        except (KeyError, TypeError):
            return []

    @property
    def ratings(self):
        try:
            return self._ratings
        except AttributeError:
            return self.get_ratings()

    def get_ratings(self):
        ratings = {}
        ratings['mdblist_rating'] = self.meta.get('score')

        for i in self.meta_ratings:
            try:
                name = i['source']
            except KeyError:
                continue
            if i.get('value'):
                ratings[self.ratings_translation.get(name) or f'{name}_rating'] = i['value']
            if i.get('votes'):
                ratings[f'{name}_votes'] = i['votes']

        self._ratings = ratings
        return self._ratings


class MDbList(RequestAPI):

    api_key = API_KEY
    client_id = CLIENT_ID
    user_token = USER_TOKEN

    def __init__(self, api_key=None):
        api_key = api_key or self.api_key

        super(MDbList, self).__init__(
            req_api_key=f'apikey={api_key}',
            req_api_name='MDbList.v2',
            req_api_url='https://api.mdblist.com')  # OLD API = https://mdblist.com/api
        MDbList.api_key = api_key

    @property
    def authorization(self):
        return self.user_token.value or ''

    @property
    def auth_headers(self):
        token = self.usable_token()
        if not token:
            return {}
        return {'Authorization': f'Bearer {token}'}

    # -- TMDb Helper's own sign-in renews itself. Account Manager's pushed token has no matching fingerprint and is never renewed here. --
    _renew_lock = threading.RLock()  # class level: one process makes many MDbList objects

    @staticmethod
    def _stored():
        if not (__access__.has_access('internal') or __access__.has_access('mdblist')):
            return '', '', 0.0, ''  # the same gate as api_keys/mdblist.py: other add-ons do not get the sign-in
        addon = _addon()
        if addon is None:
            return '', '', 0.0, ''  # not the long-lived object: its old refresh token would be refused and read as a sign-out
        access, refresh, expires, owner = (f'{addon.getSettingString(key) or ""}'.strip() for key in LOGIN_KEYS)
        return access, refresh, _num(expires), owner

    @staticmethod
    def _write(**values):
        """ False when nothing was written """
        if not (__access__.has_access('internal') or __access__.has_access('mdblist')):
            return False  # nor may they change it
        addon = _addon()
        if addon is None:
            return False
        for key, value in values.items():
            addon.setSettingString(key, value)
        return True

    def _save(self, **values):
        """ _write, tried again while the settings file is being written: a rotated refresh token that is not saved is lost """
        for attempt in range(SAVE_TRIES):
            if self._write(**values):
                return
            time.sleep(0.5)

    @staticmethod
    def _is_own(access, refresh, owner):
        return bool(access and refresh and owner and _fingerprint(access) == owner)

    def own_login(self):
        access, refresh, _, owner = self._stored()
        return self._is_own(access, refresh, owner)

    @staticmethod
    def _expiring(expires):
        return bool(expires) and expires - time.time() < REFRESH_LEAD  # unknown expiry: renewed only after a 401

    def usable_token(self):
        """ The saved access token; TMDb Helper's own login is renewed first when it expires soon. Never waits for another process's
        renewal here: the token is still good for days and this is also called on Kodi's player thread. """
        access, refresh, expires, owner = self._stored()
        if self._is_own(access, refresh, owner) and self._expiring(expires):
            return self._renew(seen_access=access, refused=False) or access
        return access

    @staticmethod
    def _oauth_post(path, form):
        """ Not through the shared request class: it logs the posted form on errors, and that holds the refresh token """
        import requests
        try:
            return requests.post(f'{OAUTH_URL}{path}', data=form, timeout=15,
                                 headers={'User-Agent': 'TMDbHelper', 'Accept': 'application/json'})
        except requests.exceptions.RequestException as exc:
            kodi_log(f'MDBList oauth/{path}: request failed - {type(exc).__name__}', 1)
            return None

    @staticmethod
    def _backing_off():
        return _num(get_property(BACKOFF_PROP)) > time.time()

    @staticmethod
    def _back_off():
        get_property(BACKOFF_PROP, set_property=f'{time.time() + RENEW_BACKOFF}')

    @staticmethod
    def _settings_open():
        import xbmc
        return xbmc.getCondVisibility('Window.IsVisible(addonsettings)')  # hidden settings do not save while it is open

    @staticmethod
    def _lock_acquire(wait):
        """ Shared by every Kodi process. Returns the lock's stamp, or None (held by another, or abort) """
        import xbmc
        monitor, deadline = xbmc.Monitor(), time.time() + wait
        while True:
            held = _num(get_property(LOCK_PROP))
            if not held or time.time() - held > LOCK_STALE:
                stamp = f'{time.time():.6f}'
                get_property(LOCK_PROP, set_property=stamp)
                if f'{get_property(LOCK_PROP) or ""}' == stamp:
                    return stamp
            if time.time() >= deadline or monitor.waitForAbort(0.25):
                return None

    @staticmethod
    def _lock_release(stamp):
        if stamp and f'{get_property(LOCK_PROP) or ""}' == stamp:
            get_property(LOCK_PROP, clear_property=True)

    def _renew(self, seen_access, refused):
        """ Trade the own refresh token for new tokens. Returns the access token to use now when it differs from a refused one, else '' """
        if self._backing_off() or self._settings_open():
            return ''
        with self._renew_lock:
            stamp = self._lock_acquire(LOCK_WAIT if refused else 0)
            try:
                access, refresh, expires, owner = self._stored()  # fresh read: another process may have renewed meanwhile
                if not self._is_own(access, refresh, owner):
                    return ''
                if access != seen_access:
                    return access
                if not stamp:
                    return ''
                if not refused and not self._expiring(expires):
                    return access
                response = self._oauth_post('token/', {
                    'grant_type': 'refresh_token', 'refresh_token': refresh, 'client_id': self.client_id})
                if response is None:
                    self._back_off()
                    return ''
                try:
                    data = response.json() or {}
                except ValueError:
                    data = {}
                if response.status_code == 200:
                    fresh = self._store_tokens(data, keep_refresh=refresh)
                    if fresh:
                        kodi_log('MDBList sign-in renewed', 1)
                        return fresh
                error = f'{data.get("error") or ""}'
                if response.status_code in (400, 401) and error == 'invalid_grant':
                    now = self._stored()
                    if now[1] != refresh and self._is_own(now[0], now[1], now[3]):
                        return now[0]  # another writer rotated it after all: theirs is the live one
                    if now[1] == refresh:
                        self._signed_out()
                    return ''
                kodi_log(f'MDBList sign-in renewal: HTTP {response.status_code} {error or "-"}, login kept', 1)
                self._back_off()
                return ''
            finally:
                self._lock_release(stamp)

    def _store_tokens(self, data, keep_refresh=''):
        """ Save a token answer; returns the access token, or '' when it holds none """
        access = f'{data.get("access_token") or ""}'
        if not access:
            return ''
        refresh = f'{data.get("refresh_token") or keep_refresh}'
        expires_in = _num(data.get('expires_in'))
        self._save(mdblist_refresh_token=refresh,
                    mdblist_token_expires=f'{int(time.time() + expires_in)}' if expires_in else '',
                    mdblist_token_owner=_fingerprint(access) if refresh else '',
                    mdblist_token=access)
        saved = self._stored()
        if saved[0] != access or saved[1] != refresh:
            kodi_log('MDBList sign-in did NOT save - sign in again if MDBList stops working', 1)
        return access

    def _clear_login(self):
        self._save(mdblist_token_owner='', mdblist_refresh_token='', mdblist_token_expires='', mdblist_token='')  # never the API key

    def _signed_out(self):
        self._clear_login()
        kodi_log('MDBList signed out: the refresh token was refused (invalid_grant)', 1)
        if get_property(SIGNED_OUT_NOTICE):
            return
        get_property(SIGNED_OUT_NOTICE, set_property='1')
        from xbmcgui import Dialog
        Dialog().notification('TMDbHelper', 'MDBList sign-in expired - authorize again in the settings', icon=f'{ADDONPATH}/icon.png')

    def fresh_token_after_401(self, sent):
        """ The token to retry with after MDBList refused `sent`, or '' """
        access, refresh, _, owner = self._stored()
        if access and access != sent:
            return access
        if self._is_own(access, refresh, owner):
            fresh = self._renew(seen_access=sent, refused=True)
            return fresh if fresh and fresh != sent else ''
        return ''

    @property
    def mdblist_syncdata(self):
        try:
            return self._mdblist_syncdata
        except AttributeError:
            from tmdbhelper.lib.api.mdblist.sync.datasync import MDbListSyncData
            self._mdblist_syncdata = MDbListSyncData(self)
            return self._mdblist_syncdata

    def _with_token(self, request, headers):
        """ Without an API key the sign-in token authorises the request. Added here, below get_api_request, so that the library's
        error log (which prints the headers it was given) never holds it. """
        if self.api_key or not request or not request.startswith(self.req_api_url) or '/oauth/' in request:
            return headers
        if headers and headers.get('Authorization'):
            return headers
        auth = self.auth_headers
        return {**(headers or {}), **auth} if auth else headers

    def get_simple_api_request(self, request=None, postdata=None, headers=None, method=None):
        headers = self._with_token(request, headers)
        response = super().get_simple_api_request(request=request, postdata=postdata, headers=headers, method=method)
        if (response is None or getattr(response, 'status_code', 0) != 401 or not request
                or not request.startswith(self.req_api_url) or '/oauth/' in request):
            return response
        sent = f'{(headers or {}).get("Authorization") or ""}'
        if not sent.startswith('Bearer '):
            return response
        fresh = self.fresh_token_after_401(sent[7:])
        if not fresh:
            return response
        retry = super().get_simple_api_request(
            request=request, postdata=postdata, headers={**headers, 'Authorization': f'Bearer {fresh}'}, method=method)
        if retry is not None and getattr(retry, 'status_code', 0) == 401:
            self._back_off()  # the new token is refused too: stop renewing for a while
        return retry

    def login(self, force=True):
        if not force:
            return
        from xbmcgui import Dialog, DialogProgress
        import xbmc

        response = self.get_api_request_json(
            'https://api.mdblist.com/oauth/device-authorization/',
            postdata={'client_id': self.client_id, 'scope': 'write'})
        if not response or not response.get('device_code'):
            Dialog().ok('MDBList', 'Authorization request failed.')
            return

        device_code = response['device_code']
        user_code = response['user_code']
        verification_url = response.get('verification_url', 'https://mdblist.com/oauth/device/')
        expires_in = int(response.get('expires_in', 300))
        interval = int(response.get('interval', 5))

        progress = 0
        from tmdbhelper.lib.api.wetrakr.authdialog import WeTrakrAuthDialog  # the QR dialog of the WeTrakr sign-in, used for every device sign-in (the text dialog when it cannot be shown)
        auth_dialog = WeTrakrAuthDialog(
            verification_url, user_code, service='MDBList',
            qr_link=response.get('verification_uri_complete') or verification_url)  # MDBList's own complete link, the code is in it
        auth_dialog.create()

        approved = None
        while progress < expires_in:
            if auth_dialog.iscanceled():
                auth_dialog.close()
                return
            xbmc.Monitor().waitForAbort(interval)
            if xbmc.Monitor().abortRequested():
                auth_dialog.close()
                return
            progress += interval
            auth_dialog.update(int(progress * 100 / expires_in), max(expires_in - progress, 0))

            result = self.get_api_request_json(
                'https://api.mdblist.com/oauth/token/',
                postdata={
                    'grant_type': 'urn:ietf:params:oauth:grant-type:device_code',
                    'device_code': device_code,
                    'client_id': self.client_id})
            if result and result.get('access_token'):
                approved = result
                break

        auth_dialog.close()

        if not approved:
            Dialog().ok('MDBList', 'Authorization failed or timed out.')
            return

        self._clear_login()
        self._store_tokens(approved)
        for prop in (BACKOFF_PROP, SIGNED_OUT_NOTICE):
            get_property(prop, clear_property=True)
        kodi_log(f'MDBList authenticated successfully, refresh token {"issued" if approved.get("refresh_token") else "NOT issued"}', 1)
        Dialog().notification('TMDbHelper', 'MDBList authorized', icon=f'{ADDONPATH}/icon.png')

    def logout(self):
        from xbmcgui import Dialog
        if not Dialog().yesno('MDBList', 'Logout of MDBList account?'):
            return

        token = self._stored()[0]
        if token and self.own_login():  # a token pushed by Account Manager is shared with Seren: never revoke it from here
            self.get_api_request(
                'https://api.mdblist.com/oauth/revoke_token/',
                postdata={'token': token, 'client_id': self.client_id})

        self._clear_login()
        for prop in (BACKOFF_PROP, SIGNED_OUT_NOTICE):
            get_property(prop, clear_property=True)
        self.mdblist_syncdata.clear_all()  # Nothing of this account may survive into the next login
        kodi_log('MDBList logged out', 1)
        from tmdbhelper.lib.script.method.kodi_utils import container_refresh
        container_refresh()
        Dialog().ok('MDBList', 'MDBList account logged out.')

    def modify_static_list(self, list_id, media_type, media_id, media_provider='tmdb', action='add'):
        item = {f'{media_type}s': [{media_provider: media_id}]}
        path = self.get_request_url('lists', list_id, 'items', action)
        return self.get_api_request(path, postdata=item, method='json')

    def get_static_lists(self, allow_saved=False):
        """ Own static lists (dynamic lists reject manual add/remove). Never cached, so a picker opened straight
        after a create / rename / delete is current. Returns None without credentials, a (possibly empty) list otherwise. """
        if not (self.api_key or self.user_token.value):
            return
        response = self.get_request('lists', 'user', headers=self.auth_headers or None, cache_refresh=True)
        live = [i for i in response if isinstance(i, dict) and not i.get('dynamic')] if isinstance(response, list) else None
        # While MDBList is paused (queue on) the add picker uses the names read before (static_lists_saved True)
        from tmdbhelper.lib.addon import outbox
        from tmdbhelper.lib.monitor.outbox_send import OutboxSender
        lists, self.static_lists_saved = outbox.custom_lists_for_picker(live, lambda: OutboxSender().account('mdblist'), allow_saved)
        return lists or []

    def write_list_request(self, method, *path_parts, payload=None):
        """ List-management write. Returns the response object whatever its status (None only if the request never got
        an answer), because get_api_request throws a 4xx body away and the list limit (403) has to be told apart.
        reqapi has no JSON-body PUT ('put' sends form data), so PUT carries a serialised body plus a Content-Type. """
        from json import dumps
        headers = dict(self.auth_headers)
        if method == 'put':
            headers['Content-Type'] = 'application/json'
            payload = dumps(payload)
        return self.get_simple_api_request(
            self.get_request_url(*path_parts), postdata=payload, headers=headers or None, method=method)

    def create_list(self, name, private=True):
        return self.write_list_request('json', 'lists', 'user', 'add', payload={'name': name, 'private': bool(private)})

    def update_list(self, list_id, **fields):
        return self.write_list_request('put', 'lists', list_id, payload=fields)

    def delete_list(self, list_id):
        return self.write_list_request('delete', 'lists', list_id)

    def get_details(self, media_type, media_id, media_provider='tmdb'):
        return self.get_request_sc(media_provider, media_type, media_id)  # TODO: Add append_to_response=review ?

    def get_ratings(self, media_type, media_id, media_provider='tmdb'):
        response = self.get_details(media_type, media_id, media_provider=media_provider)
        response = MDbListRatingMapping(response)
        return response.ratings

    def get_list_of_lists(self, path, page=1, limit: int = None, owner=False):
        response = self.get_request_sc(path, cache_refresh=True if page == 1 else False)
        response = MDbListPaginationLists(response, page=page, limit=limit or 250)
        response.owner = owner
        return response.items if not response.next_page else response.items + response.next_page

    def get_list_of_lists_search(self, query):
        return self.get_list_of_lists(path=f'lists/search?query={query}')

    def get_all_list_items(self, path, max_pages=50):
        """ GET a list's /items to completion, merging the pages. One request returns only the first server page, so a bigger list
        came back truncated. MDBList flags a further page in the X-Has-More response header (not in the body), so the raw response is
        read, not get_request_sc's parsed body; each next page is asked for with offset = items served so far (no limit: the server's
        page size is the one the first request already worked with). Returns the merged {'movies': [...], 'shows': [...]}, or None
        when any page fails or the page budget runs out: an empty or part-way list must not pass for the whole list. """
        combined = {}
        seen = set()
        offset = 0
        for _ in range(max_pages):
            response = self.get_api_request(self.get_request_url(path, offset=offset or None), headers=self.headers)
            try:
                page = response.json() if response is not None else None
            except ValueError:
                page = None
            if not isinstance(page, dict):
                return None
            served = 0
            for k, v in page.items():
                if not isinstance(v, list):
                    continue
                for i in v:
                    served += 1
                    key = (k, i.get('id'), i.get('mediatype')) if isinstance(i, dict) else None
                    if key and key in seen:
                        continue
                    seen.add(key)
                    combined.setdefault(k, []).append(i)
            if offset and not served:  # the page after a has_more page came back empty: a failed read, not the end
                return None
            has_more = str(response.headers.get('X-Has-More', '')).lower() == 'true' or bool((page.get('pagination') or {}).get('has_more'))
            if not has_more:
                return combined
            if not served:
                return None
            offset += served
        return None

    def get_custom_trakt_style_list(self, list_id):
        path = f'lists/{list_id}/items'
        response = self.get_all_list_items(path)
        total = sum(len(v) for v in response.values() if isinstance(v, list)) if isinstance(response, dict) else 0
        return self.get_paginated(response, limit=total or None, permitted_types=('movie', 'show'), trakt_style=True)

    def get_custom_list(self, list_id, page=1, limit: int = None):
        path = f'lists/{list_id}/items'
        from tmdbhelper.lib.items.listgenre import request_params
        response = self.get_request_sc(path, cache_refresh=True if page == 1 else False, **request_params())
        response = self.get_paginated(response, page=page, limit=limit)
        return response

    def get_paginated(self, response, page=1, limit: int = None, permitted_types: tuple = None, trakt_style=False):
        # Strip non-list values (e.g. 'pagination' dict) before handing to
        # ItemListPagination — it iterates all dict values and crashes on non-lists.
        if isinstance(response, dict):
            response = {k: v for k, v in response.items() if isinstance(v, list)}
        return ItemListPagination(response or {}, page=page, limit=limit, permitted_types=permitted_types, trakt_style=trakt_style, global_sort=not trakt_style)
