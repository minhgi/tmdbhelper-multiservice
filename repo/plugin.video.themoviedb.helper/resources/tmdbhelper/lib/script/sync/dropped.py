from tmdbhelper.lib.addon.plugin import get_localized, executebuiltin, PLUGINPATH, ADDONPATH, get_setting
from tmdbhelper.lib.addon.dialog import BusyDialog
from tmdbhelper.lib.script.sync.item import ItemSync
from xbmcgui import Dialog

""" Dropped shows (Seren backport items N4 / C1).

Trakt:   POST /users/hidden/dropped (drop) and /users/hidden/dropped/remove (restore); list GET /users/hidden/dropped?type=show.
MDBList: POST /sync/dropped (drop) and /sync/dropped/remove; list GET /sync/dropped (any known show can be dropped; not_found = unknown id).
The title menu offers Drop or Remove from dropped from the local copy; restoring several at once is done from the Dropped Shows list.
Simkl:   restoring several at once only (the title menu has the single 'Remove from dropped'). Simkl has no call that only clears a status:
         a show with any watch history or rating goes to Watching (add-to-list); only a show with neither leaves Simkl (history/remove).
The bulk pickers always read the server live (never a cached list).
"""

PAGE_LIMIT = 1000
MAX_PAGES = 50

# Header items shown at the top of a list: (info route, label string, icon)
HEADER_TRAKT_RESTORE = ('trakt_dropped_restore', 32575, 'trakt/watchlist.png')
HEADER_TRAKT_DROP = ('trakt_watchlist_drop', 32576, 'trakt/watchlist.png')
HEADER_MDBLIST_RESTORE = ('mdblist_dropped_restore', 32575, 'mdblist/dropped.png')
HEADER_SIMKL_RESTORE = ('simkl_dropped_restore', 32575, 'simkl/dropped.png')
HEADER_WETRAKR_DROPPED_RESTORE = ('wetrakr_dropped_restore', 32575, 'wetrakr/dropped.png')
HEADER_WETRAKR_HOLD_RESTORE = ('wetrakr_hold_restore', 32830, 'wetrakr/onhold.png')
HEADER_WETRAKR_DROPPED_MOVIES_RESTORE = ('wetrakr_dropped_movies_restore', 32844, 'wetrakr/dropped.png')


def count_of(value):
    """MDBList/Trakt report not_found / updated either as a number or as an itemized list: both mean "how many"."""
    if isinstance(value, bool):
        return 0
    if isinstance(value, (int, float)):
        return int(value)
    if isinstance(value, (list, dict)):
        return len(value)
    return 0


def get_header_item(header):
    """List item for a header action (an info route handled by items/router.py, not a folder)."""
    info, localized, icon = header
    return {
        'label': get_localized(localized),
        'path': PLUGINPATH,
        'params': {'info': info},
        'is_folder': False,
        'infoproperties': {'specialsort': 'top'},
        'art': {
            'landscape': f'{ADDONPATH}/fanart.jpg',
            'icon': f'{ADDONPATH}/resources/icons/{icon}'}}


def with_header(items, header, is_widget, page):
    """Put the header action first on page 1 of a normal (non-widget) listing. The setting dropped_restore_header hides every one of them (7.5.121, issue #15)."""
    if not items or is_widget or not get_setting('dropped_restore_header'):
        return items
    try:
        if int(page or 1) != 1:
            return items
    except (TypeError, ValueError):
        return items
    return [get_header_item(header)] + list(items)


def refresh_containers():
    from tmdbhelper.lib.script.method.kodi_utils import reload_widgets
    executebuiltin('Container.Refresh')
    reload_widgets(shows=(), titles=())  # no episode list shows list names; dropped / hold marks are not drawn in one


def resync_hidden(api):
    """Refresh the local hidden-shows data (it feeds In Progress / Next Up etc.). Trakt does not move the hidden_at activity stamp for a
    drop or restore, so it has to be forced after one of our own changes (changes made elsewhere show up on the next hidden_at change or
    via Refresh Trakt Sync > Hidden)."""
    try:
        from tmdbhelper.lib.api.trakt.sync.datasync import SyncData
        SyncData(api).sync('show', ('hidden_at', ), forced=True)
    except Exception as exc:
        from tmdbhelper.lib.addon.logger import kodi_log
        kodi_log(f'Dropped shows: hidden resync failed - {exc}', 1)


def label_of(show):
    title = show.get('title') or ''
    year = show.get('year')
    return f'{title} ({year})' if year else title


