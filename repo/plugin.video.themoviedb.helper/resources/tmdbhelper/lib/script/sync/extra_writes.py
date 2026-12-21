"""One write of a rating, a status (dropped / on hold) or a favorite to one service, for the background sync and for the menu mirrors.

Direct API calls only (no Item* sync class, so nothing echoes back). Every writer answers 'ok', 'skip' (not allowed or not possible
there) or 'fail' (try again later). The rules about what may be written live here, so they exist once. history/remove is never used:
on Simkl it clears every status of a title.
"""
from tmdbhelper.lib.addon.logger import kodi_log

OK, SKIP, FAIL, FULL = 'ok', 'skip', 'fail', 'full'


def parse_key(key):
    """'movie:ID' / 'show:ID' / 'episode:SHOW:S:E' -> (kind, tmdb id, season, episode)"""
    parts = key.split(':')
    if parts[0] == 'episode':
        return 'episode', int(parts[1]), int(parts[2]), int(parts[3])
    return parts[0], int(parts[1]), None, None


def _answered(response):
    """Trakt answers a Response object."""
    code = getattr(response, 'status_code', None)
    if code == 420:
        return FULL
    return OK if code is not None and 200 <= code < 300 else FAIL


def _not_found(response, bucket):
    try:
        value = ((response.json() or {}).get('not_found') or {}).get(bucket)
    except Exception:
        return False
    return bool(value)


def _trakt_body(kind, tmdb, season, episode, extra):
    ids = {'tmdb': tmdb}
    if kind == 'movie':
        return 'movies', {'movies': [{'ids': ids, **extra}]}
    if kind == 'show':
        return 'shows', {'shows': [{'ids': ids, **extra}]}
    return 'episodes', {'shows': [{'ids': ids, 'seasons': [{'number': season, 'episodes': [{'number': episode, **extra}]}]}]}


def _trakt_post(trakt, path, body, bucket):
    response = trakt.post_response(*path, postdata=body)
    result = _answered(response)
    if result == OK and _not_found(response, bucket):
        return SKIP
    return result


# ── ratings ────────────────────────────────────────────────────────────────

def _rating_trakt(api, key, value, at):
    kind, tmdb, season, episode = parse_key(key)
    extra = {}
    if value:
        extra['rating'] = int(value)
        if at:
            extra['rated_at'] = at
    bucket, body = _trakt_body(kind, tmdb, season, episode, extra)
    return _trakt_post(api, ('sync', 'ratings') if value else ('sync', 'ratings', 'remove'), body, bucket)


def _rating_mdblist(api, key, value, at):
    from tmdbhelper.lib.script.sync.cross_sync import _mdb_post
    kind, tmdb, season, episode = parse_key(key)
    rated = {'rating': int(value)} if value else {}
    if kind == 'movie':
        body = {'movies': [{'tmdb': tmdb, **rated}]}
    elif kind == 'show':
        body = {'shows': [{'tmdb': tmdb, **rated}]}
    else:
        body = {'shows': [{'tmdb': tmdb, 'seasons': [{'number': season, 'episodes': [{'number': episode, **rated}]}]}]}
    path = ('sync', 'ratings') if value else ('sync', 'ratings', 'remove')
    return OK if _mdb_post(api, body, *path) is not None else FAIL


def _rating_wetrakr(api, key, value, at):
    from tmdbhelper.lib.script.sync.cross_sync import _wetrakr_rating_payload
    from tmdbhelper.lib.script.sync.wetrakr_sync import read_outcome
    kind, tmdb, season, episode = parse_key(key)
    tmdb_type = 'movie' if kind == 'movie' else 'tv'
    path = '/sync/ratings' if value else '/sync/ratings/remove'
    response = api.user_request('POST', path, body=_wetrakr_rating_payload(tmdb_type, tmdb, season, episode, int(value) if value else None))
    status, _detail = read_outcome(response)
    return FAIL if status == 'failed' else OK


def _rating_simkl(api, key, value, at):
    from tmdbhelper.lib.script.sync.cross_sync import mirror_rating_to_simkl
    kind, tmdb, season, episode = parse_key(key)
    if kind == 'episode':
        return SKIP                                    # Simkl has no episode ratings
    return mirror_rating_to_simkl('movie' if kind == 'movie' else 'tv', tmdb, None, None, int(value or 0)) or SKIP


# ── dropped / on hold ──────────────────────────────────────────────────────

def trakt_has_history(trakt, tmdb):
    syncdata = trakt.trakt_syncdata
    return bool(syncdata.get_value('tv', tmdb, key='watched_episodes') or syncdata.get_value('tv', tmdb, key='last_watched_at'))


def _status_trakt(api, key, value, at, old=None, **_):
    kind, tmdb, _s, _e = parse_key(key)
    if kind != 'show' or (value != 'dropped' and old != 'dropped'):
        return SKIP                                    # Trakt has no hold, and no dropped movies
    body = {'shows': [{'ids': {'tmdb': tmdb}}]}
    if value != 'dropped':
        return _trakt_post(api, ('users', 'hidden', 'dropped', 'remove'), body, 'shows')
    if not trakt_has_history(api, tmdb):
        return SKIP                                    # Trakt only drops a show with watch history
    return _trakt_post(api, ('users', 'hidden', 'dropped'), body, 'shows')


def _status_mdblist(api, key, value, at, old=None, **_):
    from tmdbhelper.lib.script.sync.cross_sync import _mdb_post
    kind, tmdb, _s, _e = parse_key(key)
    if kind != 'show' or (value != 'dropped' and old != 'dropped'):
        return SKIP
    path = ('sync', 'dropped') if value == 'dropped' else ('sync', 'dropped', 'remove')
    response = _mdb_post(api, {'shows': [{'ids': {'tmdb': tmdb}}]}, *path)
    if response is None:
        return FAIL
    return SKIP if _not_found(response, 'shows') else OK


