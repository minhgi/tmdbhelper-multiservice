"""Account Info dialogs for Trakt, MDBList, Simkl and WeTrakr (Settings > Accounts).

The rows come from lib/addon/account_rows.py (the same file as Seren's), so the four windows show one order and wording. Nothing else from a
service reply is shown, logged or kept.
"""
from tmdbhelper.lib.addon import account_rows


def _cache_path(service):
    import os
    from tmdbhelper.lib.addon import api_limit
    return os.path.join(api_limit._folder(), f'account_info_{service}.json')    # pylint: disable=protected-access


def _who(token):
    """Who a sign-in belongs to, without keeping it ('' = unknown: nothing is kept or shown for it)."""
    from tmdbhelper.lib.addon import outbox
    return outbox.fingerprint(token)


def _reply(response):
    """The dict a reply holds, {} when there is none."""
    try:
        data = response.json()
    except Exception:
        return {}
    return data if isinstance(data, dict) else {}


def _show(title, service, who, values):
    """values = the window's rows by key; the Status row is filled here when the service gave none."""
    from xbmcgui import Dialog
    from tmdbhelper.lib.addon import api_limit
    values['status'] = api_limit.paused_text(service) or values.get('status') or 'Online'
    if values['status'] == 'Online':
        account_rows.remember(_cache_path(service), values, who)
    Dialog().select(title, account_rows.rows(values))


def _offline(title, service, who, reason, login=''):
    """The rows of the last read (same sign-in only), with the pause or the reason as Status."""
    from xbmcgui import Dialog
    from tmdbhelper.lib.addon import api_limit
    status = api_limit.paused_text(service) or f'Offline ({reason})'
    Dialog().select(title, account_rows.offline_rows(_cache_path(service), who, status, login_until=login))


def _trakt_login(api):
    data = api.authorization if isinstance(api.authorization, dict) else {}
    created, lasts = account_rows.number(data.get('created_at')), account_rows.number(data.get('expires_in'))
    return account_rows.login(created + lasts) if created and lasts else ''


def trakt_account_info(**kwargs):
    from xbmcgui import Dialog
    from tmdbhelper.lib.addon.logger import kodi_log
    from tmdbhelper.lib.api.trakt.api import TraktAPI

    title = 'TMDb Helper: Trakt Account'
    who = ''
    try:
        api = TraktAPI()  # never opens the login flow without force=True
        if not api.authorization:
            Dialog().ok('TMDb Helper', 'Trakt: Not authorised - authorise from settings.')
            return
        who = _who(api.authorization.get('access_token') if isinstance(api.authorization, dict) else '')

        def read(path, **params):
            response = api.get_response(path, **params)
            return (api.last_status() if response is None else response.status_code), response

        status, response = read('users/settings')
        if status != 200 or response is None:
            return _offline(title, 'trakt', who, f'HTTP {status} from Trakt' if status else 'no response from Trakt', _trakt_login(api))
        settings = _reply(response)
        if not isinstance(settings.get('user'), dict):
            return _offline(title, 'trakt', who, 'unreadable response from Trakt', _trakt_login(api))
        status, response = read('users/me/stats')
        stats = _reply(response) if status == 200 and response is not None else {}    # a private profile answers 204
        if account_rows.trakt_all_zero(stats):
            stats = account_rows.trakt_from_lists(read)
        values = account_rows.trakt_values(settings, stats)
        values['login'] = _trakt_login(api)
        _show(title, 'trakt', who, values)
    except Exception as exc:
        kodi_log(f'Trakt account info error: {type(exc).__name__}', 1)
        _offline(title, 'trakt', who, 'Trakt unreachable')


def _mdblist_login(api):
    """MDBList's login expiry is known only for TMDb Helper's own sign-in."""
    if not api.own_login():
        return ''
    return account_rows.login(api._stored()[2])    # pylint: disable=protected-access


def _mdblist_stats(headers, params):
    """GET /user/stats (not in MDBList's API docs): {} when it cannot be read, which only leaves the watched rows out."""
    import requests
    from tmdbhelper.lib.addon import api_limit
    from tmdbhelper.lib.addon.logger import kodi_log
    url = 'https://api.mdblist.com/user/stats'
    try:
        response = requests.get(url, params=params, headers=headers, timeout=8)
        if response.status_code == 429:
            api_limit.observe(url, response)
        return _reply(response) if response.status_code == 200 else {}
    except Exception as exc:
        kodi_log(f'MDBList account numbers not read: {type(exc).__name__}', 1)
        return {}