# ---------------------------------------------------------------- Trakt

def trakt_authorized(api):
    if api.authorization:
        return True
    Dialog().ok('Trakt', get_localized(32586))
    return False


def trakt_get_pages(api, *path, **params):
    """Every entry of a paged Trakt list endpoint, or None when any page failed (a failed read is never an empty list)."""
    entries = []
    for page in range(1, MAX_PAGES + 1):
        response = api.get_response(*path, page=page, limit=PAGE_LIMIT, **params)
        if response is None:
            return None
        try:
            data = response.json()
        except (ValueError, AttributeError):
            return None
        if not isinstance(data, list):
            return None
        entries += data
        try:
            pages = int(response.headers.get('x-pagination-page-count') or 1)
        except (TypeError, ValueError, AttributeError):
            pages = 1
        if page >= pages:
            return entries
    return None


def trakt_show_choices(entries):
    """[(trakt id, label)] from entries shaped {"show": {"title", "year", "ids": {"trakt"}}}"""
    choices = []
    for entry in entries:
        show = (entry or {}).get('show') or {}
        trakt_id = (show.get('ids') or {}).get('trakt')
        if trakt_id:
            choices.append((trakt_id, label_of(show)))
    return choices


def trakt_post_shows(api, path, trakt_ids):
    """POST {"shows": [{"ids": {"trakt": id}}]} and report success (2xx and nothing in not_found)."""
    with BusyDialog():
        response = api.post_response(*path, postdata={'shows': [{'ids': {'trakt': i}} for i in trakt_ids]})
    if response is None or response.status_code not in (200, 201, 204):
        return False
    try:
        not_found = (response.json() or {}).get('not_found') or {}
    except (ValueError, AttributeError):
        return True
    return count_of(not_found.get('shows')) == 0


def pick_and_post(api, choices, heading, path, done_string):
    picked = Dialog().multiselect(get_localized(heading), [c[1] for c in choices])
    if not picked:
        return
    ids = [choices[i][0] for i in picked]
    if not trakt_post_shows(api, path, ids):
        Dialog().ok('Trakt', get_localized(32585))
        return
    Dialog().notification('TMDbHelper', get_localized(done_string).format(len(ids)))
    with BusyDialog():
        resync_hidden(api)
    refresh_containers()


def trakt_restore_dropped():
    from tmdbhelper.lib.api.trakt.api import TraktAPI
    api = TraktAPI()
    if not trakt_authorized(api):
        return
    with BusyDialog():
        entries = trakt_get_pages(api, 'users', 'hidden', 'dropped', type='show')
    if entries is None:
        Dialog().ok('Trakt', get_localized(32585))
        return
    choices = trakt_show_choices(entries)
    if not choices:
        Dialog().ok('Trakt', get_localized(32581))
        return
    pick_and_post(api, choices, 32575, ('users', 'hidden', 'dropped', 'remove'), 32583)


def trakt_drop_from_watchlist():
    from tmdbhelper.lib.api.trakt.api import TraktAPI
    api = TraktAPI()
    if not trakt_authorized(api):
        return
    with BusyDialog():
        entries = trakt_get_pages(api, 'users', 'me', 'watchlist', 'shows')
    if entries is None:
        Dialog().ok('Trakt', get_localized(32585))
        return
    choices = trakt_show_choices(entries)
    # a drop does not take the show off the watchlist, so leave out what is already dropped (if that read fails the list is just unfiltered)
    with BusyDialog():
        dropped = trakt_get_pages(api, 'users', 'hidden', 'dropped', type='show')
    already = {c[0] for c in trakt_show_choices(dropped or [])}
    choices = [c for c in choices if c[0] not in already]
    if not choices:
        Dialog().ok('Trakt', get_localized(32582))
        return
    pick_and_post(api, choices, 32576, ('users', 'hidden', 'dropped'), 32584)


