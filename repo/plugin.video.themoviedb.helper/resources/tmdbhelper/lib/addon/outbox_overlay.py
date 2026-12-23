"""Shows the watched marks saved while a service is paused (addon/outbox.py) as watched in the local copy of that service.

The lists read the local sync copy (MDbListSync.db, SimklSync.db, WeTrakrSync.db). A mark that could not be sent leaves that copy as it was, and
every read of the service rewrites it from what the service holds, which does not have the mark yet. So the saved marks are written into the copy
(a) the moment they are saved (outbox.capture calls write_entry) and (b) again after every read that rewrote the watched rows (apply), but only
for the account that is signed in now. A mark that is dropped without being sent makes reset_local forget the service's saved answer, so the next
read puts the copy right. Nothing here makes a request.
"""
from tmdbhelper.lib.addon import outbox
from tmdbhelper.lib.addon.logger import kodi_log


def _syncdata(service):
    if service == 'mdblist':
        from tmdbhelper.lib.api.mdblist.api import MDbList
        return MDbList().mdblist_syncdata
    if service == 'simkl':
        from tmdbhelper.lib.api.simkl.api import SimklAPI
        return SimklAPI().simkl_syncdata
    from tmdbhelper.lib.api.wetrakr.api import WeTrakrAPI
    return WeTrakrAPI().wetrakr_syncdata


def _stamp(entry):
    value = str(entry.get('watched_at') or '')
    if len(value) < 19:
        value = outbox._utc()
    return value[:19] + '.000Z'


def _ids(syncdata, entry):
    """(row id, media, tmdb id, season, episode) of a saved mark, or None when it cannot be placed (no TMDb numbers: an anime shape of Simkl)."""
    media = entry.get('media')
    tmdb = outbox._int(entry.get('tmdb'))
    if media not in ('movie', 'ep') or not tmdb:        # an episode is saved as 'ep'
        return None
    if media == 'movie':
        return syncdata.get_name('movie', tmdb), 'movie', tmdb, None, None
    season, episode = outbox._int(entry.get('season')), outbox._int(entry.get('episode'))
    if season is None or episode is None:
        return None
    return syncdata.get_name('tv', tmdb, season, episode), 'episode', tmdb, season, episode


def _rating_ids(syncdata, entry):
    """(row id, item type, tmdb type, tmdb id, season, episode) of a saved rating, or None."""
    tmdb = outbox._int(entry.get('tmdb'))
    target = entry.get('target')
    if not tmdb or target not in ('movie', 'show', 'season', 'ep'):
        return None
    if target == 'movie':
        return syncdata.get_name('movie', tmdb), 'movie', 'movie', tmdb, None, None
    if target == 'show':
        return syncdata.get_name('tv', tmdb), 'show', 'tv', tmdb, None, None
    season = outbox._int(entry.get('season'))
    season = 0 if season is None and entry.get('season') == 0 else season
    if season is None:
        return None
    if target == 'season':
        return syncdata.get_name('tv', tmdb, season), 'season', 'tv', tmdb, season, None
    episode = outbox._int(entry.get('episode'))
    return (syncdata.get_name('tv', tmdb, season, episode), 'episode', 'tv', tmdb, season, episode) if episode else None


def paint_rating(syncdata, entry):
    """Write one saved rating into the local copy (the menus read it for \"Change rating (X)\")."""
    placed = _rating_ids(syncdata, entry)
    if placed is None:
        return False
    item_id, item_type, tmdb_type, tmdb, season, episode = placed
    cache = syncdata.cache
    cache.execute_sql(cache.statement_insert_or_ignore('simplecache', ('id',)), (item_id,))
    cache.execute_sql(
        'UPDATE simplecache SET rating=?, rated_at=?, item_type=COALESCE(item_type, ?), tmdb_type=COALESCE(tmdb_type, ?), tmdb_id=COALESCE(tmdb_id, ?),'
        ' season_number=COALESCE(season_number, ?), episode_number=COALESCE(episode_number, ?) WHERE id=?',
        (entry.get('rating'), _stamp(entry), item_type, tmdb_type, tmdb, season, episode, item_id))
    return True


def unpaint_rating(syncdata, entry):
    placed = _rating_ids(syncdata, entry)
    if placed is None:
        return False
    syncdata.cache.execute_sql('UPDATE simplecache SET rating=NULL, rated_at=NULL WHERE id=?', (placed[0],))
    return True