def mdblist_account_info(**kwargs):
    import requests
    from xbmcgui import Dialog
    from tmdbhelper.lib.addon.logger import kodi_log
    from tmdbhelper.lib.api.mdblist.api import MDbList

    title = 'TMDb Helper: MDBList Account'
    who = ''
    try:
        from tmdbhelper.lib.addon import api_limit
        api = MDbList()
        token = api.usable_token()
        if not token and not api.api_key:
            Dialog().ok('TMDb Helper', 'MDBList: Not authorised - authorise from settings.')
            return
        who = _who(token or api.api_key)
        headers = {'User-Agent': 'Mozilla/5.0', 'Accept': 'application/json'}
        params = {}
        if token:
            headers['Authorization'] = f'Bearer {token}'
        else:
            params['apikey'] = api.api_key
        # Direct one-shot request: the shared retry path would turn a 429 (the very case this screen
        # explains) into a stall and hide the X-RateLimit-* headers.
        try:
            response = requests.get('https://api.mdblist.com/user', params=params, headers=headers, timeout=10)
            # this one route answers a bad sign-in with 403 'Invalid OAuth token'; the others answer 401
            refused = response.status_code == 401 or (response.status_code == 403 and 'Invalid OAuth token' in response.text)
            fresh = api.fresh_token_after_401(token) if token and refused else ''
            if fresh:
                who = _who(fresh)
                headers['Authorization'] = f'Bearer {fresh}'
                response = requests.get('https://api.mdblist.com/user', params=params, headers=headers, timeout=10)
        except Exception as exc:
            # type name only - a requests exception's text can carry the full URL, apikey= included
            kodi_log(f'MDBList account info request failed: {type(exc).__name__}', 1)
            return _offline(title, 'mdblist', who, 'MDBList unreachable', _mdblist_login(api) if token else '')
        status = response.status_code
        login = _mdblist_login(api) if token else ''
        if not (200 <= status < 300 or status == 429):
            kodi_log(f'MDBList account info: HTTP {status}', 1)
            reason = 'sign-in refused - authorise again' if status in (401, 403) else f'HTTP {status} from MDBList'
            return _offline(title, 'mdblist', who, reason, login)
        data = _reply(response)
        stats = {}
        spent = account_rows.mdblist_values(status, data, response.headers, {})[1]
        if status == 200 and not spent and not api_limit.blocked_until('mdblist'):
            stats = _mdblist_stats(headers, params)
        values, spent = account_rows.mdblist_values(status, data, response.headers, stats)
        values['login'] = login
        if spent:
            values['status'] = 'Daily limit reached'
        if status == 429 or spent or api_limit.blocked_until('mdblist'):    # the watch numbers were not read: show the ones of the last read
            kept = account_rows.remembered(_cache_path('mdblist'), who)[0]
            values = {**kept, **{k: v for k, v in values.items() if v not in (None, '', [])}}
        _show(title, 'mdblist', who, values)
    except Exception as exc:
        kodi_log(f'MDBList account info error: {type(exc).__name__}', 1)
        _offline(title, 'mdblist', who, 'MDBList unreachable')


def simkl_account_info(**kwargs):
    from xbmcgui import Dialog
    from tmdbhelper.lib.addon.logger import kodi_log
    from tmdbhelper.lib.api.api_keys.simkl import TOKEN_EXPIRES
    from tmdbhelper.lib.api.simkl.api import SimklAPI

    title = 'TMDb Helper: Simkl Account'
    who = ''
    try:
        api = SimklAPI()
        if not api.user_token.value:
            Dialog().ok('TMDb Helper', 'Simkl: Not authorised - authorise from settings.')
            return
        who = _who(api.refresh_token or api.user_token.value)   # a V2 login's access token changes at every renewal, its refresh token does not

        def login():
            return account_rows.login(TOKEN_EXPIRES.value)

        first = api.account_read('/users/settings')
        if first is None or first.status_code != 200:
            reason = f'HTTP {first.status_code} from Simkl' if first is not None else 'no response from Simkl'
            return _offline(title, 'simkl', who, reason, login())
        data = _reply(first)
        if not isinstance(data.get('user'), dict) and not isinstance(data.get('account'), dict):
            # e.g. an error body for a rejected token - never present that as an online account
            return _offline(title, 'simkl', who, 'unexpected response from Simkl - token may be rejected, re-authorise', login())
        account = account_rows.part(data, 'account').get('id')
        second = api.account_read(f'/users/{account}/stats', method='post') if account else None
        stats = _reply(second) if second is not None and second.status_code == 200 else {}
        values = account_rows.simkl_values(data, stats)
        values['usage'] = account_rows.simkl_usage(getattr(first, 'headers', None), getattr(second, 'headers', None))
        values['login'] = login()
        _show(title, 'simkl', who, values)
    except Exception as exc:
        kodi_log(f'Simkl account info error: {type(exc).__name__}', 1)
        _offline(title, 'simkl', who, 'Simkl unreachable')


def wetrakr_account_info(**kwargs):
    from xbmcgui import Dialog
    from tmdbhelper.lib.addon.logger import kodi_log
    from tmdbhelper.lib.api.api_keys.wetrakr import TOKEN_EXPIRES
    from tmdbhelper.lib.api.wetrakr.api import WeTrakrAPI

    title = 'TMDb Helper: WeTrakr Account'
    who = ''
    try:
        api = WeTrakrAPI()
        if not api.is_authorized:
            Dialog().ok('TMDb Helper', 'WeTrakr: Not authorised - authorise from settings.')
            return
        status, values = account_rows.wetrakr_read(api)
        who = _who(api._user_id(api.access_token))    # pylint: disable=protected-access
        login = account_rows.login(TOKEN_EXPIRES.value)
        if status != 200:
            return _offline(title, 'wetrakr', who, 'WeTrakr unreachable or the sign-in was rejected', login)
        values['login'] = login
        _show(title, 'wetrakr', who, values)
    except Exception as exc:
        kodi_log(f'WeTrakr account info error: {type(exc).__name__}', 1)
        _offline(title, 'wetrakr', who, 'WeTrakr unreachable')
