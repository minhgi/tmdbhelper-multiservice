# Actions of the Tools menu (items/basedir.py _get_basedir_tools): Seren's Sync Tools, Clear Cache Tool, Open Settings Menu,
# Backup and Reset and Changelog, done with TMDb Helper's own functions.
#
# Sync tools work on the four local sync databases (TraktSync_v2.db, MDbListSync.db, SimklSync.db, WeTrakrSync.db: tables simplecache +
# lactivities). The tables are emptied, never the files (the "initialised" window flag would stop a deleted file being
# recreated). Nothing here signs in, signs out or writes to a service, and the bridge snapshot file is never touched. Clear
# keeps the version markers (see _clear_stamps) so the bridge stays ready; Rebuild empties everything and syncs at once
# (the bridge also re-syncs Trakt itself each cycle if a marker is ever missing).
from tmdbhelper.lib.addon.logger import kodi_log
from tmdbhelper.lib.addon.plugin import ADDON, ADDONDATA, get_setting

TITLE = 'TMDb Helper'
# (name, settings that count as a sign-in). MDBList also answers with just the API key (api/mdblist/api.py sends it with every request), so either one counts.
SERVICES = (('Trakt', ('trakt_token',)), ('MDBList', ('mdblist_token', 'mdblist_apikey')), ('Simkl', ('simkl_token', 'simkl_refresh_token')), ('WeTrakr', ('wetrakr_token', 'wetrakr_refresh_token')))
BRIDGE_RUNNING_PROP = 'TMDbHelper.BridgeSync.Running'   # window property monitor/bridge_sync.py sets while a cycle runs
LIST_CACHES = ('asian_trending_cache.json', 'anime_anilist_cache.json', 'anime_idmap_cache.json', 'simkl_calendar_tv.json', 'simkl_calendar_anime.json', 'anime_scores_cache.json')   # the Asian / Anime list caches + saved AniList->TMDb ids (addon_data)
# Same data types as script/method/trakt.py refresh_trakt_sync offers: (sync keys, item types)
TRAKT_FORCE = (
    (('hidden_at',), ('movie', 'show')),
    (('last_watched_at',), ('movie', 'show', 'episode')),
    (('playback_paused_at',), ('movie', 'episode')),
    (('rated_at',), ('movie', 'show', 'season', 'episode')),
    (('favorites_listed_at',), ('movie', 'show')),
    (('watchlist_listed_at',), ('movie', 'show', 'season', 'episode')),
    (('collection_last_collected_at',), ('movie', 'show')))
# The calls items/mdblist.py and items/simkl.py make when an item is opened: (item type, sync keys)
MDBLIST_FORCE = (('movie', ('plays', 'paused_progress')), ('show', ('plays', 'watched_episodes', 'paused_progress', 'dropped_at')))
SIMKL_FORCE = (('movie', ('plays', 'paused_progress')), ('show', ('plays', 'watched_episodes')))
WETRAKR_FORCE = (('movie', ('plays', 'paused_progress', 'rating', 'planning_at', 'hold_at')),)   # the five keys name the five routes (watched, playback, ratings, plan to watch, on hold / dropped) of api/wetrakr/sync, each forced once; its movie and show data come from the same reads


SERVICE_SWITCHES = {'Trakt': 'service_trakt', 'MDBList': 'service_mdblist', 'Simkl': 'service_simkl', 'WeTrakr': 'service_wetrakr'}   # the On / Off switch of each service


def connected_services():
    """Names of the services that have a stored sign-in and are switched on (local settings only: never builds an API object, never logs in).
    7.5.26: a service that is switched off is left out, so Clear last sync time, Force a sync and Rebuild Database no longer touch it."""
    return [name for name, settings in SERVICES
            if any(get_setting(setting, 'str') for setting in settings) and get_setting(SERVICE_SWITCHES[name])]


def _syncdata(name):
    if name == 'Trakt':
        from tmdbhelper.lib.api.trakt.api import TraktAPI
        return TraktAPI().trakt_syncdata
    if name == 'MDBList':
        from tmdbhelper.lib.api.mdblist.api import MDbList
        return MDbList().mdblist_syncdata
    if name == 'WeTrakr':
        from tmdbhelper.lib.api.wetrakr.api import WeTrakrAPI
        return WeTrakrAPI().wetrakr_syncdata
    from tmdbhelper.lib.api.simkl.api import SimklAPI
    return SimklAPI().simkl_syncdata