# the column of each service's local copy that says a movie / show is on a list (the menus offer Add or Remove from it)
LIST_COLUMNS = {('mdblist', 'watchlist'): 'watchlist_listed_at', ('mdblist', 'collection'): 'collection_collected_at',
                ('simkl', 'watchlist'): 'plantowatch_at', ('wetrakr', 'watchlist'): 'planning_at',
                ('mdblist', 'dropped'): 'dropped_at'}
WETRAKR_STATUS_COLUMNS = {'hold': 'hold_at', 'dropped': 'dropped_at'}
SIMKL_STATUS_COLUMNS = (('hold_at', 'hold'), ('dropped_at', 'dropped'), ('watching_at', 'watching'))
SIMKL_LIST_COLUMNS = ('plantowatch_at', 'hold_at', 'dropped_at', 'watching_at')
SIMKL_TO_COLUMN = {'plantowatch': 'plantowatch_at', 'hold': 'hold_at', 'dropped': 'dropped_at', 'notinteresting': 'dropped_at', 'watching': 'watching_at'}


def _list_ids(syncdata, entry):
    """(row id, item type, tmdb type, tmdb id, column) of a saved watchlist / collection add, or None."""
    tmdb = outbox._int(entry.get('tmdb'))
    target = entry.get('target')
    column = LIST_COLUMNS.get((entry.get('service'), entry.get('list')))
    if column and entry.get('service') == 'simkl':
        column = SIMKL_TO_COLUMN.get(entry.get('leaving') or entry.get('to') or 'plantowatch')   # the list the saved change puts it on / takes it off
    if column and entry.get('service') == 'wetrakr':
        column = WETRAKR_STATUS_COLUMNS.get(entry.get('leaving') or entry.get('to'), column)
    if not tmdb or target not in ('movie', 'show') or not column:
        return None
    tmdb_type = 'movie' if target == 'movie' else 'tv'
    return syncdata.get_name(tmdb_type, tmdb), target, tmdb_type, tmdb, column


def paint_list(syncdata, entry):
    placed = _list_ids(syncdata, entry)
    if placed is None:
        return False
    item_id, item_type, tmdb_type, tmdb, column = placed
    cache = syncdata.cache
    cache.execute_sql(cache.statement_insert_or_ignore('simplecache', ('id',)), (item_id,))
    cache.execute_sql(
        f'UPDATE simplecache SET {column}=COALESCE(NULLIF({column}, \'\'), ?), item_type=?, tmdb_type=?, tmdb_id=? WHERE id=?',
        (_stamp(entry), item_type, tmdb_type, tmdb, item_id))
    if entry.get('service') == 'simkl':        # Simkl keeps one list per title
        others = ', '.join(f'{c}=NULL' for c in SIMKL_LIST_COLUMNS if c != column)
        cache.execute_sql(f'UPDATE simplecache SET {others} WHERE id=?', (item_id,))
    if column in WETRAKR_STATUS_COLUMNS.values() and entry.get('service') == 'wetrakr':   # onto On Hold / Dropped: off Plan to Watch and the other
        others = ', '.join(f'{c}=NULL' for c in ('planning_at',) + tuple(WETRAKR_STATUS_COLUMNS.values()) if c != column)
        cache.execute_sql(f'UPDATE simplecache SET {others} WHERE id=?', (item_id,))
    return True


def unpaint_list(syncdata, entry):
    placed = _list_ids(syncdata, entry)
    if placed is None:
        return False
    syncdata.cache.execute_sql(f'UPDATE simplecache SET {placed[4]}=NULL WHERE id=?', (placed[0],))
    if entry.get('service') == 'simkl':        # the other list marks were cleared by the paint: a full read brings them back
        reset_local('simkl')
    return True


def clear_list(syncdata, entry):
    """Show a saved removal from a list: the column that says the title is on it is emptied (nothing else is touched)."""
    placed = _list_ids(syncdata, entry)
    if placed is None:
        return False
    syncdata.cache.execute_sql(f'UPDATE simplecache SET {placed[4]}=NULL WHERE id=?', (placed[0],))
    return True


