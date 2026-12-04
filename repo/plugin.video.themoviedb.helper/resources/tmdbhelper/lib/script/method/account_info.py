"""Account Info dialogs for Trakt, MDBList, Simkl and WeTrakr (Settings > Accounts).

Each dialog is built only from the fields named in its formatter below - nothing else from the
service response is shown or logged. Formatting is kept in pure functions (no Kodi imports) so it
can be tested offline.
"""
import time


# ---------------------------------------------------------------------------
# Pure formatters
# ---------------------------------------------------------------------------

def _count(value):
    try:
        return f'{int(value):,}'
    except (TypeError, ValueError):
        return 'N/A'


def _int(value):
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _duration(minutes):
    days, rest = divmod(int(minutes or 0), 1440)
    hours, mins = divmod(rest, 60)
    return f'{days} days {hours:02d} hours {mins:02d} minutes'


def _date(value):
    return str(value or 'N/A')[:19].replace('T', ' ').replace('Z', '')


def format_trakt(settings, stats=None, counted=None):
    """settings = GET users/settings body; stats = GET users/me/stats body, or None when unavailable
    (a private profile answers HTTP 204 with no body, so the stats rows are simply left out)."""
    user = settings.get('user') or {}
    account = settings.get('account') or {}
    if user.get('vip') and user.get('vip_years'):
        vip = f"Yes ({user['vip_years']} years)"
    else:
        vip = 'Yes' if user.get('vip') else 'No'
    lines = [
        f"Username:  {user.get('username') or 'N/A'}",
        f"Timezone:  {account.get('timezone') or 'N/A'}",
        f"Joined:  {_date(user.get('joined_at'))}",
        f"Private:  {'Yes' if user.get('private') else 'No'}",
        f'VIP:  {vip}',
    ]
    if counted:
        lines += format_trakt_counted(counted)
    elif isinstance(stats, dict) and stats:
        movies = stats.get('movies') or {}
        shows = stats.get('shows') or {}
        episodes = stats.get('episodes') or {}
        lines += [
            f"Ratings given:  {_count((stats.get('ratings') or {}).get('total', 0))}",
            f"Movies:  {_count(movies.get('collected', 0))} collected, {_count(movies.get('watched', 0))} watched "
            f"for {_duration(movies.get('minutes'))}",
            f"Shows:  {_count(shows.get('collected', 0))} collected, {_count(shows.get('watched', 0))} watched",
            f"Episodes:  {_count(episodes.get('watched', 0))} watched for {_duration(episodes.get('minutes'))}",
        ]
    lines.append('Status:  Online')
    return lines


def stats_all_zero(stats):
    """ Trakt can answer users/me/stats with HTTP 200 and every count 0 for an account that has history """
    if not isinstance(stats, dict) or not stats:
        return False
    return not any((
        (stats.get('movies') or {}).get('watched'), (stats.get('movies') or {}).get('collected'),
        (stats.get('shows') or {}).get('watched'), (stats.get('shows') or {}).get('collected'),
        (stats.get('episodes') or {}).get('watched'), (stats.get('ratings') or {}).get('total')))


TRAKT_COUNTS = (    # name, endpoint, one item is enough because the total is in the pagination header
    ('movies_watched', 'sync/watched/movies', True), ('movies_collected', 'sync/collection/movies', True),
    ('shows_watched', 'sync/watched/shows', True), ('shows_collected', 'sync/collection/shows', True),
    ('episode_plays', 'sync/history/episodes', True), ('ratings', 'sync/ratings', False))


def count_trakt(fetch):
    """ fetch(path, **params) -> response or None. Returns {name: count} of what could be counted, {} when everything is 0. """
    counted = {}
    for name, path, one in TRAKT_COUNTS:
        try:
            response = fetch(path, limit=1) if one else fetch(path)
            if response is None or response.status_code != 200:
                continue
            total = _int(response.headers.get('X-Pagination-Item-Count'))
            if total is None and not one:
                total = len(response.json())
        except Exception:
            continue
        if total is not None:
            counted[name] = total
    return counted if any(counted.values()) else {}