def _clear_stamps(syncdata):
    # lactivities holds the last-sync timestamps AND version markers (paged_v1, watched_progress_v1, status_v1/2: every id
    # ending _v<digits>) that say the stored data is complete. Only the timestamps go, so the next sync re-checks everything
    # without the full refetch / per-show progress rebuild a missing marker forces, and the bridge keeps reading Trakt.
    done = syncdata.cache.execute_sql("DELETE FROM lactivities WHERE id NOT GLOB '*_v[0-9]*'") is not None
    syncdata.reset_lastactivities()
    return done


def _wipe(syncdata):
    done = all(syncdata.cache.execute_sql(f'DELETE FROM {table}') is not None for table in ('simplecache', 'lactivities'))
    syncdata.reset_lastactivities()
    return done


def _force(name, syncdata):
    from tmdbhelper.lib.addon import read_hold
    read_hold.release(name.lower())   # asked for by hand: try now, even right after a failed read
    if name == 'Trakt':
        for keys, item_types in TRAKT_FORCE:
            for item_type in item_types:
                syncdata.sync(item_type, keys, forced=True)
        return True
    for item_type, keys in (MDBLIST_FORCE if name == 'MDBList' else WETRAKR_FORCE if name == 'WeTrakr' else SIMKL_FORCE):
        syncdata.sync(item_type, keys, forced=True)
    return True


def _for_each_service(action, func):
    """Run func(name, syncdata) for every connected service; (names that worked, names that failed). One failing
    service never stops the others."""
    done, failed = [], []
    for name in connected_services():
        try:
            ok = func(name, _syncdata(name))
        except Exception as exc:
            ok = False
            kodi_log(f'Tools {action}: {name} failed: {type(exc).__name__}: {exc}', 2)
        (done if ok else failed).append(name)
        kodi_log(f'Tools {action}: {name} {"done" if ok else "FAILED"}', 1)
    return done, failed


def _report(heading, done, failed):
    from xbmcgui import Dialog
    from tmdbhelper.lib.addon.plugin import ADDONPATH
    text = ', '.join(done) if done else 'nothing to do'
    if failed:
        text = f'{text} - failed: {", ".join(failed)} (see the log)'
    Dialog().notification(TITLE, f'{heading}: {text}', icon=f'{ADDONPATH}/icon.png')


def _refresh_widgets():
    from tmdbhelper.lib.script.method.kodi_utils import reload_widgets
    from tmdbhelper.lib.items.widget_cache import note_search_change
    reload_widgets(keep_lists=True)  # 7.5.175: a sync changes marks only; each saved list checks its own show's marks when opened
    note_search_change()


def _bridge_busy():
    from jurialmunkey.window import get_property
    from xbmcgui import Dialog
    if not get_property(BRIDGE_RUNNING_PROP):
        return False
    Dialog().ok(TITLE, 'A library sync between your services is running right now. Try again in a minute or two.')
    return True


def sync_clear():
    """Clear last sync time: forget when each service was last synced; the next sync re-checks everything."""
    from xbmcgui import Dialog
    if not connected_services() or _bridge_busy():
        return
    if not Dialog().yesno(TITLE, 'Clear the last sync time of every connected service?\n\n'
                                 'Nothing is deleted. Each service re-checks everything on its next sync.'):
        return
    done, failed = _for_each_service('clear last sync time', lambda name, syncdata: _clear_stamps(syncdata))
    _refresh_widgets()
    _report('Cleared last sync time', done, failed)


def sync_force():
    """Force a sync: sync every connected service now, ignoring what it says has not changed."""
    from tmdbhelper.lib.addon.dialog import BusyDialog
    if not connected_services() or _bridge_busy():
        return
    with BusyDialog():
        done, failed = _for_each_service('force sync', _force)
    _refresh_widgets()
    _report('Synced', done, failed)