def local_status(service, entry):
    """The Simkl list the local copy has this movie / show on now ('completed' = a watched movie or finished show), or ''."""
    if service != 'simkl':
        return ''
    syncdata = _syncdata(service)
    tmdb = outbox._int(entry.get('tmdb'))
    if not tmdb:
        return ''
    item_id = syncdata.get_name('movie' if entry.get('target') == 'movie' else 'tv', tmdb)
    keys = ('plantowatch_at',) + tuple(k for k, _ in SIMKL_STATUS_COLUMNS) + ('plays',)
    values = syncdata.cache.get_values(item_id=item_id, keys=keys)
    if not values:
        return ''
    row = dict(zip(keys, values))
    if row.get('plantowatch_at'):
        return 'plantowatch'
    for column, status in SIMKL_STATUS_COLUMNS:
        if row.get(column):
            return status
    return 'completed' if row.get('plays') else ''


def paint(syncdata, entry):
    """Write one saved mark into the local copy. Never lowers a play count and never moves a date back."""
    if entry.get('media') == 'rate':
        return unpaint_rating(syncdata, entry) if entry.get('op') == 'unrate' else paint_rating(syncdata, entry)
    if entry.get('media') == 'list':
        return clear_list(syncdata, entry) if entry.get('op') == 'remove' else paint_list(syncdata, entry)
    if entry.get('op') == 'unwatch':
        return _unwatched(syncdata, entry)
    placed = _ids(syncdata, entry)
    if placed is None:
        return False
    item_id, media, tmdb, season, episode = placed
    ts = _stamp(entry)
    cache = syncdata.cache
    before = 0
    if media == 'episode':
        from tmdbhelper.lib.script.sync.watched_totals import previous_plays
        before = previous_plays(cache, item_id)
    cache.execute_sql(cache.statement_insert_or_ignore('simplecache', ('id',)), (item_id,))
    cache.execute_sql(
        'UPDATE simplecache SET plays=CASE WHEN COALESCE(plays, 0) > 0 THEN plays ELSE 1 END,'
        ' last_watched_at=CASE WHEN last_watched_at IS NULL OR last_watched_at < ? THEN ? ELSE last_watched_at END,'
        ' item_type=?, tmdb_type=?, tmdb_id=?, season_number=?, episode_number=? WHERE id=?',
        (ts, ts, media, 'movie' if media == 'movie' else 'tv', tmdb, season, episode, item_id))
    if media == 'episode' and not before:
        from tmdbhelper.lib.script.sync.watched_totals import adjust_totals
        adjust_totals(cache, tmdb, season, 1, ts)
    return True


def unpaint(syncdata, entry):
    """Take one saved mark out of the local copy again (its removal came in while it was still waiting)."""
    if entry.get('op') in ('unwatch', 'unrate', 'remove'):
        reset_local(entry.get('service'))     # what the service holds is not known here: the next read puts the copy right
        return True
    if entry.get('media') == 'rate':
        return unpaint_rating(syncdata, entry)
    if entry.get('media') == 'list':
        return unpaint_list(syncdata, entry)
    return _unwatched(syncdata, entry)


def _unwatched(syncdata, entry):
    """Write the item into the local copy as not watched (a saved watched mark taken out, or a saved unwatched mark shown)."""
    placed = _ids(syncdata, entry)
    if placed is None:
        return False
    item_id, media, tmdb, season, _ = placed
    cache = syncdata.cache
    before = 0
    if media == 'episode':
        from tmdbhelper.lib.script.sync.watched_totals import previous_plays
        before = previous_plays(cache, item_id)
    cache.execute_sql('UPDATE simplecache SET plays=0, last_watched_at=NULL WHERE id=?', (item_id,))
    if media == 'episode' and before:
        from tmdbhelper.lib.script.sync.watched_totals import adjust_totals
        adjust_totals(cache, tmdb, season, -1)
    return True


def local_watched(service, entry):
    """'watched', 'unwatched' or '' (not known) for a movie / episode, from the local copy and without a request. Read before a saved change is
    shown, so a later cancelling action knows what the service held. Nothing is known until the copy has been read once."""
    syncdata = _syncdata(service)
    placed = _ids(syncdata, entry)
    marker = 'watched'
    if service == 'simkl':
        from tmdbhelper.lib.api.simkl.sync.datatype import SimklSyncWatched
        marker = SimklSyncWatched.status_marker
    if placed is None or not syncdata.cache.get_activity('all', marker):
        return ''
    values = syncdata.cache.get_values(item_id=placed[0], keys=('plays',))
    return 'watched' if values and values[0] else 'unwatched'