class ItemTraktDrop(ItemSync):
    """Drop a show on Trakt, or remove it from dropped. Show level only; the local copy says which one applies.
    Drop is offered only for a show with watch history: Trakt accepts a drop of an unwatched show but never lists it (live-probed 2026-12-02),
    so it could not be taken off again."""
    preconfigured = True

    def get_self(self):
        if not super().get_self():
            return None
        if self.trakt_type != 'show':
            return None
        if not self.remove and not self.is_watched_show:
            return None
        return self

    def local_value(self, key):
        return self.trakt_syncdata.get_value('tv', self.tmdb_id, key=key)

    def get_remove(self):
        return bool(self.local_value('dropped_at'))

    @property
    def is_watched_show(self):
        return bool(self.local_value('watched_episodes') or self.local_value('last_watched_at'))

    def get_name(self):
        return get_localized(32561 if self.remove else 32577)  # "Remove from dropped" / "Drop show"

    def get_post_response_args(self):
        if self.remove:
            return ('users', 'hidden', 'dropped', 'remove')
        return ('users', 'hidden', 'dropped')

    def write_local(self):
        """ The copy follows our own change at once (the read that follows can still hold a cached list) """
        cache = self.trakt_syncdata.cache
        item_id = self.trakt_syncdata.get_name('tv', self.tmdb_id)
        cache.execute_sql(cache.statement_insert_or_ignore('simplecache', ('id',)), (item_id,))
        if self.remove:   # hidden_at is left to the read just made: the show can also be hidden from progress or the calendar
            cache.execute_sql('UPDATE simplecache SET dropped_at=NULL WHERE id=?', (item_id,))
            return
        cache.execute_sql("UPDATE simplecache SET dropped_at='1', hidden_at='1', item_type='show', tmdb_type='tv', tmdb_id=? WHERE id=?",
                          (int(self.tmdb_id), item_id))

    def get_post_response_data(self):
        return {'shows': [{'ids': {'tmdb': int(self.tmdb_id)}}]}

    def get_is_successful_sync(self):
        if not super().get_is_successful_sync():
            return False
        try:
            not_found = (self.sync_response.json() or {}).get('not_found') or {}
        except (ValueError, AttributeError):
            return True
        return count_of(not_found.get('shows')) == 0

    def get_dialog_message(self):
        if self.sync_response is not None and self.sync_response.status_code in (200, 201, 204) and not self.is_successful_sync:
            return f'{get_localized(32296)}\n{get_localized(32580)}'.format(self.dialog_header, self.tmdb_type, 'TMDb', self.item_id)
        return super().get_dialog_message()

    def sync(self):
        _ = self.remove  # which way this run goes, decided before the copy is read again
        if self.is_successful_sync:
            with BusyDialog():
                resync_hidden(self.trakt_api)
                self.write_local()
        self.display_dialog()
        self.refresh_containers()


# ---------------------------------------------------------------- MDBList

def mdblist_get_dropped(mdblist_api):
    """Every dropped show as [(tmdb id, label)], or None when any page failed. Pages by has_more, advancing by items actually served."""
    from tmdbhelper.lib.api.mdblist.lists import _get_user_endpoint
    choices = []
    offset = 0
    for _ in range(MAX_PAGES):
        page = _get_user_endpoint(mdblist_api, 'sync', 'dropped', offset=offset, limit=5000)
        if not isinstance(page, dict):
            return None
        served = 0
        for entry in page.get('shows') or []:
            served += 1
            show = (entry or {}).get('show') or {}
            tmdb_id = (show.get('ids') or {}).get('tmdb')
            if tmdb_id:
                choices.append((tmdb_id, label_of(show)))
        if not (page.get('pagination') or {}).get('has_more'):
            return choices
        if not served:
            return None
        offset += served
    return None


def mdblist_restore_dropped():
    from tmdbhelper.lib.api.mdblist.api import MDbList
    api = MDbList()
    if not (api.user_token.value or api.api_key):
        Dialog().ok('MDBList', get_localized(32586))
        return
    with BusyDialog():
        choices = mdblist_get_dropped(api)
    if choices is None:
        Dialog().ok('MDBList', get_localized(32585))
        return
    if not choices:
        Dialog().ok('MDBList', get_localized(32581))
        return
    picked = Dialog().multiselect(get_localized(32575), [c[1] for c in choices])
    if not picked:
        return
    ids = [choices[i][0] for i in picked]
    with BusyDialog():
        response = api.get_api_request(
            api.get_request_url('sync', 'dropped', 'remove'),
            postdata={'shows': [{'ids': {'tmdb': int(i)}} for i in ids]},
            method='json', headers=api.auth_headers)
    if response is None:
        Dialog().ok('MDBList', get_localized(32585))
        return
    try:
        api.mdblist_syncdata.reset_lastactivities()
        api.mdblist_syncdata.sync('show', ('dropped_at',), forced=True)
    except Exception as exc:
        from tmdbhelper.lib.addon.logger import kodi_log
        kodi_log(f'MDBList: dropped copy not read again - {type(exc).__name__}', 1)
    Dialog().notification('TMDbHelper', get_localized(32583).format(len(ids)))
    refresh_containers()