def mdblist_clean():
    """Clean up MDBList In Progress: remove the resume points of titles already watched. The list is shown first, and
    nothing is removed unless MDBList's resume points and the whole watched history could be read."""
    from xbmcgui import Dialog
    from tmdbhelper.lib.addon.dialog import BusyDialog
    if 'MDBList' not in connected_services() or _bridge_busy():
        return
    from tmdbhelper.lib.addon import read_hold
    from tmdbhelper.lib.api.mdblist.api import MDbList
    from tmdbhelper.lib.api.mdblist.lists import _get_user_endpoint
    from tmdbhelper.lib.script.sync import playback_cleanup
    read_hold.release('mdblist')
    api = MDbList()
    def fetch(*path, **query):
        return _get_user_endpoint(api, *path, **query)

    with BusyDialog():
        found = playback_cleanup.find(fetch)
    if found is None:
        Dialog().ok(TITLE, 'MDBList could not be read completely. Nothing was removed.')
        return
    if not found:
        Dialog().ok(TITLE, "Nothing to clean up. No finished title is left in MDBList's In Progress.")
        return
    labels = [f"{item['title']}  ({item['progress']:.0f}%)" for item in found]
    picked = Dialog().multiselect('Finished titles still in In Progress', labels, preselect=playback_cleanup.preticked(found))
    if not picked:
        return
    if not Dialog().yesno(TITLE, f'Remove {len(picked)} resume point(s) from MDBList? This cannot be undone.'):
        return
    with BusyDialog():
        still = playback_cleanup.unchanged(fetch, [found[index] for index in picked])
        removed = sum(1 for item in still or [] if _clear_resume_point(api, item))
    api.mdblist_syncdata.reset_lastactivities()
    _refresh_widgets()
    kodi_log(f'MDBList clean up: {len(found)} finished, {len(picked)} chosen, {removed} removed', 1)
    Dialog().ok(TITLE, f"{removed} of {len(picked)} removed from MDBList's In Progress")


def _clear_resume_point(api, item):
    """POST /scrobble/clear for one entry of playback_cleanup.find(). True when MDBList accepted it. The local
    resume point goes too, unless another one of the same title is being kept."""
    try:
        url = api.get_request_url('scrobble', 'clear')
        if api.get_api_request(url, postdata={'id': item['id']}, method='json', headers=api.auth_headers) is None:
            return False
    except Exception as exc:
        kodi_log(f'MDBList clean up: not removed - {type(exc).__name__}', 1)
        return False
    if item['shared']:
        return True
    media, tmdb_id = item['key'][0], item['key'][1]
    tmdb_type = 'movie' if media == 'movie' else 'tv'
    season, episode = item['key'][2:] if media == 'episode' else (None, None)
    try:
        syncdata = api.mdblist_syncdata
        item_id = syncdata.get_name(tmdb_type, tmdb_id, season, episode)
        syncdata.cache.execute_sql(
            'UPDATE simplecache SET paused_progress=0, paused_at=NULL, paused_id=NULL WHERE id=?', (item_id,))
    except Exception as exc:
        kodi_log(f'MDBList clean up: local resume point not cleared - {type(exc).__name__}', 1)
    from tmdbhelper.lib.monitor import resume_cleared
    resume_cleared.note(tmdb_type, tmdb_id, season, episode)
    resume_cleared.note_other_addon(tmdb_type, tmdb_id, season, episode)
    return True


def sync_rebuild():
    """Rebuild Database: empty every connected service's sync tables, then sync again from scratch."""
    from xbmcgui import Dialog
    from tmdbhelper.lib.addon.dialog import BusyDialog
    if not connected_services() or _bridge_busy():
        return
    if not Dialog().yesno(TITLE, 'Remove all synced data and sync it again from scratch?\n\n'
                                 'Nothing on the services changes. Takes minutes and many requests.'):
        return

    def rebuild(name, syncdata):
        if not _wipe(syncdata):
            return False
        return _force(name, syncdata)

    with BusyDialog():
        done, failed = _for_each_service('rebuild database', rebuild)
    _refresh_widgets()
    _report('Rebuilt', done, failed)