def shown_as(entry):
    """What the log says after a saved change was written into the local copy: only a watched / unwatched mark is "shown as" one."""
    if entry.get("media") in ("list", "rate"):
        return "written into the local copy"
    return "shown as unwatched" if entry.get("op") == "unwatch" else "shown as watched"


def write_entry(service, entry):
    """Called by outbox.capture right after a mark was saved (the account is the one that is signed in)."""
    if paint(_syncdata(service), entry):
        kodi_log(f'Outbox: {service} {entry.get("key")} {shown_as(entry)}', 1)
    _drop_episode_lists(entry)


def clear_entry(service, entry):
    unpaint(_syncdata(service), entry)
    _drop_episode_lists(entry)


def _drop_episode_lists(entry):
    from tmdbhelper.lib.items.widget_cache import drop_eplists, lists_scope
    tmdb = str(entry.get('tmdb') or '')
    media, season = entry.get('media'), entry.get('season')
    if media == 'anime':  # no TMDb id of its own: the key names the show when the player did ('ep:<show>:<season>:<episode>')
        parts = str(entry.get('key') or '').split(':')
        if len(parts) == 4 and parts[0] == 'ep' and parts[1].isdigit():
            drop_eplists(shows=lists_scope([('tv', parts[1], parts[2])]))
        else:
            drop_eplists(shows=())  # nothing is written to the local copy for it (7.5.170: it used to drop every show)
        return
    target = entry.get('target') if media in ('rate', 'list') else media  # a rating / list change says what it is on in 'target'
    if target == 'movie':
        shows = ()
    elif target in ('ep', 'season', 'show') and tmdb.isdigit():
        shows = lists_scope([('tv', tmdb, season if target != 'show' else None)])
    else:
        shows = None
    drop_eplists(shows=shows)


def current_account(service):
    """Who is signed in to the service, from what is remembered (no request), or ''."""
    from tmdbhelper.lib.monitor.outbox_send import OutboxSender
    return OutboxSender().account(service, lookup=False)


def apply(service, syncdata):
    """After a read of the service that rewrote the watched rows: write the saved marks of the signed-in account back. Never raises."""
    try:
        marks = outbox.pending_marks(service) + outbox.pending_unwatches(service) + outbox.pending_ratings(service) + outbox.pending_lists(service)
        if not marks:
            return 0
        me = current_account(service)
        done = sum(1 for entry in marks if outbox.same_account(entry.get('account'), me) and paint(syncdata, entry))
        if done:
            kodi_log(f'Outbox: {done} saved {service} change(s) written into the local copy again after the read', 1)
        return done
    except Exception as exc:
        kodi_log(f'Outbox: {service} saved marks not shown after the read - {type(exc).__name__}: {exc}', 1)
        return 0


def reset_local(service):
    """Marks were dropped without being sent: make the next read of the service rebuild the local copy. The service's own stamps did not move
    (nothing reached it), so forgetting its saved answer is not enough: the stored stamp of the watched data is back-dated (Simkl: its status
    marker is blanked), which makes the watched data type report itself expired."""
    syncdata = _syncdata(service)
    if service == 'simkl':
        from tmdbhelper.lib.api.simkl.sync.datatype import SimklSyncWatched
        syncdata.cache.set_activity('all', SimklSyncWatched.status_marker, '')
    else:
        syncdata.cache.set_activity('all', 'watched', '2000-01-01T00:00:00.000Z')
        if service == 'wetrakr':   # a rating that was dropped unsent is shown in the rating rows too: blank the stored ratings stamp (a full read follows)
            syncdata.cache.set_activity('all', 'ratings', '')
            syncdata.cache.set_activity('all', 'planning', '')      # the same for a Plan to Watch add
            syncdata.cache.set_activity('all', 'status', '')        # and On Hold / Dropped
        if service == 'mdblist':   # and for the dropped, watchlist and collection rows
            syncdata.cache.set_activity('show', 'dropped', '')
            for item_type in ('movie', 'show'):
                for method in ('watchlist', 'collection'):
                    syncdata.cache.set_activity(item_type, method, '2000-01-01T00:00:00.000Z')
    syncdata.reset_lastactivities()
