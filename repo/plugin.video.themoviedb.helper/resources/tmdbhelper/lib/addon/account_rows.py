"""The rows of the Account Info windows (Trakt, MDBList, Simkl, WeTrakr): one order and wording for all four. No Kodi imports.
The same file is in TMDb Helper (lib/addon) and Seren (modules): change both. A value a service does not give leaves its row out."""
import calendar
import json
import re
import time

LAYOUT = 2      # of the remembered file; older files hold finished rows in another layout and are ignored
ROWS = (        # label None: the value is a list of finished rows
    ('username', 'Username'), ('status', 'Status'), ('plan', 'Plan'), ('joined', 'Joined'), ('timezone', 'Timezone'),
    ('private', 'Private profile'), ('account_id', 'Account ID'), ('usage', None), ('login', 'Login valid until'),
    ('movies', 'Movies watched'), ('shows', 'Shows watched'), ('episodes', 'Episodes watched'), ('ratings', 'Ratings given'),
    ('collected', 'Collected'))
NOT_KEPT = ('status', 'usage', 'login')     # worked out each time


def row(label, value):
    return f'[B]{label}:[/B] {value}'


def rows(values):
    items = []
    for key, label in ROWS:
        value = values.get(key)
        if value in (None, '', []):
            continue
        items += value if label is None else [row(label, value)]
    return items


def number(value):
    try:
        return int(float(value))
    except (TypeError, ValueError, OverflowError):
        return None


def part(data, key):
    value = data.get(key) if isinstance(data, dict) else None
    return value if isinstance(value, dict) else {}


def total(values):
    values = [n for n in map(number, values) if n is not None]
    return sum(values) if values else None


def count(value, minutes=None):
    """'3,647 (70d 4h)', '' when the service gave no number"""
    value, minutes = number(value), number(minutes)
    if value is None:
        return ''
    if not minutes or minutes < 0:
        return f'{value:,}'
    spent = f'{minutes // 1440}d {minutes % 1440 // 60}h' if minutes >= 1440 else f'{minutes // 60}h {minutes % 60:02d}m'
    return f'{value:,} ({spent})'


def plan_name(name):
    name = str(name or '')
    return name.upper() if name.lower() == 'vip' else name[:1].upper() + name[1:]


def joined(stamp):
    """Local date of a service's UTC time stamp"""
    found = re.match(r'(\d{4})-(\d\d)-(\d\d)[T ](\d\d):(\d\d):(\d\d)', str(stamp or ''))
    if not found:
        return str(stamp or '')[:10]
    try:
        return time.strftime('%Y-%m-%d', time.localtime(calendar.timegm(tuple(int(n) for n in found.groups()))))
    except (ValueError, OverflowError, OSError):
        return str(stamp)[:10]


def login(epoch):
    epoch = number(epoch)
    try:
        return time.strftime('%Y-%m-%d %H:%M', time.localtime(epoch)) if epoch and epoch > 0 else ''
    except (ValueError, OverflowError, OSError):
        return ''


def usage_rows(limit, remaining, used=None, note=''):
    """The 'Requests used today' row, [] when the service gave no usable numbers"""
    limit, remaining, used = number(limit), number(remaining), number(used)
    if used is None and limit is not None and remaining is not None:
        used = max(limit - remaining, 0)
    if not limit or used is None:
        return []
    return [row('Requests used today', f'{used:,} of {limit:,}' + (f' ({note})' if note else ''))]