def clear_cache():
    """Clear All Cache: the saved lists and the TMDb, Trakt, fanart.tv, TheTVDB, OMDb and item details caches in one go (after one question), with no picker.
    The search history and the Anime / Asian list caches have their own entries in this menu."""
    from xbmcgui import Dialog
    from tmdbhelper.lib.addon.dialog import BusyDialog
    if not Dialog().yesno(TITLE, 'Clear all cached TMDb, Trakt, fanart.tv, TheTVDB, OMDb and item details data, and the saved lists?\n\nIt is rebuilt as you browse.'):
        return

    def caches():
        from tmdbhelper.lib.items.builder import ItemBuilder
        from tmdbhelper.lib.api.fanarttv.api import FanartTV
        from tmdbhelper.lib.api.tvdb.artwork import TVDbArtwork
        from tmdbhelper.lib.api.trakt.api import TraktAPI
        from tmdbhelper.lib.api.tmdb.api import TMDb
        from tmdbhelper.lib.api.omdb.api import OMDb
        return (('TMDb', TMDb), ('Trakt', TraktAPI), ('fanart.tv', FanartTV), ('TheTVDB', TVDbArtwork), ('OMDb', OMDb), ('Item Details', ItemBuilder))

    failed = []
    with BusyDialog():
        from tmdbhelper.lib.items.widget_cache import clear_cache as clear_saved_lists
        clear_saved_lists()   # 7.5.172: saved season, episode, search and home row lists (it logs its own failure)
        for name, make in caches():
            try:
                make()._cache.ret_cache()._do_delete()
            except Exception as exc:   # one failing cache never stops the others
                kodi_log(f'Tools: could not clear the {name} cache - {type(exc).__name__}: {exc}', 2)
                failed.append(name)
    if failed:
        Dialog().notification(TITLE, f'Cache cleared, except: {", ".join(failed)}')
    else:
        Dialog().notification(TITLE, 'All cache cleared')


def clear_cache_select():
    """Clear Cache: pick one cache (TMDb, Trakt, fanart.tv, TheTVDB, OMDb or Item Details) and clear only that one, after
    one question. Reuses maintenance.delete_cache, unchanged since before Clear All Cache replaced it in the menu."""
    from tmdbhelper.lib.script.method.maintenance import delete_cache
    delete_cache('select')


def clear_search_history():
    from xbmcgui import Dialog
    from tmdbhelper.lib.api.tmdb.search import MULTISEARCH_TYPES
    from tmdbhelper.lib.files.hcache import set_search_history
    if not Dialog().yesno(TITLE, 'Clear your search history?'):
        return
    for tmdb_type in MULTISEARCH_TYPES:
        set_search_history(tmdb_type=tmdb_type, clear_cache=True)
    Dialog().notification(TITLE, 'Search history cleared')


def clear_list_caches():
    """Clear the Asian Drama / Asian Movies / Anime lists' saved results (they are rebuilt the next time a list opens)."""
    import os
    import xbmcvfs
    from xbmcgui import Dialog
    if not Dialog().yesno(TITLE, 'Clear the saved results of the Anime and Asian lists, including the saved AniList to TMDb matches? They are rebuilt the next time a list is opened.'):
        return
    base = xbmcvfs.translatePath(ADDONDATA)
    removed = 0
    for filename in LIST_CACHES:
        path = os.path.join(base, filename)
        if os.path.isfile(path):
            try:
                os.remove(path)
                removed += 1
            except OSError as exc:
                kodi_log(f'Tools: could not delete {filename}: {exc}', 2)
    Dialog().notification(TITLE, f'Anime and Asian list cache cleared ({removed} file{"" if removed == 1 else "s"})')


def open_settings():
    ADDON.openSettings()


def backup():
    from tmdbhelper.lib.script.method.backup_restore import backup_settings
    backup_settings()


def restore():
    from tmdbhelper.lib.script.method.backup_restore import restore_settings
    restore_settings()


def changelog():
    from xbmcgui import Dialog
    text = ADDON.getAddonInfo('changelog')
    text = '\n'.join(line.strip() for line in text.splitlines()).strip()
    Dialog().textviewer(f'{TITLE} v{ADDON.getAddonInfo("version")} - Changelog', text or 'No changelog available.')


ACTIONS = {
    'sync_clear': sync_clear,
    'sync_force': sync_force,
    'sync_rebuild': sync_rebuild,
    'mdblist_clean': mdblist_clean,
    'clear_cache': clear_cache,
    'clear_cache_select': clear_cache_select,
    'clear_search_history': clear_search_history,
    'clear_list_caches': clear_list_caches,
    'open_settings': open_settings,
    'backup': backup,
    'restore': restore,
    'changelog': changelog,
}


def run(action=None):
    func = ACTIONS.get(action)
    if func:
        func()