def format_trakt_counted(counted):
    def value(name):
        return _count(counted[name]) if name in counted else 'N/A'

    return [
        f"Ratings given:  {value('ratings')}",
        f"Movies:  {value('movies_collected')} collected, {value('movies_watched')} watched",
        f"Shows:  {value('shows_collected')} collected, {value('shows_watched')} watched",
        f"Episode plays:  {value('episode_plays')}",
        'Counted from your lists',
    ]


def format_mdblist(status_code, data, headers, now=None):
    """Quota screen from GET /user. Works from the JSON body, and from the X-RateLimit-* / Retry-After
    headers when the body is unavailable (HTTP 429 on an exhausted daily quota).
    Returns (lines, None) on success or (None, message) when no screen can be built."""
    from datetime import datetime
    now = time.time() if now is None else now
    headers = {str(k).lower(): v for k, v in (headers or {}).items()}
    data = data if isinstance(data, dict) else {}
    throttled = status_code == 429
    if status_code == 401:
        return None, 'MDBList: Token rejected (HTTP 401) - re-authorise MDBList from Settings > Accounts.'
    if not (status_code in range(200, 300) or throttled):
        return None, 'MDBList: Could not retrieve account information.'

    api_requests = _int(data.get('api_requests'))
    api_requests_count = _int(data.get('api_requests_count'))
    limit = _int(data.get('rate_limit'))
    if limit is None:
        limit = api_requests
    if limit is None:
        limit = _int(headers.get('x-ratelimit-limit'))
    remaining = _int(data.get('rate_limit_remaining'))
    if remaining is None and api_requests is not None and api_requests_count is not None:
        remaining = max(api_requests - api_requests_count, 0)
    if remaining is None:
        remaining = _int(headers.get('x-ratelimit-remaining'))
    if remaining is None and throttled:
        remaining = 0
    used = api_requests_count
    if used is None and limit is not None and remaining is not None:
        used = max(limit - remaining, 0)
    reset = _int(data.get('rate_limit_reset'))
    if reset is None:
        reset = _int(headers.get('x-ratelimit-reset'))
    retry_after = _int(headers.get('retry-after'))
    if reset is None and retry_after is not None:
        reset = int(now) + retry_after

    reset_str = 'N/A'
    if reset:
        reset_str = datetime.fromtimestamp(reset).strftime('%Y-%m-%d %H:%M')
        minutes = max(int((reset - now) // 60), 0)
        reset_str += f' (in {minutes // 60}h {minutes % 60:02d}m)' if minutes >= 60 else f' (in {minutes}m)'

    if throttled or remaining == 0:
        state = 'Daily limit reached - sync is paused until the reset'
    elif remaining is None:
        state = 'N/A'
    else:
        state = 'OK'

    return [
        f"Username:  {data.get('username') or 'N/A'}",
        f"Plan:  {data.get('plan') or 'N/A'}",
        f'Status:  {state}',
        f'Daily limit:  {_count(limit)}',
        f'Used today:  {_count(used)}',
        f'Remaining:  {_count(remaining)}',
        f'Resets:  {reset_str}',
    ], None


def format_simkl(data):
    """data = GET users/settings body. Shows name, account id/type, time zone and join date only."""
    user = data.get('user') or {}
    account = data.get('account') or {}
    lines = [f"Username:  {user.get('name') or 'N/A'}"]
    if account.get('id'):
        lines.append(f"Account ID:  {account['id']}")
    if account.get('type'):
        lines.append(f"Account type:  {str(account['type']).capitalize()}")
    if account.get('timezone'):
        lines.append(f"Timezone:  {account['timezone']}")
    if user.get('joined_at'):
        lines.append(f"Joined:  {_date(user['joined_at'])}")
    lines.append('Status:  Online')
    return lines


def format_wetrakr(profile, online=True, paused=''):
    """profile = GET users/{id} body (the public profile). Shows username, user id, plan and join date only."""
    info = profile.get('info') or {}
    lines = [f"Username:  {info.get('username') or 'N/A'}"]
    if profile.get('id'):
        lines.append(f"User ID:  {profile['id']}")
    if profile.get('plan'):
        plan = str(profile['plan'])
        lines.append(f"Plan:  {plan.upper() if len(plan) <= 3 else plan.capitalize()}")
    if profile.get('joined_at'):
        lines.append(f"Joined:  {_date(profile['joined_at'])}")
    if online:
        lines.append('Status:  Online')
    elif paused:
        lines.append(f'Status:  {paused}')
    else:
        lines.append('Status:  Offline (WeTrakr unreachable or the sign-in was rejected)')
    return lines


# ---------------------------------------------------------------------------
# Dialogs (Kodi)
# ---------------------------------------------------------------------------

def _cache_path(service):
    import os
    from tmdbhelper.lib.addon import api_limit
    return os.path.join(api_limit._folder(), f'account_info_{service}.json')    # pylint: disable=protected-access


def _who(token):
    """Who a sign-in belongs to, without keeping it ('' = unknown: nothing is kept or shown for it)."""
    from tmdbhelper.lib.addon import outbox
    return outbox.fingerprint(token)


def _remember(service, lines, who):
    """Keep the rows of an account screen that was read from the service (without its Status row: that is worked out each time), to show
    them while the service is paused or unreachable, for the account that is signed in (a fingerprint of its token, never the token).
    Only the rows the formatters build are ever in it."""
    import json
    if not who:
        return
    try:
        rows = [line for line in lines if not line.startswith('Status:')]
        with open(_cache_path(service), 'w', encoding='utf-8') as handle:
            json.dump({'rows': rows, 'read_at': int(time.time()), 'who': who}, handle)
    except (OSError, TypeError, ValueError):
        pass


def _remembered(service, who):
    """(rows, when) of the last read of the account screen of THIS sign-in, ([], 0) when there is none (another account, or a renewed token)."""
    import json
    if not who:
        return [], 0
    try:
        with open(_cache_path(service), 'r', encoding='utf-8') as handle:
            data = json.load(handle)
        if data.get('who') != who:
            return [], 0
        rows = [r for r in data.get('rows') or [] if isinstance(r, str)]
        return rows, int(data.get('read_at') or 0)
    except (OSError, TypeError, ValueError, AttributeError):
        return [], 0


def _show(title, lines, service='', who=''):
    from xbmcgui import Dialog
    if service and lines and lines[-1] == 'Status:  Online':
        _remember(service, lines, who)
    Dialog().select(title, lines)


def _offline(title, reason, service='', who=''):
    from tmdbhelper.lib.addon import api_limit
    paused = api_limit.paused_text(service) if service else ''
    rows, read_at = _remembered(service, who) if service else ([], 0)
    status = [f'Status:  {paused}' if paused else f'Status:  Offline ({reason})']
    if rows:
        status.append(f"Rows above:  as read {time.strftime('%Y-%m-%d %H:%M', time.localtime(read_at))}")
    _show(title, rows + status)


def trakt_account_info(**kwargs):
    from xbmcgui import Dialog
    from tmdbhelper.lib.addon.logger import kodi_log
    from tmdbhelper.lib.api.trakt.api import TraktAPI

    title = 'TMDb Helper: Trakt Account'
    try:
        api = TraktAPI()  # never opens the login flow without force=True
        if not api.authorization:
            Dialog().ok('TMDb Helper', 'Trakt: Not authorised - authorise from settings.')
            return
        who = _who(api.authorization.get('access_token') if isinstance(api.authorization, dict) else '')
        response = api.get_response('users/settings')
        if response is None:
            return _offline(title, 'no response from Trakt', 'trakt', who)
        if response.status_code != 200:
            return _offline(title, f'HTTP {response.status_code} from Trakt', 'trakt', who)
        try:
            settings = response.json()
        except ValueError:
            settings = None
        if not isinstance(settings, dict) or not isinstance(settings.get('user'), dict):
            return _offline(title, 'unreadable response from Trakt', 'trakt', who)
        stats = None
        stats_response = api.get_response('users/me/stats')
        if stats_response is not None and stats_response.status_code == 200:
            try:
                stats = stats_response.json()
            except ValueError:
                stats = None
        counted = count_trakt(api.get_response) if stats_all_zero(stats) else None
        _show(title, format_trakt(settings, stats, counted), 'trakt', who)
    except Exception as exc:
        kodi_log(f'Trakt account info error: {type(exc).__name__}', 1)
        _offline(title, 'Trakt unreachable', 'trakt', locals().get('who', ''))


def mdblist_account_info(**kwargs):
    import requests
    from xbmcgui import Dialog
    from tmdbhelper.lib.addon.logger import kodi_log
    from tmdbhelper.lib.api.mdblist.api import MDbList

    title = 'TMDb Helper: MDBList Account'
    try:
        api = MDbList()
        token = api.usable_token()
        if not token and not api.api_key:
            Dialog().ok('TMDb Helper', 'MDBList: Not authorised - authorise from settings.')
            return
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
                headers['Authorization'] = f'Bearer {fresh}'
                response = requests.get('https://api.mdblist.com/user', params=params, headers=headers, timeout=10)
        except Exception as exc:
            # type name only - a requests exception's text can carry the full URL, apikey= included
            kodi_log(f'MDBList account info request failed: {type(exc).__name__}', 1)
            Dialog().ok('TMDb Helper', 'MDBList: Could not retrieve account information.')
            return
        try:
            data = response.json()
        except ValueError:
            data = {}
        lines, message = format_mdblist(response.status_code, data, response.headers)
        if lines is None:
            kodi_log(f'MDBList account info: HTTP {response.status_code}', 1)
            Dialog().ok('TMDb Helper', message)
            return
        from tmdbhelper.lib.addon import api_limit
        paused = api_limit.paused_text('mdblist')    # this screen's own request is always sent
        _show(title, lines + [paused] if paused else lines)
    except Exception as exc:
        kodi_log(f'MDBList account info error: {type(exc).__name__}', 1)
        Dialog().ok('TMDb Helper', 'MDBList: Could not retrieve account information.')


def simkl_account_info(**kwargs):
    from xbmcgui import Dialog
    from tmdbhelper.lib.addon.logger import kodi_log
    from tmdbhelper.lib.api.simkl.api import SimklAPI

    title = 'TMDb Helper: Simkl Account'
    try:
        api = SimklAPI()
        if not api.user_token.value:
            Dialog().ok('TMDb Helper', 'Simkl: Not authorised - authorise from settings.')
            return
        who = _who(api.refresh_token or api.user_token.value)   # a V2 login's access token changes at every renewal, its refresh token does not
        data = api.get_account_info()
        if not isinstance(data, dict) or not data:
            return _offline(title, 'no valid response from Simkl', 'simkl', who)
        if not isinstance(data.get('user'), dict) and not isinstance(data.get('account'), dict):
            # e.g. an error body for a rejected token - never present that as an online account
            return _offline(title, 'unexpected response from Simkl - token may be rejected, re-authorise', 'simkl', who)
        _show(title, format_simkl(data), 'simkl', who)
    except Exception as exc:
        kodi_log(f'Simkl account info error: {type(exc).__name__}', 1)
        _offline(title, 'Simkl unreachable', 'simkl', locals().get('who', ''))


def wetrakr_account_info(**kwargs):
    from xbmcgui import Dialog
    from tmdbhelper.lib.addon.logger import kodi_log
    from tmdbhelper.lib.api.wetrakr.api import WeTrakrAPI

    title = 'TMDb Helper: WeTrakr Account'
    try:
        from tmdbhelper.lib.addon import api_limit
        api = WeTrakrAPI()
        if not api.is_authorized:
            Dialog().ok('TMDb Helper', 'WeTrakr: Not authorised - authorise from settings.')
            return
        profile = api.get_profile()
        if not isinstance(profile, dict) or not profile:
            return _offline(title, 'no valid response from WeTrakr', 'wetrakr')
        online = api.get_json('/sync/last_activities') is not None  # the sign-in itself: a user request (refreshed when due)
        _show(title, format_wetrakr(profile, online, '' if online else api_limit.paused_text('wetrakr')))
    except Exception as exc:
        kodi_log(f'WeTrakr account info error: {type(exc).__name__}', 1)
        _offline(title, 'WeTrakr unreachable', 'wetrakr')