# ---------------------------------------------------------------- WeTrakr (7.5.28)

def wetrakr_choices(rows, kind='show'):
    """[(tmdb id, label)] from the compact rows of a WeTrakr status list (ids.tmdb, tracked_at), newest first. The compact rows carry no title, so
    the label comes from the TMDb details (cached); a title whose details cannot be read is shown as TMDb <id>. kind: show / movie."""
    from tmdbhelper.lib.api.tmdb.api import TMDb
    tmdb = TMDb()
    ordered = sorted(rows or [], key=lambda r: r.get('tracked_at') or '', reverse=True)
    choices, seen = [], set()
    for row in ordered:
        try:
            tmdb_id = int((row.get('ids') or {}).get('tmdb'))
        except (TypeError, ValueError):
            continue
        if tmdb_id in seen:
            continue
        seen.add(tmdb_id)
        details = tmdb.get_request_sc('movie' if kind == 'movie' else 'tv', tmdb_id) or {}
        name = (details.get('title') or details.get('original_title')) if kind == 'movie' else (details.get('name') or details.get('original_name'))
        date = details.get('release_date' if kind == 'movie' else 'first_air_date')
        label = label_of({'title': name, 'year': f"{date or ''}"[:4] or None})
        choices.append((tmdb_id, label.strip() or f'TMDb {tmdb_id}'))
    return choices


def wetrakr_restore(status, heading, empty, kind='show', done=32583):
    """Take the titles you pick off WeTrakr's `status` list (hold / dropped): POST /sync/tracking/remove puts a show back in the list its plays
    give it (watching or waiting; live-probed 2026-11-25); a movie just leaves the list and keeps its plays (live-probed 2026-11-28). The list is
    read live, every page, never from a cached copy."""
    from tmdbhelper.lib.api.wetrakr.api import WeTrakrAPI
    from tmdbhelper.lib.script.sync.wetrakr_sync import read_outcome
    api = WeTrakrAPI()
    if not api.is_authorized:
        Dialog().ok('WeTrakr', get_localized(32586))
        return
    with BusyDialog():
        ok, rows = api.get_list(f'/sync/tracking/{status}/{kind}s')
        choices = wetrakr_choices(rows, kind) if ok else []
    if not ok:
        Dialog().ok('WeTrakr', get_localized(32585))
        return
    if not choices:
        Dialog().ok('WeTrakr', get_localized(empty))
        return
    picked = Dialog().multiselect(get_localized(heading), [c[1] for c in choices])
    if not picked:
        return
    ids = [choices[i][0] for i in picked]
    with BusyDialog():
        response = api.user_request('POST', '/sync/tracking/remove', body={f'{kind}s': [{'ids': {'tmdb': int(i)}, 'status': status} for i in ids]})
    if read_outcome(response)[0] == 'failed':
        Dialog().ok('WeTrakr', get_localized(32585))
        return
    try:
        api.wetrakr_syncdata.reset_lastactivities()
        api.wetrakr_syncdata.sync('show', ('hold_at',), forced=True)
    except Exception as exc:
        from tmdbhelper.lib.addon.logger import kodi_log
        kodi_log(f'WeTrakr: last activities not reset - {type(exc).__name__}', 1)
    Dialog().notification('TMDbHelper', get_localized(done).format(len(ids)))
    refresh_containers()


def wetrakr_restore_dropped():
    wetrakr_restore('dropped', 32575, 32581)


def wetrakr_restore_dropped_movies():
    wetrakr_restore('dropped', 32844, 32845, kind='movie', done=32846)


def wetrakr_restore_hold():
    wetrakr_restore('hold', 32830, 32831)


# ---------------------------------------------------------------- Simkl

def simkl_dropped_rows(api):
    """The dropped shows and anime series from a live read, or None when either list could not be read. Rows are checked by status:
    asked with the wrong word Simkl answers the WHOLE library."""
    from tmdbhelper.lib.api.simkl.lists import ListDropped
    rows = []
    for bucket in ('shows', 'anime'):
        url = f'https://api.simkl.com/sync/all-items/{bucket}/notinteresting?client_id={api.client_id}'
        response = api.get_api_request(url, headers=api.auth_headers)
        if response is None or not 200 <= int(getattr(response, 'status_code', 200)) < 300:
            return None
        try:
            reply = response.json()      # null is Simkl's answer for an empty list
        except ValueError:
            return None
        rows += [r for r in (reply or {}).get(bucket) or [] if (r or {}).get('status') in ListDropped.DROPPED and r.get('anime_type') != 'movie']
    return rows