def _status_wetrakr(api, key, value, at, old=None, on_watched=False, **_):
    from tmdbhelper.lib.script.sync.cross_sync import _wetrakr_write
    kind, tmdb, _s, _e = parse_key(key)
    bucket = 'movies' if kind == 'movie' else 'shows'
    if kind == 'movie' and (value == 'hold' or (not value and old == 'hold')):
        return SKIP                                    # WeTrakr refuses hold on a movie
    if value:
        if on_watched and kind == 'show':
            return SKIP                                # a finished show is not moved off the watched list
        path, status = '/sync/tracking', value
    elif old:
        path, status = '/sync/tracking/remove', old
    else:
        return SKIP
    result = _wetrakr_write(api, path, {bucket: [{'ids': {'tmdb': tmdb}, 'status': status}]}, f'{status} {key}')
    return FAIL if result == 'failed' else OK


def _status_simkl(api, key, value, at, old=None, has_episodes=False, pace=None, **_):
    """Dropped / hold only from watching, plantowatch or hold (never from completed: a movie would lose its watched state, and never
    for a title that is on no list). Taking it back only when the title is still on that list and has real episodes: -> watching."""
    from tmdbhelper.lib.script.sync.cross_sync import _simkl_listing, _simkl_list_name, _simkl_post, _build_simkl_payload, _simkl_not_found
    kind, tmdb, _s, _e = parse_key(key)
    tmdb_type = 'movie' if kind == 'movie' else 'tv'
    if kind == 'movie' and (value == 'hold' or (not value and old == 'hold')):
        return SKIP
    simkl_id, listed = _simkl_listing(api, tmdb_type, tmdb)
    if simkl_id is None:
        return FAIL
    listed = _simkl_list_name(listed) if listed else None
    current = 'dropped' if listed == 'notinteresting' else listed
    if value:
        if current == value:
            return OK
        if current not in ('watching', 'plantowatch', 'hold'):
            return SKIP
        targets = ('notinteresting', 'dropped') if value == 'dropped' else ('hold',)
    else:
        if current != old or kind == 'movie' or not has_episodes:
            return SKIP
        targets = ('watching',)
    if pace:
        pace()
    for to in targets:
        response = _simkl_post(api, _build_simkl_payload(tmdb_type, tmdb, None, to=to), 'sync', 'add-to-list')
        if response is not None and not _simkl_not_found(response):
            return OK
    return FAIL


# ── favorites ──────────────────────────────────────────────────────────────

def _favorite_trakt(api, key, value, at):
    kind, tmdb, _s, _e = parse_key(key)
    bucket, body = _trakt_body(kind, tmdb, None, None, {})
    return _trakt_post(api, ('sync', 'favorites') if value else ('sync', 'favorites', 'remove'), body, bucket)


def _favorite_wetrakr(api, key, value, at):
    from tmdbhelper.lib.script.sync.cross_sync import _wetrakr_write
    kind, tmdb, _s, _e = parse_key(key)
    bucket = 'movies' if kind == 'movie' else 'shows'
    path = '/sync/favorites' if value else '/sync/favorites/remove'
    result = _wetrakr_write(api, path, {bucket: [{'ids': {'tmdb': tmdb}}]}, f'favorite {key}')
    return FAIL if result == 'failed' else OK


# ── custom lists (items of an existing list only; a list is never created, renamed or deleted) ─

def _list_trakt(api, key, value, at, list_id=None, **_):
    kind, tmdb, _s, _e = parse_key(key)
    bucket, body = _trakt_body(kind, tmdb, None, None, {})
    path = ('users', 'me', 'lists', str(list_id), 'items') + (() if value else ('remove',))
    return _trakt_post(api, path, body, bucket)


def _list_mdblist(api, key, value, at, list_id=None, **_):
    kind, tmdb, _s, _e = parse_key(key)
    response = api.modify_static_list(list_id, kind, tmdb, action='add' if value else 'remove')
    return FAIL if response is None else OK


def _list_wetrakr(api, key, value, at, list_id=None, **_):
    from tmdbhelper.lib.script.sync.cross_sync import _wetrakr_write
    kind, tmdb, _s, _e = parse_key(key)
    bucket = 'movies' if kind == 'movie' else 'shows'
    path = f'/sync/lists/{list_id}/items' + ('' if value else '/remove')
    result = _wetrakr_write(api, path, {bucket: [{'ids': {'tmdb': tmdb}}]}, f'list item {key}')
    return FAIL if result == 'failed' else OK


_WRITERS = {
    'list': {'trakt': _list_trakt, 'mdblist': _list_mdblist, 'wetrakr': _list_wetrakr},
    'ratings': {'trakt': _rating_trakt, 'mdblist': _rating_mdblist, 'simkl': _rating_simkl, 'wetrakr': _rating_wetrakr},
    'status': {'trakt': _status_trakt, 'mdblist': _status_mdblist, 'simkl': _status_simkl, 'wetrakr': _status_wetrakr},
    'favorites': {'trakt': _favorite_trakt, 'wetrakr': _favorite_wetrakr},
}


def write(domain, service, api, key, value, at='', **context):
    """value None removes. Never raises."""
    writer = _WRITERS.get(domain, {}).get(service)
    if not writer:
        return SKIP
    try:
        return writer(api, key, value, at, **context)
    except Exception as exc:
        kodi_log(f'BridgeSync ({domain}): {service} write for {key} failed - {type(exc).__name__}', 2)
        return FAIL