def reset_row(epoch, now=None):
    """The local time at which the daily limit starts again, [] when unknown or not within the next two days"""
    epoch, now = number(epoch), time.time() if now is None else now
    if not epoch or not 0 < epoch - now <= 172800:
        return []
    minutes = int((epoch - now) // 60)
    left = f'{minutes // 60}h {minutes % 60:02d}m' if minutes >= 60 else f'{minutes}m'
    return [row('Daily limit resets', f"{time.strftime('%Y-%m-%d %H:%M', time.localtime(epoch + 30))} (in {left})")]


def pair(movies, shows):
    movies, shows = number(movies), number(shows)
    return '' if None in (movies, shows) else f'{movies:,} movies, {shows:,} shows'


# -- Trakt ----------------------------------------------------------------------------------------------------------------

def trakt_all_zero(stats):
    """Trakt can answer users/me/stats with only zeros for an account that has a full history"""
    return bool(stats) and not any(part(stats, key).get('watched') for key in ('movies', 'shows', 'episodes'))


def trakt_from_lists(read):
    """The same numbers from the lists (no watch time). read(path, **params) -> (HTTP status or None, response or None).
    A list that is not read leaves its number out; no answer or HTTP 429 ends the reading."""
    stopped = []

    def get(path, **params):
        if stopped:
            return None
        status, response = read(path, **params)
        if status in (None, 429):
            stopped.append(True)
        return response if status == 200 else None

    def size(path, **params):
        response = get(path, limit=1, **params)
        return None if response is None else number(response.headers.get('X-Pagination-Item-Count'))

    def episodes(shows):
        # Trakt has no episode count: the watched shows come 100 to a page with their seasons
        found, page, pages = 0, 1, 1
        while page <= pages:
            response = get('sync/watched/shows', extended='progress', limit=100, page=page)
            if response is None:
                return None
            pages = number(response.headers.get('X-Pagination-Page-Count')) or 1
            if pages > 50:
                return None
            found += sum(len(season.get('episodes') or []) for show in response.json() for season in show.get('seasons') or [])
            page += 1
        return None if shows and not found else found

    movies, shows = size('sync/watched/movies'), size('sync/watched/shows', extended='noseasons')
    result = {
        'movies': {'watched': movies, 'collected': size('sync/collection/movies')},
        'shows': {'watched': shows, 'collected': size('sync/collection/shows')},
        'ratings': {'total': size('sync/ratings')},
        'episodes': {}}
    try:
        result['episodes'] = {'watched': 0 if shows == 0 else episodes(shows)}
    except (AttributeError, TypeError, ValueError):
        pass
    return result


def trakt_values(settings, stats):
    user, movies, shows = part(settings, 'user'), part(stats, 'movies'), part(stats, 'shows')
    episodes, years, plan = part(stats, 'episodes'), number(user.get('vip_years')), 'Free'
    if user.get('vip'):
        plan = f"VIP ({years} year{'' if years == 1 else 's'})" if years else 'VIP'
    return {
        'username': user.get('username'), 'plan': plan, 'joined': joined(user.get('joined_at')),
        'timezone': part(settings, 'account').get('timezone'), 'private': 'Yes' if user.get('private') else 'No',
        'movies': count(movies.get('watched'), movies.get('minutes')), 'shows': count(shows.get('watched')),
        'episodes': count(episodes.get('watched'), episodes.get('minutes')), 'ratings': count(part(stats, 'ratings').get('total')),
        'collected': pair(movies.get('collected'), shows.get('collected'))}


# -- MDBList --------------------------------------------------------------------------------------------------------------

def mdblist_values(status, data, headers, stats, now=None):
    """(values, spent) from GET /user (a 200, or a 429 whose headers still hold the numbers) and GET /user/stats ({} when not read)"""
    headers = {str(k).lower(): v for k, v in (headers or {}).items()}
    data = data if isinstance(data, dict) else {}
    throttled = status == 429
    api_requests, used = number(data.get('api_requests')), number(data.get('api_requests_count'))
    limit = number(data.get('rate_limit'))
    if limit is None:
        limit = api_requests
    if limit is None:
        limit = number(headers.get('x-ratelimit-limit'))
    remaining = number(data.get('rate_limit_remaining'))
    if remaining is None and api_requests is not None and used is not None:
        remaining = max(api_requests - used, 0)
    if remaining is None:
        remaining = number(headers.get('x-ratelimit-remaining'))
    if remaining is None and throttled:
        remaining = 0
    usage = usage_rows(limit, remaining, used)
    if usage:
        reset = number(data.get('rate_limit_reset'))
        if reset is None:
            reset = number(headers.get('x-ratelimit-reset'))
        retry_after = number(headers.get('retry-after'))
        if reset is None and retry_after is not None:
            reset = int(time.time() if now is None else now) + retry_after
        usage += reset_row(reset, now)
    plan = plan_name(data.get('plan'))
    if data.get('is_supporter'):
        if not plan:
            plan = 'Supporter'
        elif 'supporter' not in plan.lower():
            plan += ' (supporter)'
    movies, shows, episodes = [part(part(stats, 'stats'), key) for key in ('movies', 'shows', 'episodes')]

    def minutes(group):
        hours = group.get('runtime_hours')
        return hours * 60 if isinstance(hours, (int, float)) else None

    values = {
        'username': data.get('username'), 'plan': plan, 'joined': joined(data.get('date_joined')), 'usage': usage,
        'movies': count(movies.get('all_time'), minutes(movies)), 'shows': count(shows.get('watched')),
        'episodes': count(episodes.get('all_time'), minutes(episodes)),
        'ratings': count(total(group.get('rated') for group in (movies, shows, episodes)))}
    return values, throttled or remaining == 0


# -- Simkl ----------------------------------------------------------------------------------------------------------------

def simkl_usage(*headers):
    """The day's requests from the last reply that names them. Simkl's limit starts again at midnight US Eastern time (its docs)."""
    for one in reversed(headers):
        if one is None:
            continue
        found = usage_rows(one.get('X-RateLimit-Limit'), one.get('X-RateLimit-Remaining'))
        if found:
            return found + [row('Daily limit resets', 'midnight US Eastern time')]
    return []


def simkl_values(data, stats):
    """From GET/POST users/settings and users/{id}/stats ({} when not read). Shows = started shows, TV and anime; dropped ones are left out."""
    user, account = part(data, 'user'), part(data, 'account')
    movies, groups = part(stats, 'movies'), [part(stats, 'tv'), part(stats, 'anime')]
    statuses = ('completed', 'watching', 'hold', 'dropped', 'plantowatch')
    minutes = total(group.get('total_mins') for group in groups)
    return {
        'username': user.get('name'), 'plan': plan_name(account.get('type')), 'joined': joined(user.get('joined_at')),
        'timezone': account.get('timezone'), 'account_id': str(account.get('id') or ''),
        'movies': count(part(movies, 'completed').get('count'), movies.get('total_mins')),
        'shows': count(total(part(group, status).get('count') for group in groups for status in ('completed', 'watching', 'hold'))),
        'episodes': count(total(part(group, status).get('watched_episodes_count') for group in groups for status in statuses), minutes)}


# -- WeTrakr --------------------------------------------------------------------------------------------------------------

def wetrakr_usage(headers, now=None):
    """The day's requests from a reply's headers. Of the two personal limits the one with fewer requests left is shown."""
    headers = headers or {}
    now = time.time() if now is None else now
    own = []
    for prefix, note in (('X-Quota', 'your account limit'), ('X-App-User-Quota', 'your limit for this app')):
        left, limit = number(headers.get(prefix + '-Remaining')), number(headers.get(prefix + '-Limit'))
        if limit and left is not None:
            own.append((left, limit, note))
    found = []
    if own:
        left, limit, note = min(own)
        found += usage_rows(limit, left, note=note)
    left, limit = number(headers.get('X-App-Quota-Remaining')), number(headers.get('X-App-Quota-Limit'))
    if limit and left is not None:
        found.append(row('Shared app limit', f'{max(limit - left, 0):,} of {limit:,} used today (all users)'))
    seconds = number(headers.get('X-Quota-Reset'))
    if found and seconds:
        found += reset_row(now + seconds, now)
    return found


def wetrakr_read(api):
    """(HTTP status or None, values). Up to five requests; no answer or HTTP 429 ends the reading.
    A reply here can hold the e-mail address: nothing of it is logged or kept."""
    first = api.user_request('GET', '/sync/last_activities')
    status = getattr(first, 'status_code', None)
    if status != 200:
        return status, {}
    user_id = api._user_id(api.access_token)  # pylint: disable=protected-access
    paths = ['/account/settings', '/account/stats/watched-time']
    if user_id:
        paths += [f'/users/{user_id}/tracking/watched/counters', f'/users/{user_id}/library/counters']
    replies = []
    for path in paths:
        reply = api.user_request('GET', path)
        code = getattr(reply, 'status_code', None)
        if code in (None, 429):
            break
        data = api._json(reply) if code == 200 else {}  # pylint: disable=protected-access
        data = data if isinstance(data, dict) else {}
        replies.append(part(data, 'data') or data)
    complete = len(replies) == len(paths)
    settings, watched, counters, library = replies + [{}] * (4 - len(replies))
    name = part(settings, 'info').get('username')
    if not name and complete:
        name = part(api.get_profile() or {}, 'info').get('username')
    stats = part(settings, 'stats')
    started = [number(n) for n in (counters.get('shows'), stats.get('watching'), stats.get('waiting'))]     # watched + watching + waiting
    return status, {
        'username': name, 'plan': plan_name(settings.get('plan')), 'joined': joined(settings.get('joined_at')),
        'timezone': part(settings, 'location').get('timezone'),
        'private': {'public': 'No', 'private': 'Yes', 'friends': 'Friends only'}.get(str(part(settings, 'privacy').get('profile')), ''),
        'account_id': str(user_id or ''),
        'usage': wetrakr_usage(getattr(first, 'headers', None)),
        'movies': count(counters.get('movies'), watched.get('movies_minutes')),
        'shows': count(None if None in started else sum(started)),
        'episodes': count(counters.get('episodes'), watched.get('shows_minutes')),
        'ratings': count(stats.get('ratings')),
        'collected': pair(library.get('movies'), library.get('shows'))}


# -- the rows of the last read, shown while a service is paused or unreachable ---------------------------------------------

def remember(path, values, who):
    """who = a fingerprint of the signed-in token (never the token); '' = unknown, nothing is kept"""
    if not who:
        return
    kept = {k: f'{v}' for k, v in values.items() if v not in (None, '', []) and k not in NOT_KEPT}
    last, read_at = remembered(path, who)
    if not read_at or all(key in kept for key in last):
        read_at = int(time.time())  # while a value of an older read is left, the older time stays: it is the oldest row's
    kept = {**last, **kept}     # a detail not read this time keeps its last value
    try:
        with open(path, 'w', encoding='utf-8') as handle:
            json.dump({'layout': LAYOUT, 'values': kept, 'read_at': read_at, 'who': who}, handle)
    except (OSError, TypeError, ValueError):
        pass


def remembered(path, who):
    """(values, when) of the last read for this sign-in, ({}, 0) when there is none"""
    try:
        with open(path, 'r', encoding='utf-8') as handle:
            data = json.load(handle)
        if not who or data.get('who') != who or data.get('layout') != LAYOUT:
            return {}, 0
        return dict(part(data, 'values')), int(data.get('read_at') or 0)
    except (OSError, TypeError, ValueError, AttributeError):
        return {}, 0


def offline_rows(path, who, status, username='', login_until=''):
    values, read_at = remembered(path, who)
    items = rows({**values, 'username': values.get('username') or username, 'status': status, 'login': login_until})
    if values:
        items.append(row('Other rows', f"as read {time.strftime('%Y-%m-%d %H:%M', time.localtime(read_at))}"))
    return items