def simkl_is_empty(row):
    """True only when the row SAYS there is nothing to lose. A missing field counts as something to lose."""
    keys = ('watched_episodes_count', 'last_watched_at', 'user_rating')
    return (all(k in row for k in keys) and row['watched_episodes_count'] == 0
            and row['last_watched_at'] is None and row['user_rating'] is None)


def _simkl_write(api, parts, body):
    """(number restored, request worked) for one POST."""
    url = f"https://api.simkl.com/{'/'.join(parts)}?client_id={api.client_id}"
    response = api.get_api_request(url, postdata=body, method='json', headers=api.auth_headers)
    status = getattr(response, 'status_code', None)
    if response is None or (status is not None and not 200 <= int(status) < 300):
        return 0, False
    try:
        missing = response.json().get('not_found') or {}
        lost = sum(count_of(v) for v in missing.values())
    except (ValueError, AttributeError):
        lost = 0
    return max(0, len(body['shows']) - lost), True


def _simkl_local(api, restored):
    """restored = [(tmdb id, kept)]. Clear the dropped mark; a kept show is 'watching' now."""
    try:
        from datetime import datetime, timezone
        ts = datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%S.000Z')
        cache = api.simkl_syncdata.cache
        for tmdb_id, kept in restored:
            cache.execute_sql('UPDATE simplecache SET dropped_at=NULL, watching_at=? WHERE id=?', (ts if kept else None, f'tv.{tmdb_id}'))
        api.simkl_syncdata.reset_lastactivities()
    except Exception as exc:
        from tmdbhelper.lib.addon.logger import kodi_log
        kodi_log(f'Simkl restore: local update failed - {type(exc).__name__}', 1)


def simkl_restore_dropped():
    from tmdbhelper.lib.api.simkl.api import SimklAPI
    api = SimklAPI()
    if not api.user_token.value:
        Dialog().ok('Simkl', get_localized(32586))
        return
    with BusyDialog():
        rows = simkl_dropped_rows(api)
    if rows is None:
        Dialog().ok('Simkl', get_localized(32585))
        return
    choices = []
    for row in rows:
        show = row.get('show') or {}
        simkl_id = (show.get('ids') or {}).get('simkl')
        if simkl_id:
            choices.append((int(simkl_id), label_of(show), row, (show.get('ids') or {}).get('tmdb')))
    choices.sort(key=lambda c: c[1].lower())
    if not choices:
        Dialog().ok('Simkl', get_localized(32581))
        return
    picked = Dialog().multiselect(get_localized(32575), [c[1] for c in choices])
    if not picked:
        return
    keep = [choices[i] for i in picked if not simkl_is_empty(choices[i][2])]
    empty = [choices[i] for i in picked if simkl_is_empty(choices[i][2])]
    total, failed, restored = 0, False, []
    with BusyDialog():
        if keep:      # these have history or a rating: never history/remove, which would wipe it
            count, ok = _simkl_write(api, ('sync', 'add-to-list'), {'shows': [{'to': 'watching', 'ids': {'simkl': c[0]}} for c in keep]})
            total, failed = total + count, not ok
            if ok and count == len(keep):
                restored += [(c[3], True) for c in keep if c[3]]
        if empty:
            from tmdbhelper.lib.addon import outbox
            with outbox.list_change():      # never to be saved as a whole-show unwatch if Simkl pauses right here
                count, ok = _simkl_write(api, ('sync', 'history', 'remove'), {'shows': [{'ids': {'simkl': c[0]}} for c in empty]})
            total, failed = total + count, failed or not ok
            if ok and count == len(empty):
                restored += [(c[3], False) for c in empty if c[3]]
    if total:
        _simkl_local(api, restored)
        Dialog().notification('TMDbHelper', get_localized(32583).format(total))
    if failed or not total:
        Dialog().ok('Simkl', get_localized(32585))
    refresh_containers()


# Router: info routes that run an action instead of building a directory (items/router.py)
ACTIONS = {
    'trakt_dropped_restore': trakt_restore_dropped,
    'trakt_watchlist_drop': trakt_drop_from_watchlist,
    'mdblist_dropped_restore': mdblist_restore_dropped,
    'simkl_dropped_restore': simkl_restore_dropped,
    'wetrakr_dropped_restore': wetrakr_restore_dropped,
    'wetrakr_dropped_movies_restore': wetrakr_restore_dropped_movies,
    'wetrakr_hold_restore': wetrakr_restore_hold,
}
