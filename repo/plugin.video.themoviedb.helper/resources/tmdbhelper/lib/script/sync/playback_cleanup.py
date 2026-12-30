"""Finds finished titles left in MDBList's In Progress. Same file in Seren and TMDb Helper. No Kodi imports.
find(fetch): fetch(*path, **query) returns MDBList's parsed JSON, or None when the request fails."""
import calendar
import re

WINDOW = 6 * 3600   # a resume point saved this soon after the watched mark, and this far in, belongs to that play
HIGH = 70.0
LIMIT = 1000
MAX_PAGES = 50
_STAMP = re.compile(r'^(\d{4})-(\d\d)-(\d\d)[T ](\d\d):(\d\d):(\d\d)(?:\.\d+)?(?:Z|\+00:?00)?$')


def _seconds(value):
    match = _STAMP.match(value) if isinstance(value, str) else None
    return calendar.timegm(tuple(int(part) for part in match.groups())) if match else None


def is_finished(watched, paused, progress):
    """watched / paused: UTC seconds (None = unknown: kept)."""
    if watched is None or paused is None:
        return False
    return watched >= paused or (paused - watched <= WINDOW and progress >= HIGH)


def _key(row):
    """('movie', tmdb) / ('episode', show tmdb, season, number) of a playback or watched row, or None."""
    try:
        if isinstance(row.get('movie'), dict):
            return ('movie', int(row['movie']['ids']['tmdb']))
        episode = row['episode']
        show = row.get('show') or episode['show']
        return ('episode', int(show['ids']['tmdb']), int(episode['season']), int(episode['number']))
    except (KeyError, TypeError, ValueError, AttributeError):
        return None


def _title(row, key):
    if key[0] == 'movie':
        return str(row['movie'].get('title') or f'TMDb {key[1]}')
    show = row.get('show') or row['episode'].get('show') or {}
    return f'{show.get("title") or f"TMDb {key[1]}"} - S{key[2]:02d}E{key[3]:02d}'


def watched_times(fetch):
    """{key: newest watched time}, or None unless every page was read."""
    newest, cursor = {}, None
    for _ in range(MAX_PAGES):
        query = {'limit': LIMIT}
        if cursor:
            query['cursor'] = cursor
        page = fetch('sync', 'watched', **query)
        pagination = page.get('pagination') if isinstance(page, dict) else None
        if not isinstance(pagination, dict) or 'has_more' not in pagination:
            return None
        for name in ('movies', 'episodes'):     # whole-season and whole-show marks are left out on purpose
            for row in page.get(name) or []:
                key = _key(row)
                at = _seconds(row.get('last_watched_at')) if key else None
                if at is not None:
                    newest[key] = max(at, newest.get(key, at))
        cursor = pagination.get('next_cursor')
        if not cursor:
            return None if pagination.get('has_more') else newest
    return None


def find(fetch):
    """[{'id', 'key', 'title', 'progress', 'shared'}] of the finished resume points, or None if a read failed.
    shared: another resume point of the same title is being kept."""
    playback = fetch('sync', 'playback')
    if not isinstance(playback, list):
        return None
    watched = watched_times(fetch)
    if watched is None:
        return None
    finished, kept = [], set()
    for row in playback:
        key = _key(row) if isinstance(row, dict) else None
        if key is None:
            continue
        try:
            progress = float(row.get('progress'))
        except (TypeError, ValueError):
            progress = None
        if row.get('id') is not None and progress is not None and \
                is_finished(watched.get(key), _seconds(row.get('paused_at')), progress):
            finished.append({'id': row['id'], 'key': key, 'title': _title(row, key), 'progress': progress,
                             'paused_at': row.get('paused_at')})
        else:
            kept.add(key)
    for item in finished:
        item['shared'] = item['key'] in kept
    return finished


def preticked(items):
    """Indexes ticked to start with: far in (or under 1%). One watched after an early pause may be a rewatch."""
    return [index for index, item in enumerate(items) if item['progress'] >= HIGH or item['progress'] < 1]


def unchanged(fetch, items):
    """The items MDBList still holds exactly as listed (asked for again just before removing), or None."""
    playback = fetch('sync', 'playback')
    if not isinstance(playback, list):
        return None
    now = {row.get('id'): row.get('paused_at') for row in playback if isinstance(row, dict)}
    return [item for item in items if item['id'] in now and now[item['id']] == item['paused_at']]
