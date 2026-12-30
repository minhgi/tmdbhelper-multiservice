"""
Widget Directory Cache

Caches fully-built widget directory listings so that spurious re-requests
(e.g. after YouTube trailer playback causes skin to unload/reload widgets)
can be served instantly without running the full Trakt sync + TMDb API pipeline.

Cache is invalidated whenever reload_widgets() is called (Trakt sync, mark watched, etc.)
via the TMDbHelper.Widgets.LastInvalidated window property.
"""

import os
import hashlib
import re

import xbmcgui
import xbmcvfs

from tmdbhelper.lib.addon.logger import kodi_log


# Cache lives in addon_data temp directory
# Bingie shows none of these on a row (checked against its XML); skipping them when a cached row is replayed saves setProperties calls
_TRIM_SKIN = 'skin.titan.bingie.mod'
_TRIM_PROPS = frozenset((
    'watchedprogress', 'available_releases', 'wikidata_id', 'twitter_id', 'instagram_id', 'facebook_id',
    'freebase_id', 'freebase_mid_id', 'tvrage_id'))
_TRIM_PREFIXES = ('last_aired.', 'next_aired.')


_CACHE_DIR = None


def _get_cache_dir():
    global _CACHE_DIR
    if _CACHE_DIR is None:
        import xbmcaddon
        profile = xbmcvfs.translatePath(xbmcaddon.Addon().getAddonInfo('profile'))
        _CACHE_DIR = os.path.join(profile, 'widget_cache')
        os.makedirs(_CACHE_DIR, exist_ok=True)
    return _CACHE_DIR


def _get_settings_salt(row=False):
    """Build a salt string from settings that affect widget content.
    row=True (a plain list the skin shows as a row): also the Fanart.tv lookup setting that plain lists use.

    When any of these settings change, the cache key changes, forcing a cache
    miss and a fresh build with the correct data. This avoids serving stale
    widget content after a settings toggle (e.g., anime enrichment on/off).

    The add-on's content language is included because save_cache() stores each
    item's fully-resolved art (clearlogo included) and label, baked in at build
    time: without the language in the key, switching language kept serving the
    old language's cached art and labels on every cache hit (GitHub issue #9).
    This busts every existing widget/row cache once; later toggles are unaffected.
    """
    try:
        from tmdbhelper.lib.addon.plugin import get_setting, get_language, fanarttv_art_enabled, get_artwork_quality_key, get_mpaa_prefix
        anime = '1' if get_setting('anime_enrichment') else '0'
        lang = get_language()
    except Exception:
        anime = '0'
        lang = ''
    try:
        from tmdbhelper.lib.items.globalsort import get_settings_salt
        sort = get_settings_salt()
    except Exception:
        sort = ''
    sort = f'|sort={sort}' if sort else ''  # only when a global sort is chosen, so existing caches stay valid
    try:
        sort += '|tvdbart=1' if get_setting('tvdb_artwork') else ''  # only when on, so existing caches stay valid
        # fanart.tv / artwork options that change what a built widget holds (GitHub issue #9): each added only when it differs from the default
        sort += '' if get_setting('fanarttv_enfallback') else '|enfb=0'  # default on
        sort += '|2nd=1' if get_setting('fanarttv_secondpref') else ''  # default off
        sort += '|enplot=2' if get_setting('force_english_plot_fallback') and lang[:2] != 'en' else ''  # default off; English plot fallback (GitHub issue #11), only for a language other than English
        sort += '|animeplot=1' if anime == '1' and lang[:2] != 'en' else ''  # 7.0.133: the anime overlay no longer puts its English plot over a plot in another language; only then, so English caches stay valid
        mpaa_prefix = get_mpaa_prefix()  # the rating text of a built row (GitHub #19); added unless it is 'Rated ' (the default up to 7.5.137)
        sort += '' if mpaa_prefix == 'Rated ' else f'|mp={mpaa_prefix}'
        sort += f"|aq={get_artwork_quality_key()}"  # the saved art holds the Artwork quality's image sizes (GitHub issue #9); always present, so every cache built before it (which held whatever quality was set then) is rebuilt once. The default level alone while the poster/fanart overrides add nothing (the same text as before they existed), else 'default.poster.fanart'
        sort += '|fa=1' if fanarttv_art_enabled() else '|fa=0'  # fanart.tv art is shown only while a fanart.tv lookup option is on (7.0.80); always present, so every cache built before it is rebuilt once
        # the watch services and their indicators decide which marks a built widget holds (GitHub issue #13 item 5); always present, so every cache built before it is rebuilt once
        sort += '|svc=' + ''.join('1' if get_setting(i) else '0' for i in (
            'service_trakt', 'service_mdblist', 'service_simkl', 'trakt_watchedindicators', 'mdblist_watchedindicators',
            'simkl_watchedindicators', 'trakt_playprogress', 'mdblist_playprogress', 'simkl_playprogress'))
        sort += ('|wt=' + ''.join('1' if get_setting(i) else '0' for i in ('service_wetrakr', 'wetrakr_watchedindicators', 'wetrakr_playprogress'))) if get_setting('service_wetrakr') and (get_setting('wetrakr_watchedindicators') or get_setting('wetrakr_playprogress')) else ''  # WeTrakr marks / resume points (7.5.1); only while one is on, so every cache built before stays valid
        sort += '|skep=1'  # Simkl episode resume points are in the local data from 7.0.109, so rows built before show no Simkl bar; always present, so every cache built before it is rebuilt once
        sort += '|hw=1' if get_setting('widgets_hidewatched') else '|hw=0'  # In Progress show paths changed in 7.0.74 and carry this setting; always present, so every cache built before it is rebuilt once
        sort += '|wftv=1' if not row and get_setting('widget_fanarttv_lookup') else ''  # default off (rows already carry the lookup setting below)
        sort += '|np=1' if not row and get_setting('widgets_nextpage') else ''  # 7.5.236: a saved widget holds its Next Page item or not (GitHub #25); default off, rows never depend on it
        from tmdbhelper.lib.items.context import menu_switches_off
        off = menu_switches_off()
        sort += f'|cmoff={off}' if off else ''  # a saved row holds its context menu
    except Exception:
        pass
    if not row:
        return f'ae={anime}|lang={lang}{sort}'
    try:
        ftv = '1' if get_setting('fanarttv_lookup') else '0'
    except Exception:
        ftv = '0'
    return f'ae={anime}|row|ftv={ftv}|lang={lang}{sort}'


def _get_cache_key(paramstring, row=False, salt=None):
    """Generate a stable cache key from paramstring, excluding reload= value.

    Incorporates a settings salt so that toggling settings that affect widget
    content (e.g., anime enrichment) produces a different key → cache miss.
    """
    # rows: the skin may list one path with and without reload=, both must share one cache (widget keys stay as they were)
    clean = strip_reload(paramstring) if row else re.sub(r'reload=[^&]*', 'reload=_', paramstring)
    salt = _get_settings_salt(row) if salt is None else salt
    return hashlib.md5(f'{clean}|{salt}'.encode('utf-8')).hexdigest()[:16]


def _get_cache_path(cache_key):
    return os.path.join(_get_cache_dir(), f'{cache_key}.json')


def get_last_invalidated():
    """Get the timestamp of the last widget data invalidation."""
    home = xbmcgui.Window(10000)
    val = home.getProperty('TMDbHelper.Widgets.LastInvalidated')
    try:
        return float(val) if val else 0.0
    except (ValueError, TypeError):
        return 0.0


STARTUP_CACHE_MAX_AGE_HOURS = 6
SWR_MAX_AGE = 6 * 3600  # a cache invalidated only by a background sync is still served (and rebuilt) for this long
INDEX_MAX_AGE = 24 * 3600  # widgets not opened for this long are no longer rebuilt in the background
INDEX_TOUCH_EVERY = 600


def prewarm_enabled():
    try:
        from tmdbhelper.lib.addon.plugin import get_setting
        return bool(get_setting('widget_prewarm'))
    except Exception:
        return False


def get_lists_invalidated():
    """Like get_hard_invalidated, for the saved season / episode / search lists only: a stop or a settings change does not set it (7.5.165)."""
    try:
        return float(xbmcgui.Window(10000).getProperty('TMDbHelper.Widgets.ListsInvalidated') or 0)
    except (ValueError, TypeError):
        return 0.0


def get_hard_invalidated():
    """Timestamp of the last invalidation that must NOT be served stale (the user changed something)."""
    val = xbmcgui.Window(10000).getProperty('TMDbHelper.Widgets.HardInvalidated')
    try:
        return float(val) if val else 0.0
    except (ValueError, TypeError):
        return 0.0


def caches_older_than(timestamp):
    """True if a widget cache the warmer keeps up (opened within INDEX_MAX_AGE) was built before this time (epoch seconds).
    Used with the newest watched time Trakt reports: such a cache still holds the watched counts (the badges) of before that viewing."""
    import time
    index = read_index() or {}
    now = time.time()
    for key, entry in index.items():
        if now - entry.get('used', 0) >= INDEX_MAX_AGE:
            continue
        try:
            if os.path.getmtime(_list_path(key)) < timestamp:
                return True
        except OSError:
            continue
    return False


def _index_path():
    return os.path.join(_get_cache_dir(), '_index.dat')  # not .json: the cleanups only touch *.json


def read_index():
    """{cache_key: {'ps': paramstring, 'used': timestamp}} of the widgets that were opened lately.
    {} if there is no index yet; None if it could not be read right now (another process is replacing it)."""
    from json import loads as json_loads
    path = _index_path()
    if not os.path.exists(path):
        return {}
    for attempt in range(4):
        try:
            with open(path, 'r', encoding='utf-8') as f:
                data = json_loads(f.read())
            if not isinstance(data, dict):
                return {}
            # Drop any random-list entry left over from before this fix (GitHub issue #19): the warmer must never
            # prewarm, save or index these, and an old file must not keep caches_older_than() seeing them as due.
            return {k: v for k, v in data.items() if not (isinstance(v, dict) and is_random_list(v.get('ps') or ''))}
        except Exception:
            import time
            time.sleep(0.03 * (attempt + 1))
    return None


def _write_atomic(path, text):
    """Whole file or nothing. Each writer has its own temp name (plugin calls run in parallel) and retries the
    replace: on Windows it fails while another process has the destination open."""
    import threading
    import time
    tmp = f'{path}.{os.getpid()}.{threading.get_ident()}.tmp'
    try:
        with (open(tmp, 'wb') if isinstance(text, bytes) else open(tmp, 'w', encoding='utf-8')) as f:
            f.write(text)
        for attempt in range(6):
            try:
                os.replace(tmp, path)
                return
            except PermissionError:
                if attempt == 5:
                    raise
                time.sleep(0.03 * (attempt + 1))
    finally:
        try:
            os.remove(tmp)  # only still there if the replace failed
        except OSError:
            pass


def cleanup_tmp(max_age=3600):
    """Remove temp files left by a writer that was killed in the middle of a write."""
    import time
    try:
        cache_dir = _get_cache_dir()
        for fname in os.listdir(cache_dir):
            fpath = os.path.join(cache_dir, fname)
            if fname.endswith('.tmp') and time.time() - os.path.getmtime(fpath) > max_age:
                os.remove(fpath)
    except OSError:
        pass


def forget(key):
    """Drop a widget whose rebuild came back empty: the next open is a normal miss instead of serving old items."""
    from json import dumps as json_dumps
    try:
        os.remove(_list_path(key))
    except OSError:
        pass
    index = read_index()
    if index and key in index:
        del index[key]
        try:
            _write_atomic(_index_path(), json_dumps(index))
        except Exception as exc:
            kodi_log(f'WidgetCache: index update failed: {exc}', 1)


def forget_row_sorts(same_row):
    """Sort by on a widget row: the row's other sorts leave the usage index, or each one tried would be rebuilt for a day.
    The files stay; the row's next load records itself again."""
    from json import dumps as json_dumps
    index = read_index()
    if not index:
        return
    keep = {k: v for k, v in index.items() if not same_row(v.get('ps') or '')}
    if len(keep) != len(index):
        try:
            _write_atomic(_index_path(), json_dumps(keep))
        except Exception as exc:
            kodi_log(f'WidgetCache: index update failed: {exc}', 1)


def note_used(paramstring, row=False):
    """Remember that this widget (or skin row) was opened (the service only rebuilds those used in the last 24 h)."""
    if not prewarm_enabled():
        return
    if is_random_list(paramstring):  # defensive: save_cache / the cache_state 'miss' path already keep these out
        return
    import time
    from json import dumps as json_dumps
    try:
        key = _get_cache_key(paramstring, row)
        now = time.time()
        index = read_index()
        if index is None:  # being replaced by another process right now: skip, the next hit records it
            return
        entry = index.get(key)
        if entry and entry.get('ps') == paramstring and now - entry.get('used', 0) < INDEX_TOUCH_EVERY:
            return
        index[key] = {'ps': paramstring, 'used': now, 'row': True} if row else {'ps': paramstring, 'used': now}
        index = {k: v for k, v in index.items() if now - v.get('used', 0) < INDEX_MAX_AGE}
        _write_atomic(_index_path(), json_dumps(index))
    except Exception as exc:
        kodi_log(f'WidgetCache: index update failed: {exc}', 1)


def reconcile_index(index):
    """The index holds each widget under the key it had when it was opened. A change of the settings the key is salted with
    (language, artwork options) gives the same widget a new key, so its old entry pointed at a file nobody reads any more and
    needed_warm() stayed True for it: the service kept rebuilding it (saved under the new key) and nudging the skins, round after
    round, until the entry aged out. Move each entry to its current key and drop the old file. Returns the index to use."""
    from json import dumps as json_dumps
    if not index:
        return index
    salts = {}
    fresh = {}
    stale = []
    for key, entry in index.items():
        paramstring = entry.get('ps') if isinstance(entry, dict) else None
        if not paramstring:
            fresh.setdefault(key, entry)
            continue
        row = bool(entry.get('row'))
        if row not in salts:
            salts[row] = _get_settings_salt(row)
        current = _get_cache_key(paramstring, row, salt=salts[row])
        if current != key:
            stale.append(key)
        known = fresh.get(current)
        if not known or entry.get('used', 0) > known.get('used', 0):
            fresh[current] = entry
    if not stale:
        return index
    for key in stale:
        if key not in fresh:  # an old key that is again the current one of another entry keeps its file
            try:
                os.remove(_list_path(key))
            except OSError:
                pass
    try:
        _write_atomic(_index_path(), json_dumps(fresh))
    except Exception as exc:
        kodi_log(f'WidgetCache: index update failed: {exc}', 1)
    return fresh


def needs_warm(key, entry):
    """True if a request for this widget now would not be a fresh hit."""
    return row_state(entry.get('ps') or '', bool(entry.get('row'))) != 'fresh'


# ---- Home rows (7.5.177): a widget or skin row is a list file (`<key>.lst`) that says when it was built, which titles it holds and whether it is
# personal. A change of the user is noted on disk (`rowfloor_*.dat`, the file time is the moment), so it also holds after a restart: a change of
# one title ends only the rows holding it and the personal rows; an unknown change ends all; a background sync ('soft') leaves rows stale.
ROW_FORMAT = 4
PERSONAL_ROW_START_MAX_AGE = 48 * 3600  # 7.5.185, same for a personal row without Hide watched
PUBLIC_ROW_START_MAX_AGE = 3 * 24 * 3600  # after a restart a public row this young is shown at once and built again in the background
ROW_FLOOR_SLACK = 0.05  # clock granularity only: the skin asks again within a second of a change
ROW_SINCE = 'TMDbHelper.Widgets.RowSince'  # first row looked at or saved in this Kodi session
PUBLIC_INFOS = frozenset((
    'popular', 'top_rated', 'upcoming', 'trending_day', 'trending_week', 'now_playing', 'airing_today', 'on_the_air', 'revenue_movies',
    'most_voted', 'similar', 'recommendations', 'stars_in_movies', 'stars_in_tvshows', 'stars_in_both', 'crew_in_movies', 'crew_in_tvshows',
    'crew_in_both', 'credits_in_both', 'cast', 'crew', 'trakt_trending', 'trakt_popular', 'trakt_mostplayed', 'trakt_mostviewers',
    'trakt_mostviewers_monthly', 'trakt_anticipated', 'trakt_boxoffice', 'asian_trending', 'asian_mostwatched', 'asian_movie_trending',
    'asian_movie_mostwatched', 'anime_season', 'anime_trending', 'anime_popular', 'anime_top100', 'anime_genre', 'discover'))


def row_is_personal(paramstring):
    """Personal unless known to be public (a new route counts as personal)."""
    if _info_of(paramstring) not in PUBLIC_INFOS:
        return True
    return any(i in paramstring for i in ('hidewatched=', 'filter_key=', 'exclude_key='))


def title_scope(pairs):
    """('tv:1', 'movie:2') for (tmdb_type, tmdb_id) entries; None when one of them is not a known title (then: every row)."""
    found = set()
    for tmdb_type, tmdb_id in pairs:
        if not str(tmdb_id or '').isdigit():
            return None
        if tmdb_type in ('tv', 'season', 'episode'):
            found.add(f'tv:{tmdb_id}')
        elif tmdb_type == 'movie':
            found.add(f'movie:{tmdb_id}')
        else:
            return None
    return tuple(sorted(found))


def item_titles(item):
    return title_scope([(getattr(item, 'tmdb_type', None), getattr(item, 'tmdb_id', None))])


def row_titles(items):
    """The titles a built row holds (before Hide Watched or a filter removes any), or None when one cannot be told."""
    found = set()
    for li in items:
        if not li:
            continue
        kind = li.infolabels.get('mediatype')
        ids = li.unique_ids or {}
        if kind in ('movie', 'tvshow'):
            tmdb_id, prefix = ids.get('tmdb'), 'movie' if kind == 'movie' else 'tv'
        elif kind in ('season', 'episode'):
            tmdb_id, prefix = ids.get('tvshow.tmdb'), 'tv'
        elif li.infoproperties.get('tmdb_type') == 'person' or li.infoproperties.get('specialsort'):
            continue  # a person or the next-page entry shows no mark
        else:
            return None
        if not str(tmdb_id or '').isdigit():
            return None
        found.add(f'{prefix}:{tmdb_id}')
    return sorted(found)


def _row_floor_path(name):
    return os.path.join(_get_cache_dir(), f'rowfloor_{name}.dat')


def note_row_change(soft=False, titles=None):
    """titles: what a change of the user touched (title_scope); () = only which titles a list holds (personal rows); None = not known."""
    import time
    names = ['soft'] if soft else ['hard'] if titles is None else ['personal'] + [t.replace(':', '_') for t in titles]
    try:
        for name in names:
            _write_atomic(_row_floor_path(name), str(time.time()))
    except Exception as exc:
        kodi_log(f'WidgetCache: change not noted: {exc}', 1)
        try:
            _write_atomic(_row_floor_path('hard'), str(time.time()))
        except Exception:
            pass


def _row_floors():
    floors = {}
    try:
        with os.scandir(_get_cache_dir()) as entries:
            for entry in entries:
                if entry.name.startswith('rowfloor_') and entry.name.endswith('.dat'):
                    floors[entry.name[9:-4]] = entry.stat().st_mtime
    except OSError:
        floors['hard'] = float('inf')  # cannot be told: show nothing saved
    return floors


def own_viewing(newest_time):
    """True when a title change noted here lies around that moment: the newest viewing Trakt holds is one this Kodi made."""
    return any(name.startswith(('tv_', 'movie_')) and newest_time - 120 <= when <= newest_time + 600 for name, when in _row_floors().items())


def _row_since(now):
    home = xbmcgui.Window(10000)
    since = home.getProperty(ROW_SINCE)
    if not since:
        home.setProperty(ROW_SINCE, str(now))
        return now
    return float(since)


def row_state(paramstring, row=False):
    """'fresh' (show), 'stale' (show; the service builds it again) or 'miss' (build)."""
    import time
    if is_random_list(paramstring):  # always a fresh pick (GitHub issue #19)
        return 'miss'
    data = _read_list_file(_list_path(_get_cache_key(paramstring, row)))
    if not data or data.get('rfmt') != ROW_FORMAT or not _has_items(data):
        return 'miss'
    now = time.time()
    since = _row_since(now)
    built = data.get('built') or 0
    age = now - built
    floors = _row_floors()

    def covered(name):
        return floors.get(name, 0) >= built - ROW_FLOOR_SLACK

    personal = data.get('personal', True)
    titles = data.get('titles')
    if covered('hard') or (personal and covered('personal')):
        return 'miss'
    if titles is None:
        if any(name.startswith(('tv_', 'movie_')) and covered(name) for name in floors):
            return 'miss'
    elif any(covered(t.replace(':', '_')) for t in titles):
        return 'miss'
    warm = prewarm_enabled()
    public = not personal and not data.get('hides')
    if covered('soft'):
        return 'stale' if warm and age < (PUBLIC_ROW_START_MAX_AGE if public else SWR_MAX_AGE) else 'miss'
    if built < since:  # saved in an earlier Kodi session
        if age < STARTUP_CACHE_MAX_AGE_HOURS * 3600:
            return 'fresh'
        # 7.5.185: a personal row that hides nothing is shown too, for a shorter time; a row that drops watched items never is
        limit = PUBLIC_ROW_START_MAX_AGE if public else 0 if data.get('hides') else PERSONAL_ROW_START_MAX_AGE
        return 'stale' if warm and age < limit else 'miss'
    if get_last_invalidated() > built and age > SWR_MAX_AGE:  # other titles changed and it is old: renew it
        return 'stale' if warm else 'miss'
    return 'fresh'


def cache_state(paramstring, row=False):
    return row_state(paramstring, row)


def is_cache_valid(paramstring, row=False):
    return row_state(paramstring, row) == 'fresh'


def _cached_listitems(data, trim=None, path_infolabel=False):
    """[(url, ListItem, is_folder)] from saved item data.
    trim: leave out properties no skin row shows (None: only under Bingie). path_infolabel: set infolabels 'path' as a built item has it."""
    from infotagger.listitem import ListItemInfoTag
    import xbmc
    if trim is None:
        trim = xbmc.getSkinDir() == _TRIM_SKIN
    kodi_items = []
    for ci in data['items']:
        li = xbmcgui.ListItem(label=ci.get('label', ''), label2=ci.get('label2', ''), path=ci.get('url', ''), offscreen=True)
        li.setArt(ci.get('art', {}))
        li.setProperties({
            str(k): str(v) for k, v in ci.get('infoproperties', {}).items()
            if v is not None and k not in ('ResumeTime', 'TotalTime') and not (trim and (k in _TRIM_PROPS or k.startswith(_TRIM_PREFIXES)))})  # the two times are set below with set_resume_point, as a fresh build does (the old property route is deprecated in Kodi)

        info_tag = ListItemInfoTag(li)
        info_tag.set_info(dict(ci.get('infolabels', {}), path=ci.get('url', '')) if path_infolabel else ci.get('infolabels', {}))
        info_tag.set_unique_ids(ci.get('unique_ids', {}), default_id='')  # '' is Kodi's own default; the infotagger's None default makes Kodi log a deprecation warning
        info_tag.set_cast([{k: v for k, v in i.items() if v is not None} for i in ci.get('cast', [])])  # older caches hold None thumbnails/roles; Kodi warns when an Actor gets None
        info_tag.set_stream_details(ci.get('stream_details', {}))

        # set_resume_point expects float values for ResumeTime/TotalTime
        # but save_cache stores all infoproperties as strings
        ip = ci.get('infoproperties', {})
        resume_point = {}
        for rk in ('ResumeTime', 'TotalTime'):
            rv = ip.get(rk)
            if rv is not None:
                try:
                    resume_point[rk] = float(rv)
                except (ValueError, TypeError):
                    pass
        if resume_point:
            info_tag.set_resume_point(resume_point)

        ctx = ci.get('context_menu')
        if ctx:
            li.addContextMenuItems(ctx)

        kodi_items.append((ci.get('url', ''), li, ci.get('is_folder', True)))

    return kodi_items


def load_cache(paramstring, handle, row=False, order='', genre=''):
    """Load cached widget items and add them to the Kodi directory listing.
    Returns True if cache was served, False if cache miss."""
    from xbmcplugin import addDirectoryItems, setPluginCategory, setContent, endOfDirectory

    cache_key = _get_cache_key(paramstring, row)
    data = _read_list_file(_list_path(cache_key))
    if not data or not _has_items(data):
        return False
    try:
        _unpack_items(data)
        if genre:  # Genre on a Trending-type row: the saved titles of that genre
            from tmdbhelper.lib.items.listgenre import filter_shown
            data['items'] = filter_shown(data['items'], genre, first_page='page=' not in paramstring)
        if order:  # Sort by on a Trending-type row: the saved titles, rearranged
            from tmdbhelper.lib.items.listsort import sort_shown
            data['items'] = sort_shown(data['items'], order)
        kodi_items = _cached_listitems(data)
    except Exception as exc:
        kodi_log(f'WidgetCache: saved row not usable: {exc}', 1)
        return False

    addDirectoryItems(handle, kodi_items)
    setPluginCategory(handle, data.get('plugin_category', ''))
    setContent(handle, data.get('container_content', ''))
    endOfDirectory(handle, updateListing=False)

    kodi_log(f'WidgetCache: HIT for {cache_key} ({len(kodi_items)} items)', 2)
    return True


def _serialize_items(items):
    cached_items = []
    for li in items:
        if not li:
            continue
        try:
            ci = {
                'url': li.get_url(),
                'is_folder': li.is_folder,
                'label': li.label or '',
                'label2': li.label2 or '',
                'infolabels': li.infolabels or {},
                'art': li.set_art_fallbacks() if hasattr(li, 'set_art_fallbacks') else li.art or {},
                'infoproperties': {str(k): str(v) for k, v in (li.infoproperties or {}).items() if v is not None},
                'unique_ids': li.unique_ids or {},
                'cast': li.cast or [],
                'stream_details': li.stream_details or {},
                'context_menu': li.context_menu or [],
            }
            cached_items.append(ci)
        except Exception as exc:
            kodi_log(f'WidgetCache: Failed to serialize item: {exc}', 1)
            continue

    return cached_items


def _kodi_closing():
    """True once Kodi is shutting down (Home pressed on Android, Quit). A list built while the services and databases are closing
    can come back short (Shield 2026-12-06: In Progress saved 1 show of 4 four seconds after Kodi was destroyed), and a cache
    holds whatever it was given until the next invalidation, so nothing is saved then: the earlier cache stays."""
    import xbmc
    try:
        return xbmc.Monitor().abortRequested()
    except Exception:
        return False


def save_cache(paramstring, items, plugin_category='', container_content='', touch=True, row=False, built=None, titles=None, hides=False):
    """Save built widget items to cache after the full pipeline has run.
    touch=False: rebuilt by the service, so it does not count as the user opening the widget.
    row=True: a plain list the skin shows as a row (see is_skin_row)."""
    import time

    if not items:
        return

    if is_random_list(paramstring):  # never saved: a saved pick would be replayed, defeating the randomisation (GitHub issue #19)
        return

    if _kodi_closing():
        kodi_log(f'WidgetCache: not saved, Kodi is closing ({len(items)} items built)', 1)
        return

    cache_key = _get_cache_key(paramstring, row)

    cached_items = _serialize_items(items)

    if not cached_items:
        return

    data = {
        'items': cached_items,
        'plugin_category': plugin_category,
        'container_content': container_content,
        'rfmt': ROW_FORMAT,
        'built': built or time.time(),  # the START of the build: a change made during it ends the row
        'ps': paramstring,
        'personal': row_is_personal(paramstring),
        'hides': bool(hides),
        'titles': titles,
    }

    try:
        _row_since(data['built'])
        _write_list(cache_key, data)  # whole file or nothing: a reader never sees a half-written cache
        if touch:
            note_used(paramstring, row)
        kodi_log(f'WidgetCache: SAVED {cache_key} ({len(cached_items)} items)', 2)
    except Exception as exc:
        kodi_log(f'WidgetCache: Failed to save: {exc}', 1)


SKIN_ROWS_FILE = '_skinrows.dat'  # not .json: the cleanups only touch *.json
REGEX_SKIN_PLUGIN_PATH = r'<setting id="[^"]*"[^>]*>\s*(plugin://plugin\.video\.themoviedb\.helper/?\?[^<]+?)\s*</setting>'


def rowcache_enabled():
    try:
        from tmdbhelper.lib.addon.plugin import get_setting
        return bool(get_setting('rowcache'))
    except Exception:
        return False


def seed_enabled():
    try:
        from tmdbhelper.lib.addon.plugin import get_setting
        return bool(get_setting('widget_prewarm_skin'))
    except Exception:
        return False


def strip_reload(paramstring):
    """The paramstring without its reload= parameter (the skin changes it to make a row refresh)."""
    return '&'.join(i for i in paramstring.split('&') if i and not i.startswith('reload='))


def is_random_list(paramstring):
    """A list that picks anew on every build (the Randomised menu's random_* routes, or a list sorted / paged at random):
    never saved, served or rebuilt by the widget cache, so each widget / row request picks again (GitHub issue #19).
    The same test as container._stamp_watched (7.5.151)."""
    parts = dict(i.split('=', 1) for i in (paramstring or '').split('&') if '=' in i)
    if parts.get('info', '').startswith('random'):
        return True
    return 'random' in (parts.get('sort_by'), parts.get('sort_how'), parts.get('page'), parts.get('list_sort'))


def cacheable_info(info):
    """Only plain read-only list routes: never a menu, a search, a prompt or an action (the service builds these
    without a window, a prompt there would hang it)."""
    if not info or info.startswith('dir_') or 'search' in info or info == 'discover':
        return False
    try:
        from tmdbhelper.lib.items.container import BLANK_MENUS, EMPTY_NO_NOTICE
        from tmdbhelper.lib.items.routes import ALL_ROUTES
    except Exception:
        return False
    if info in BLANK_MENUS or info in EMPTY_NO_NOTICE:
        return False
    return any(info in routes for routes in ALL_ROUTES)


def _skin_settings_path():
    import xbmc
    skin = xbmc.getSkinDir()
    return skin, xbmcvfs.translatePath(f'special://profile/addon_data/{skin}/settings.xml')


def _info_of(paramstring):
    for part in paramstring.split('&'):
        if part.startswith('info='):
            return part[5:]
    return ''


def scan_skin_paths(settings_path):
    """(rows, widgets): the TMDb Helper paths the active skin stores in its settings, as paramstrings.
    widgets = widget=true paths (cached as widgets), rows = every other plain list route."""
    from html import unescape
    try:
        with open(settings_path, 'r', encoding='utf-8', errors='replace') as f:
            text = f.read()
    except OSError:
        return [], []
    rows, widgets = [], []
    for raw in re.findall(REGEX_SKIN_PLUGIN_PATH, text):
        paramstring = unescape(raw).split('?', 1)[1]
        if not cacheable_info(_info_of(paramstring)):
            continue
        is_widget = 'widget=true' in [i.lower() for i in paramstring.split('&')]
        target = widgets if is_widget else rows
        if strip_reload(paramstring) not in [strip_reload(i) for i in target]:
            target.append(paramstring)
    return rows, widgets


def read_skin_rows():
    from json import loads as json_loads
    try:
        with open(os.path.join(_get_cache_dir(), SKIN_ROWS_FILE), 'r', encoding='utf-8') as f:
            data = json_loads(f.read())
        return data if isinstance(data, dict) else None
    except Exception:
        return None


def publish_skin_rows():
    """Service: keep SKIN_ROWS_FILE in step with the active skin's settings (rewritten only when they changed)
    so a plugin call never has to parse the skin's settings file."""
    from json import dumps as json_dumps
    skin, path = _skin_settings_path()
    try:
        mtime = os.path.getmtime(path)
    except OSError:
        mtime = 0.0
    current = read_skin_rows()
    if current and current.get('skin') == skin and current.get('mtime') == mtime:
        return current
    rows, widgets = scan_skin_paths(path)
    data = {'skin': skin, 'mtime': mtime, 'rows': rows, 'widgets': widgets}
    try:
        _write_atomic(os.path.join(_get_cache_dir(), SKIN_ROWS_FILE), json_dumps(data))
    except Exception as exc:
        kodi_log(f'WidgetCache: skin rows not published: {exc}', 1)
    return data


def is_skin_row(paramstring, info):
    """True for a plain list the active skin shows as a row (a hub row, a banner): its path is stored in the skin's
    settings, it is a read-only list route, and the caller checked it is not opened from the library window."""
    if not rowcache_enabled() or not cacheable_info(info):
        return False
    data = read_skin_rows()
    if not data:
        return False
    try:
        import xbmc
        if data.get('skin') != xbmc.getSkinDir():
            return False
    except Exception:
        return False
    target = strip_reload(paramstring)
    return any(strip_reload(i) == target for i in data.get('rows', []))


def seed_entries():
    """[(paramstring, row)] of every list the skin could show, for the service to pre-build."""
    from tmdbhelper.lib.items.listsort import row_paramstring
    data = read_skin_rows() or {}
    return [(row_paramstring(i), False) for i in data.get('widgets', [])] + [(row_paramstring(i), True) for i in data.get('rows', [])]


def seed_needs_warm(paramstring, row):
    """Seeds are built only when there is no cache or it is older than the startup limit: after a sync the pages the
    user actually uses are rebuilt through the usage index, the others are not touched."""
    import time
    if is_random_list(paramstring):  # never prewarmed: a saved pick would be replayed (GitHub issue #19)
        return False
    data = _read_list_file(_list_path(_get_cache_key(paramstring, row)))
    if not data or data.get('rfmt') != ROW_FORMAT:
        return True
    public = not data.get('personal', True) and not data.get('hides')  # the limits row_state shows a saved row by
    return time.time() - (data.get('built') or 0) >= (PUBLIC_ROW_START_MAX_AGE if public else STARTUP_CACHE_MAX_AGE_HOURS * 3600)


# ---- Episode list cache (7.5.115): the season episode lists a user moves between (Bingie's Seasons view, a show's season folders).
# 7.5.153 (GitHub issue #22): kept on disk across Kodi restarts until something forces a change: a change made in the add-on or in Kodi's video database
# (drop_eplists, also written to the floor file so a restart still knows), a settings change (the key), a new add-on version, the end of the list's life
# (`_eplist_life`: an ended show 30 days; a show still airing until its next air date, at most 14 days; otherwise the day it was built), or a changed
# "last activities" answer of a watch service (compared by content, `_activity_fp`). A saved list is shown only after that check, so it is never less
# right than a fresh build. Not in the widget index; the service builds again only the ones a drop or new marks ended (rebuild_lost_list). Expired files are removed once every 24 hours
# (`run_eplist_cleanup`, cronjob); the cronjob's age-based widget cache cleanup skips `ep_*.json`.
EPLIST_SAME_DAY_MAX_AGE = 24 * 3600  # no longer life can be given (no next air date known): the day it was built, at most 24 h
EPLIST_AIRING_MAX_AGE = 14 * 24 * 3600  # a show still airing: until its next air date, but no longer than this
EPLIST_ENDED_MAX_AGE = 30 * 24 * 3600  # an ended show whose episodes all aired; also the hard ceiling for any saved value
EPLIST_QUIET_MAX_AGE = 7 * 24 * 3600  # 7.5.175: a running show's newest season / season list when no next air date exists at all
EPLIST_CLEANUP_FILE = 'eplist_cleanup.dat'  # its modification time = last cleanup run (not .json: the cleanups only touch *.json)
EPLIST_CLEANUP_EVERY = 24 * 3600
EPLIST_FLOOR_FILE = 'eplist_floor.dat'  # time of the last drop_eplists / hard reload: no list saved before it is shown, also after a restart (not .json: the cleanups only touch *.json)
EPLIST_SINCE = 'TMDbHelper.EpList.Since'  # first episode list request of this Kodi session: older files are not used
EPLIST_DROPPED = 'TMDbHelper.EpList.Dropped'  # no list built before this time is shown (drop_eplists)
SHOW_DROPPED = 'TMDbHelper.EpList.ShowDropped'  # lists of one show were dropped (Kodi's kept lists look again on Back)
EPLIST_LATEST = 'TMDbHelper.EpList.Latest'  # token of the newest episode list request: an older pre-warm gives up
_ACTIVITY_PROPS = ('TraktNewSyncLastActivities', 'MDbList.LastActivities', 'Simkl.LastActivities', 'WeTrakr.LastActivities')
_ACTIVITY_SERVICES = ('trakt', 'mdblist', 'simkl', 'wetrakr')  # same order as _ACTIVITY_PROPS
NO_ANSWER = 'TMDbHelper.EpList.NoAnswer.'  # + service: time of the last ask that brought no answer
NO_ANSWER_FOR = 60  # seconds in which such a service is not asked again for a saved list
_ASKED = {}  # paramstring: how the list uses each service, between eplist_needs_presync and load_eplist_cache of one request


def eplist_enabled():
    return rowcache_enabled()


def _home_float(name):
    try:
        return float(xbmcgui.Window(10000).getProperty(name) or 0)
    except (ValueError, TypeError):
        return 0.0


WATCH_STAMP_PROPERTY = 'WatchStamp'  # 7.5.151: Container.Property(WatchStamp) = build start of a TV show / season list that Kodi keeps for Back


def watch_changed_since(stamp):
    """ True when watch data may have changed after `stamp` (a WatchStamp): a sync or a mark (LastInvalidated), a change of the user
    (HardInvalidated) or a dropped episode / season list (a stop, Kodi's own database, the bridge). """
    try:
        built = float(stamp)
    except (TypeError, ValueError):
        return False
    return built < max(get_last_invalidated(), get_hard_invalidated(), _home_float(EPLIST_DROPPED), _home_float(SEASONS_DROPPED), _home_float(SHOW_DROPPED))


# ---- 7.5.131: the season list of a show (info=seasons) is saved the same way, with a "stop window".
# Pressing Back after a video starts the list again at once, before the watch services have synced. For that moment a copy built before the
# video is shown (Kodi keeps no saved copy of it, GitHub issue #15), and the post-stop reload rebuilds it ONCE, after the sync (player.py).
EPLIST_INFOS = ('episodes', 'seasons')
SEASONS_DROPPED = 'TMDbHelper.EpList.SeasonsDropped'  # no season list built before this time is shown (a stop leaves it, the reload drops it)
PLAY_AT = 'TMDbHelper.EpList.PlayAt'  # a video started: the stop window opens (a copy built before it may be shown from the Back on)
STOP_AT = 'TMDbHelper.EpList.StopAt'  # the video stopped (first stop since PLAY_AT)
RELOADED = 'TMDbHelper.EpList.Reloaded'  # the post-stop reload ran: the window is closed
STALE_SERVED = 'TMDbHelper.EpList.StaleServed'  # a copy from before the video was shown inside the window: one rebuild must follow
STOP_GRACE = 180  # seconds after the stop the window stays open without a reload (the same time ReloadGate drops a hung hold)


def _show_floor_path(tmdb_id, part=''):
    """part: '' = every list of the show, a season number = that season's episode list, 'list' = the season list and lists of no known season."""
    return os.path.join(_get_cache_dir(), f'epfloor_{tmdb_id}{"_" + part if part else ""}.dat')


def _show_floor(tmdb_id, stamp='t', part=''):
    """'t' = the last drop of these lists; 's' = the last one that also ended the saved season list (not a video stop inside its window)."""
    from json import loads as json_loads
    try:
        with open(_show_floor_path(tmdb_id, part), 'r', encoding='utf-8') as f:
            return float(json_loads(f.read()).get(stamp) or 0)
    except Exception:
        return 0.0


def _season_number(value):
    """A real season number as text, else '' (0 is what the scrobblers hold for "not known", so specials count as not known too)."""
    try:
        number = int(value)
    except (TypeError, ValueError):
        return ''
    return str(number) if number > 0 else ''


def lists_scope(pairs, real=True):
    """Which saved lists a played item touches, from (tmdb_type, tmdb_id[, season]) entries: a tuple of 'show' (all its lists) or
    'show:season' (that season) (() = none, a movie or a short clip) or None = not known, so all of them."""
    entries = [(p[0], str(p[1] or ''), _season_number(p[2]) if len(p) > 2 else '') for p in pairs if p[1]]
    found = [(i, s) for t, i, s in entries if t in ('tv', 'season', 'episode') and i.isdigit()]
    whole = {i for i, s in found if not s}  # one entry without a season: the whole show
    shows = tuple(sorted(whole | {f'{i}:{s}' for i, s in found if i not in whole}))
    if shows:
        return shows
    if any(t == 'movie' for t, _, _ in entries):
        return ()
    return None if real else ()


def item_scope(item):
    """lists_scope of a menu entry (it has tmdb_type and tmdb_id)."""
    return lists_scope([(getattr(item, 'tmdb_type', None), getattr(item, 'tmdb_id', None), getattr(item, 'season', None))])


def drop_eplists(keep_seasons=False, shows=None):
    """Something an episode list shows may have changed: nothing built before now is shown again.
    keep_seasons: a video stop, season lists stay for the stop window (the post-stop reload drops them).
    shows: only the lists of these shows (lists_scope); None = of every show."""
    import time
    from json import dumps as json_dumps
    home = xbmcgui.Window(10000)
    now = str(time.time())
    kodi_log(f'EpList: dropped ({"all" if shows is None else "shows " + ",".join(shows) if shows else "nothing"})', 2)
    if shows is not None:
        try:
            for entry in shows:
                tmdb_id, _, season = entry.partition(':')
                stamp = time.time()
                part = 'list' if season else ''
                if season:
                    _write_atomic(_show_floor_path(tmdb_id, season), json_dumps({'t': stamp}))
                _write_atomic(_show_floor_path(tmdb_id, part), json_dumps({'t': stamp, 's': _show_floor(tmdb_id, 's', part) if keep_seasons else stamp}))
            if shows:
                home.setProperty(SHOW_DROPPED, now)
            return
        except Exception as exc:
            kodi_log(f'EpList: show floor not written, dropping all: {exc}', 1)
    home.setProperty(EPLIST_DROPPED, now)
    if not keep_seasons:
        home.setProperty(SEASONS_DROPPED, now)
    persist_eplist_floor()  # 7.5.153: a list saved before this moment is not shown after a restart either


def stop_window_open():
    """True from a video start until the post-stop reload ran, or STOP_GRACE seconds after the stop when none ran."""
    import time
    play, stop, reloaded = _home_float(PLAY_AT), _home_float(STOP_AT), _home_float(RELOADED)
    if not play or reloaded >= play:
        return False
    return stop < play or time.time() - stop < STOP_GRACE


def note_play_start():
    """A video started: the window opens (a start while one is open moves it on)."""
    import time
    xbmcgui.Window(10000).setProperty(PLAY_AT, str(time.time()))


def note_play_stop():
    """A video stopped. True when the window is open (the season lists were kept): the caller then owes the reload or the guard."""
    import time
    if not stop_window_open():
        return False
    if _home_float(STOP_AT) < _home_float(PLAY_AT):  # the first stop since the start wins
        xbmcgui.Window(10000).setProperty(STOP_AT, str(time.time()))
    return True


def ask_services_again():
    """A video nobody could identify was played: another add-on may have marked it. The saved answers of the services are forgotten, so the next list
    asks them, brings the local marks up to date and drops only the lists whose marks moved."""
    from jurialmunkey.window import get_property
    for name, service in zip(_ACTIVITY_PROPS, _ACTIVITY_SERVICES):
        get_property(name, clear_property=True)
        xbmcgui.Window(10000).clearProperty(NO_ANSWER + service)
    kodi_log('EpList: video not identified, lists kept, services are asked again', 2)


def drop_played(shows, keep_seasons=False):
    """drop_eplists for a played video. None (not identified) keeps the lists and has the services asked again."""
    if shows is None:
        ask_services_again()
        shows = ()
    drop_eplists(keep_seasons=keep_seasons, shows=shows)


def note_post_stop_reload(shows=None):
    """The post-stop reload (or the guard) runs: the played show's lists built before now are dropped and the window is closed."""
    import time
    drop_played(shows)
    xbmcgui.Window(10000).setProperty(RELOADED, str(time.time()))


def note_reload(shows=None):
    """A list reload is asked for. True after a stop (every saved list dropped, the window closed). False while the video still plays
    (a service reloading mid-play): episode lists are dropped, the season lists and the window stay for the stop."""
    if stop_window_open() and _home_float(STOP_AT) < _home_float(PLAY_AT):
        drop_played(shows, keep_seasons=True)
        return False
    note_post_stop_reload(shows)
    return True


def stale_served_since(moment):
    return bool(moment) and _home_float(STALE_SERVED) >= moment


def _strip_stamps(paramstring):
    """Without reload= and lreload= (the reload stamp a season item's path carries so Bingie loads its episodes again): a stamp is not part of
    what the list is, so it must not be part of the saved file's name (7.5.165)."""
    return '&'.join(i for i in strip_reload(paramstring).split('&') if not i.startswith('lreload='))


# settings the add-on writes by itself (sign-in data, renewals, bookkeeping): they change nothing a list shows
_VOLATILE_SETTING = re.compile(r'token|apikey|clientkey|clientid|expires|_access|_owner|^last_|userslug|userlist|legacy|auth_version'
                               r'|^default_player|players_url|provider_allowlist|^monitor_|reuselanguageinvoker|^artmgr_|_app_id|scrobbl|^cross_sync')


def settings_state():
    """A short hash of the add-on's settings, part of every saved list's name (7.5.165): a list built under other settings is another file, and
    switching back finds the first one again, so a settings change no longer throws every list away."""
    try:
        with open(xbmcvfs.translatePath('special://profile/addon_data/plugin.video.themoviedb.helper/settings.xml'), 'r', encoding='utf-8') as f:
            found = re.findall(r'<setting id="([^"]+)"([^>]*?)(?:/>|>([^<]*)</setting>)', f.read())
        text = '\n'.join(sorted(f'{k}={v}' for k, attrs, v in found if 'default="true"' not in attrs and not _VOLATILE_SETTING.search(k)))  # defaults left out: an update adds settings
    except OSError:
        text = ''  # no file yet: every setting is at its default
    return hashlib.md5(text.encode('utf-8')).hexdigest()[:8]


def eplist_key(paramstring, salt=None):
    clean = '&'.join(sorted(_strip_stamps(paramstring).split('&')))  # the same list asked with another parameter order
    return 'ep_' + _get_cache_key(clean, row=True, salt=salt or eplist_salt())


def eplist_salt():
    """The part of a saved list's name that says which settings it was built under."""
    return _get_settings_salt(True) + '|eplist|' + settings_state()


def note_eplist_request(paramstring):
    """Called for every episode list the user (or a skin) asks for. Returns the token the pre-warm checks."""
    import time
    home = xbmcgui.Window(10000)
    now = time.time()
    if not home.getProperty(EPLIST_SINCE):
        home.setProperty(EPLIST_SINCE, str(now))
    token = f'{now}|{paramstring}'
    home.setProperty(EPLIST_LATEST, token)
    return token


def eplist_still_latest(token, wait=0.0):
    """False once another episode list was asked for, a video plays or Kodi shuts down; waits up to `wait` seconds first."""
    import time
    import xbmc
    home = xbmcgui.Window(10000)
    monitor = xbmc.Monitor()
    end = time.time() + wait
    while True:
        if home.getProperty(EPLIST_LATEST) != token or xbmc.Player().isPlayingVideo():
            return False
        if time.time() >= end:
            return not monitor.abortRequested()
        if monitor.waitForAbort(0.1):
            return False


EPLIST_BUILDING = 'TMDbHelper.EpList.Building.'  # + eplist_key: start time of a pre-warm that is building this list now
EPLIST_JOIN_MAX = 8.0  # seconds a request waits for that pre-warm at most, then it builds the list itself
EPLIST_CLAIM_MAX = 20.0  # a mark older than this is left over (the script was killed) and is ignored


def _eplist_building(name):
    import time
    started = _home_float(name)
    return bool(started) and 0 <= time.time() - started < EPLIST_CLAIM_MAX


def claim_eplist(paramstring):
    """A pre-warm marks the list it is about to build. '' when another one is building it already. Always release_eplist() it."""
    import time
    name = EPLIST_BUILDING + eplist_key(paramstring)
    if _eplist_building(name):
        return ''
    xbmcgui.Window(10000).setProperty(name, str(time.time()))
    return name


def release_eplist(name):
    xbmcgui.Window(10000).clearProperty(name)


def join_eplist_build(paramstring):
    """7.5.163: the season asked for is being pre-warmed right now: wait for that instead of building it a second time beside it."""
    import time
    import xbmc
    name = EPLIST_BUILDING + eplist_key(paramstring)
    if not _eplist_building(name):
        return
    monitor, started = xbmc.Monitor(), time.time()
    while _eplist_building(name) and time.time() - started < EPLIST_JOIN_MAX:
        if monitor.waitForAbort(0.05):
            return
    kodi_log(f'EpList: joined the pre-warm of this list ({time.time() - started:.2f} s, {"not finished" if _eplist_building(name) else "finished"})', 2)


def activity_snapshot():
    from jurialmunkey.window import get_property
    return [get_property(name) or '' for name in _ACTIVITY_PROPS]


# fields of a "last activities" answer that change on every fetch without any data having moved (seen live 2026-12-20: Trakt and Simkl answered
# identically after a restart; MDBList sent a new server_time, WeTrakr a new journal_visible_until)
_ACTIVITY_FP_SKIP = ('expiry', 'server_time', 'journal_visible_until')


def _fp_clean(obj):
    if isinstance(obj, dict):
        return {k: _fp_clean(v) for k, v in obj.items() if k not in _ACTIVITY_FP_SKIP}
    if isinstance(obj, list):
        return [_fp_clean(v) for v in obj]
    return obj


# the stamps of each answer that move when a watched mark or a resume point changes (the ones the local sync itself reacts to)
_ACTIVITY_FIELDS = {
    'trakt': ('episodes.watched_at', 'episodes.paused_at'),
    'mdblist': ('watched_at', 'episode_watched_at', 'season_watched_at', 'journal_at', 'paused_at', 'episode_paused_at'),
    'simkl': ('movies.completed', 'movies.all', 'movies.rated_at', 'tv_shows.all', 'tv_shows.rated_at', 'anime.all', 'anime.rated_at'),
    'wetrakr': tuple(f'{kind}.{key}' for kind in ('movies', 'shows', 'episodes')
                     for key in ('last_tracking_watched_at', 'last_tracking_removed_at', 'last_playback_at')),
}


def _relevant(data, service):
    """Only the fields of _ACTIVITY_FIELDS; the whole answer when it has none of them (an unknown shape must still count)."""
    found = {}
    for path in _ACTIVITY_FIELDS.get(service, ()):
        node = data
        for part in path.split('.'):
            node = node.get(part) if isinstance(node, dict) else None
        if node is not None:
            found[path] = node
    return found or data


def _activity_fp(value, service=None):
    """What a service's "last activities" answer says about marks and resume points. '' for no answer."""
    from json import loads as json_loads, dumps as json_dumps
    try:
        return hashlib.md5(json_dumps(_relevant(_fp_clean(json_loads(value)), service), sort_keys=True).encode('utf-8')).hexdigest()[:16] if value else ''
    except Exception:
        return ''


def activity_uses(info):
    """How a season / episode list uses each service (order of _ACTIVITY_PROPS): 'off' = switched off, the list shows nothing of it; 'asked' = the
    pre-sync of a list build asks it (items/trakt.py, mdblist.py, simkl.py, wetrakr.py: pre_sync); 'idle' = on, but the pre-sync does not ask it.
    7.5.163 (GitHub issue #22): something else (a home widget) may ask a service in one Kodi session and not in the next."""
    from tmdbhelper.lib.addon.plugin import get_setting
    uses = []
    for name in _ACTIVITY_SERVICES:
        if not get_setting(f'service_{name}'):
            uses.append('off')
        elif get_setting(f'{name}_watchedindicators') or (
                get_setting(f'{name}_playprogress') and (name in ('simkl', 'wetrakr') or info != 'seasons')):
            uses.append('asked')
        else:
            uses.append('idle')
    return uses


def activity_fps(uses=None):
    """uses: activity_uses() of the list; a service that is off gives ''."""
    fps = [_activity_fp(i, name) for i, name in zip(activity_snapshot(), _ACTIVITY_SERVICES)]
    return ['' if use == 'off' else fp for fp, use in zip(fps, uses)] if uses else fps


def signed_in():
    """Is there a sign-in for each service (order of _ACTIVITY_SERVICES)? The same rules as items/<service>.py; nothing is asked. None = not readable."""
    from tmdbhelper.lib.addon.plugin import get_setting
    try:
        text = {k: str(get_setting(k, 'str') or '').strip() for k in (
            'trakt_token', 'mdblist_token', 'mdblist_apikey', 'simkl_token', 'wetrakr_token', 'wetrakr_refresh_token')}
    except Exception:
        return None
    return ['access_token' in text['trakt_token'], bool(text['mdblist_token'] or text['mdblist_apikey']),
            bool(text['simkl_token']), bool(text['wetrakr_token'] or text['wetrakr_refresh_token'])]


def _drawn_services(container, uses):
    """For each service: did this build draw from its local copy? (False: signed out, or a sign-in that could not be renewed.) None = not known."""
    drawn = []
    for name, use in zip(_ACTIVITY_SERVICES, uses):
        playdata = getattr(container, f'{name}_playdata', None) if use == 'asked' else None  # not asked: not touched
        drawn.append(None if playdata is None else bool(getattr(playdata, f'{name}_syncdata', None)))
    return drawn


def _saved_signed(data, index):
    signed = data.get('signed')
    return signed[index] if isinstance(signed, list) and len(signed) == len(_ACTIVITY_SERVICES) else None


def _no_answer(service, value):
    """True when this service was just asked and gave no current answer: do not ask it again yet."""
    import time
    return (not value or _activity_expired(value)) and 0 <= time.time() - _home_float(NO_ANSWER + service) < NO_ANSWER_FOR


def _note_no_answer(uses):
    """The services this list asks were just asked: one that still has no current answer is not asked again for NO_ANSWER_FOR seconds."""
    import time
    from jurialmunkey.window import get_property
    for name, service, use in zip(_ACTIVITY_PROPS, _ACTIVITY_SERVICES, uses):
        if use != 'asked':
            continue
        value = get_property(name) or ''
        if not value or _activity_expired(value):
            xbmcgui.Window(10000).setProperty(NO_ANSWER + service, str(time.time()))


def _service_reason(data, index, before, after, signed):
    """'' = the show's marks decide, else why the list ends: signed out, signed in since, or not known. signed = signed_in().
    7.5.181: no answer (request limit, outage, no connection) is not a sign-out."""
    service, then = _ACTIVITY_SERVICES[index], _saved_signed(data, index)
    if bool(before) != bool(after):
        if then is None and (before or service in (data.get('paused') or ())):
            then = True  # saved before 7.5.181: it had an answer, or was only paused
        if then is None or signed is None:
            return f'activities:{_ACTIVITY_PROPS[index]}'
    if signed is None or then is None:
        return ''
    if then and not signed[index]:
        return f'signed-out:{service}'
    if not then and signed[index] and after:
        return f'signed-in:{service}'  # built without this service's marks
    return ''


# (service, module, class, database file, resume point column) of each local copy of the marks
_MARK_DBS = (
    ('trakt', 'trakt', 'SyncDataBase', 'TraktSync_v2.db', 'playback_progress'),
    ('mdblist', 'mdblist', 'MDbListSyncDataBase', 'MDbListSync.db', 'paused_progress'),
    ('simkl', 'simkl', 'SimklSyncDataBase', 'SimklSync.db', 'paused_progress'),
    ('wetrakr', 'wetrakr', 'WeTrakrSyncDataBase', 'WeTrakrSync.db', 'paused_progress'),
)


def _simkl_show_mark_used(get_setting):
    """The same rule as items/simkl.py get_playcount: Simkl episode ticks count only when Trakt and MDBList show none."""
    return not any(get_setting(f'service_{name}') and get_setting(f'{name}_watchedindicators') for name in ('trakt', 'mdblist'))


def marks_fp(tmdb_id, info, season=''):
    """What the local copies of the services say about ONE show, as far as an episode / season list draws it: a list per service ('' = draws
    nothing of it). Equal = a fresh build would show the same marks and resume points, whatever changed elsewhere on the account.
    None when it cannot be read (then nothing may be assumed)."""
    from importlib import import_module
    from json import dumps as json_dumps
    from tmdbhelper.lib.addon.plugin import get_setting
    if not str(tmdb_id or '').isdigit():
        return None
    show = f'tv.{tmdb_id}'
    result = []
    try:
        for service, module, name, filename, resume in _MARK_DBS:
            columns = []
            if get_setting(f'service_{service}'):
                if get_setting(f'{service}_watchedindicators'):
                    columns += ['plays', 'watched_episodes'] + (['aired_episodes'] if service == 'trakt' else [])
                if info != 'seasons' and get_setting(f'{service}_playprogress'):
                    columns.append(resume)
            if not columns:
                result.append('')
                continue
            database = getattr(import_module(f'tmdbhelper.lib.api.{module}.sync.database'), name)(filename=filename)
            database.migrate_columns()
            if season:  # an episode row draws only its own row: the other seasons' marks cannot change this list
                rows = database.get_list_values(keys=['id'] + columns, values=(f'{show}.{season}.', f'{show}.{season}/'), conditions='id>=? AND id<?')
            else:
                rows = database.get_list_values(keys=['id'] + columns, values=(show, f'{show}.', f'{show}/'), conditions='id=? OR (id>=? AND id<?)')
            if rows is None:
                return None
            if season and service == 'simkl' and 'plays' in columns and _simkl_show_mark_used(get_setting):
                # an episode with no mark of its own is drawn as watched from the show's row (items/simkl.py _episode_of_completed_show)
                show_rows = database.get_list_values(keys=['id'] + columns, values=(show,), conditions='id=?')
                if show_rows is None:
                    return None
                plays = columns.index('plays') + 1
                rows = list(rows) + [r for r in show_rows if list(r)[plays]]
            kept = []
            for row in rows:
                values = list(row)
                # nothing stored is the same as no row; an explicit 0 plays of Simkl means "unwatched" and counts
                if any(v not in (None, '') and (v != 0 or (service == 'simkl' and c == 'plays')) for c, v in zip(columns, values[1:])):
                    kept.append([str(v) for v in values])
            result.append(hashlib.md5(json_dumps(sorted(kept)).encode('utf-8')).hexdigest()[:16])
    except Exception as exc:
        kodi_log(f'EpList: marks of the show not read: {exc}', 1)
        return None
    return result


def activities_need_refresh(data):
    """True when a service this list was built with has no current answer here (a new Kodi session, or the answer expired): the services must be
    asked again (the same calls a build makes first) before the saved list can be compared with them."""
    from jurialmunkey.window import get_property
    from tmdbhelper.lib.addon.api_limit import blocked_until
    for index, (saved, name, use, service) in enumerate(zip(data.get('activity_fp') or [], _ACTIVITY_PROPS, activity_uses(data.get('info')), _ACTIVITY_SERVICES)):
        then = _saved_signed(data, index)  # False = built without this service's marks: ask it once there is a sign-in
        back = not saved and (service in (data.get('paused') or ()) or then or (then is False and (signed_in() or [False] * 4)[index])) and not blocked_until(service)
        if not (saved or back) or use != 'asked':
            continue
        now = get_property(name) or ''
        if _no_answer(service, now):
            continue
        if not now or _activity_expired(now):
            return True
    return False


# What a saved season / episode / search list holds. Raise it when an update changes that (items, labels, art, paths, context
# menus, stored fields, a setting's default), so the old lists are built again. Otherwise leave it: saved lists then stay through updates.
LIST_FORMAT = 1


def _eplist_day():
    import time
    return time.strftime('%Y-%m-%d')


def _floor_path():
    return os.path.join(_get_cache_dir(), EPLIST_FLOOR_FILE)


def persist_eplist_floor():
    """Something a saved list shows may have changed: no list saved before now is shown, also after a restart (the Home properties are gone by then)."""
    import time
    from json import dumps as json_dumps
    try:
        _write_atomic(_floor_path(), json_dumps({'t': time.time()}))
    except Exception as exc:
        kodi_log(f'EpList: floor not written: {exc}', 1)


def _eplist_floor():
    from json import loads as json_loads
    try:
        with open(_floor_path(), 'r', encoding='utf-8') as f:
            return float(json_loads(f.read()).get('t') or 0)
    except Exception:
        return 0.0


def _eplist_stable(cached_items):
    """True when the list cannot change by a day passing: the show has ended and every item has an air date in the past."""
    try:
        today = _eplist_day()
        for i in cached_items:
            labels = i.get('infolabels') or {}
            if labels.get('status') not in ('Ended', 'Canceled'):
                return False
            premiered = str(labels.get('premiered') or '')[:10]
            if not premiered or premiered >= today:
                return False
        return bool(cached_items)
    except Exception:
        return False


def _eplist_next_air(cached_items, day):
    """The earliest date after `day` (YYYY-MM-DD) when something in the list changes by itself: the next episode of the show (next_aired.original, carried by
    every item) or an item that has not aired yet. '' when none is known."""
    found = []
    try:
        for i in cached_items:
            for value in ((i.get('infoproperties') or {}).get('next_aired.original'), (i.get('infolabels') or {}).get('premiered')):
                value = str(value or '')[:10]
                if len(value) == 10 and value[4] == '-' and value[7] == '-' and value > day:
                    found.append(value)
    except Exception:
        return ''
    return min(found) if found else ''


def _eplist_old_season(cached_items, day, season):
    """True for a fully aired season before the show's last aired one: the next air date of the show does not change it."""
    try:
        number = int(season)
        if number < 1 or not cached_items:
            return False
        for i in cached_items:
            premiered = str((i.get('infolabels') or {}).get('premiered') or '')[:10]
            last = int((i.get('infoproperties') or {}).get('last_aired.season') or 0)
            if not premiered or premiered >= day or number >= last:
                return False
        return True
    except (TypeError, ValueError):
        return False


def _eplist_quiet(cached_items, day):
    """True when the show carries no next air date at all (not even a past one) and nothing in the list is undated or due today or later."""
    for i in cached_items:
        if (i.get('infoproperties') or {}).get('next_aired.original'):
            return False
        premiered = str((i.get('infolabels') or {}).get('premiered') or '')[:10]
        if len(premiered) != 10 or premiered >= day:
            return False
    return bool(cached_items)


def _eplist_life(cached_items, day, season=''):
    """(max age in seconds, last-day-exclusive 'until' date or '', may be shown on another day) of a list built on `day`."""
    if _eplist_stable(cached_items):
        return EPLIST_ENDED_MAX_AGE, '', False
    if season and _eplist_old_season(cached_items, day, season):
        return EPLIST_AIRING_MAX_AGE, '', True
    until = _eplist_next_air(cached_items, day)
    if until:
        return EPLIST_AIRING_MAX_AGE, until, False
    if _eplist_quiet(cached_items, day):
        return EPLIST_QUIET_MAX_AGE, '', True
    return EPLIST_SAME_DAY_MAX_AGE, '', False


def _eplist_day_ok(data, today):
    """The list built on another day may still be shown when it cannot change by days passing (stable) or its next air date has not come."""
    if data.get('day') == today or data.get('stable') or data.get('days_ok'):
        return True
    until = str(data.get('until') or '')
    return bool(until) and today < until


def _eplist_expired(data):
    """'' while a saved list is within its life, else the reason: format (LIST_FORMAT, or saved before it), age or day."""
    import time
    if data.get('fmt') != LIST_FORMAT or not isinstance(data.get('activity_fp'), list):
        return 'format'
    try:
        max_age = min(float(data.get('max_age') or EPLIST_SAME_DAY_MAX_AGE), EPLIST_ENDED_MAX_AGE)
    except (TypeError, ValueError):
        max_age = EPLIST_SAME_DAY_MAX_AGE
    if time.time() - (data.get('built') or 0) >= max_age:
        return 'age'
    if not _eplist_day_ok(data, _eplist_day()):
        return 'day'
    return ''


def _eplist_refresh_days(cached_items):
    """The day counts a list carries (next_aired.days_until_aired, last_aired.days_from_aired) were right on the day it was built: count again from the air date."""
    from tmdbhelper.lib.addon.tmdate import get_datetime_today
    import datetime
    today = get_datetime_today().date()
    for i in cached_items:
        props = i.get('infoproperties')
        if not props:
            continue
        for name in ('next_aired', 'last_aired'):
            try:
                days = (datetime.date.fromisoformat(str(props.get(f'{name}.original') or '')[:10]) - today).days
            except ValueError:
                continue
            props.pop(f'{name}.days_from_aired', None)
            props.pop(f'{name}.days_until_aired', None)
            props[f'{name}.days_from_aired' if days < 0 else f'{name}.days_until_aired'] = str(abs(days))


def _activity_expired(value):
    from json import loads as json_loads
    from tmdbhelper.lib.addon.tmdate import get_timestamp
    try:
        data = json_loads(value)
        return not get_timestamp(data.get('expiry') or 0)
    except Exception:
        return True


def _eplist_miss(reason):
    kodi_log(f'EpList: MISS {reason}', 2)
    return False


def _eplist_valid(data):
    """True (shown), False (not shown) or 'stale' (a season list shown inside the stop window: built before the video, a rebuild must follow)."""
    import time
    since = _home_float(EPLIST_SINCE)
    built = data.get('built') or 0
    seasons = data.get('info') == 'seasons'
    if seasons and stop_window_open():
        # Back right after a video: the services have not synced yet, so any copy that no change of the user dropped may be shown for now
        if not since or built <= max(get_lists_invalidated(), _home_float(SEASONS_DROPPED), _floor_of(data, 's')):
            return False
        if built < since and (_eplist_expired(data) or built <= _eplist_floor()):  # saved in an earlier session: its life and the floor apply
            return False
        return 'stale'
    if not since:
        return False
    expired = _eplist_expired(data)  # version, format (saved by an older version), age, day: the list's own life
    if expired:
        return _eplist_miss(expired)
    if not data.get('tmdb_id') or not isinstance(data.get('marks_fp'), list):
        return _eplist_miss('format')
    dropped = _eplist_dropped(data)
    if dropped:
        return _eplist_miss(dropped)
    saved = data.get('activity_fp')
    uses = activity_uses(data.get('info'))
    now = activity_fps(uses)
    if len(saved) != len(now):
        return _eplist_miss('format')
    moved = False
    signed = signed_in()
    for index, (before, after, use) in enumerate(zip(saved, now, uses)):
        if use == 'off':
            continue
        reason = _service_reason(data, index, before, after, signed) if use == 'asked' else ''
        if reason:
            return _eplist_miss(reason)
        moved = moved or before != after
    checked = time.time()
    marks = marks_fp(data.get('tmdb_id'), data.get('info'), data.get('season') or '')  # always: it also sees a mark made on this device and a retried sync
    if marks is None:
        return _eplist_miss('marks:unreadable')
    for index, (before, after) in enumerate(zip(data['marks_fp'], marks)):
        if before != after:
            return _eplist_miss(f'marks:{_ACTIVITY_SERVICES[index]}')
    kodi_log(f'EpList: marks of the show unchanged ({(time.time() - checked) * 1000:.0f} ms)', 2)
    if moved:
        stamps = [new if new or use == 'off' else old for old, new, use in zip(saved, now, uses)]  # no answer: the last known stamp stays
        if stamps != saved:
            data['_restamp'] = stamps  # something else on the account moved: keep the new stamps, so no pre-sync is asked for it again
    return True


def _floor_of(data, stamp='t'):
    """The last drop that covers this saved list: of the whole show, or of its season ('list' for a season list or a season not known)."""
    tmdb_id, season = data.get('tmdb_id'), data.get('season')
    part = _show_floor(tmdb_id, 't', season) if season else _show_floor(tmdb_id, stamp, 'list')
    return max(_show_floor(tmdb_id, stamp), part)


def eplist_season(params):
    """The one season an episode list shows, else '' (season list, a made-up season layout, not known)."""
    params = params or {}
    if params.get('info') != 'episodes' or params.get('lseason'):
        return ''
    return _season_number(params.get('season'))


def _eplist_dropped(data):
    """'' while no drop covers this list, else why. A list saved in an earlier Kodi session has only the floor files to go by."""
    built = data.get('built') or 0
    if built <= _eplist_floor():
        return 'floor'
    if built <= _floor_of(data):
        return 'show'
    if built <= get_lists_invalidated():
        return 'user-change'
    if built < _home_float(EPLIST_SINCE):
        return ''
    if data.get('info') == 'seasons':
        if built < _home_float(STOP_AT) and _home_float(RELOADED) < _home_float(STOP_AT):
            return 'stop-window'  # the window ended without a reload: a list from before the video is never shown
        return 'dropped' if built <= _home_float(SEASONS_DROPPED) else ''  # `built` is when the build STARTED
    return 'dropped' if built <= _home_float(EPLIST_DROPPED) else ''


# ---- Saved list files (7.5.176): `<key>.lst` = one JSON line with every field but the items, then the items compressed with what they all
# share stored once. Lists saved by an older version (`<key>.json`) are still read, and converted by the daily cleanup.
LIST_EXT = '.lst'
_SPLIT_KEYS = ('infoproperties', 'art', 'infolabels', 'unique_ids')
LISTS_MAX_BYTES = 50 * 1024 * 1024  # above this the daily cleanup removes the least recently used saved lists
LIST_USE_EVERY = 24 * 3600  # a shown list's file time (its "last used") is renewed at most this often
LIST_OTHER_STATE_AGE = 7 * 24 * 3600  # a list saved under other settings and not used for this long is removed
LIST_DEAD_MARGIN = 24 * 3600  # a list this much older than the drop that covers it can never be shown again (also outside a stop window)


def _list_path(key):
    return os.path.join(_get_cache_dir(), key + LIST_EXT)


def _split_items(items):
    """(fields equal on every item, the items without them)."""
    if len(items) < 2:
        return {}, items
    common = {}
    for name in _SPLIT_KEYS:
        first = items[0].get(name)
        if not isinstance(first, dict):
            continue
        shared = {k: v for k, v in first.items() if all(
            isinstance(i.get(name), dict) and k in i[name] and type(i[name][k]) is type(v) and i[name][k] == v for i in items[1:])}
        if shared:
            common[name] = shared
    rest = []
    for item in items:
        item = dict(item)
        for name, shared in common.items():
            item[name] = {k: v for k, v in item[name].items() if k not in shared}
        rest.append(item)
    return common, rest


def _join_items(common, items):
    for item in items:
        for name, shared in common.items():
            item[name] = {**shared, **(item.get(name) or {})}  # a dict of its own for every item: a shown list edits them
    return items


def _pack_head(data):
    from json import dumps as json_dumps
    return json_dumps({k: v for k, v in data.items() if k != 'items' and not k.startswith('_')}).encode('utf-8')


def _pack_list(data):
    import zlib
    from json import dumps as json_dumps
    common, rest = _split_items(data['items'])
    body = zlib.compress(json_dumps({'c': common, 'i': rest}).encode('utf-8'), 1)  # level 1: cheap on a slow device
    return _pack_head(dict(data, n=len(data['items']))) + b'\n' + body


def _read_list_file(path):
    """A saved list file: its fields, the items still packed ('_blob'); an old JSON file comes whole. None when it cannot be read."""
    from json import loads as json_loads
    try:
        with open(path, 'rb') as f:
            raw = f.read()
        if not path.endswith(LIST_EXT):
            data = json_loads(raw.decode('utf-8'))
            return data if isinstance(data, dict) else None
        head, blob = raw.split(b'\n', 1)
        data = json_loads(head.decode('utf-8'))
        data['_blob'] = blob
        return data
    except Exception:
        return None


def _read_list(key):
    path = _list_path(key)
    return _read_list_file(path if os.path.isfile(path) else _get_cache_path(key))


def _has_items(data):
    return bool(data.get('n') or data.get('items'))


def _unpack_items(data):
    """Raises on a damaged file (the caller then builds the list)."""
    if 'items' not in data:
        import zlib
        from json import loads as json_loads
        body = json_loads(zlib.decompress(data.pop('_blob')).decode('utf-8'))
        data['items'] = _join_items(body['c'], body['i'])
    return data['items']


def _write_list(key, data):
    _write_atomic(_list_path(key), _pack_list(data))
    try:
        os.remove(_get_cache_path(key))  # the same list in the old format
    except OSError:
        pass


def _note_list_used(key):
    """The file time says when the list was last shown: the size limit removes the oldest first."""
    import time
    for path in (_list_path(key), _get_cache_path(key)):
        try:
            if time.time() - os.path.getmtime(path) > LIST_USE_EVERY:
                os.utime(path, None)
            return
        except OSError:
            continue


def _list_dead(data, search):
    """True when a later drop covers this list, so it can never be shown again."""
    built = (data.get('built') or 0) + LIST_DEAD_MARGIN
    if search:
        return built < _search_floor()
    import time
    if built < _eplist_floor():
        return True
    floor = _floor_of(data)  # a list just dropped is what the background rebuild goes by: kept for a day after the drop
    return built < floor and time.time() - floor > LIST_DEAD_MARGIN


def _read_eplist_raw(paramstring):
    """The saved list as it is on disk (not checked, items possibly still packed), else None."""
    try:
        return _read_list(eplist_key(paramstring))
    except Exception:
        return None


def eplist_needs_presync(paramstring):
    """True when a saved list exists whose services have no current answer here: ask them first (container.get_directory)."""
    _ASKED.pop(paramstring, None)
    data = _read_eplist_raw(paramstring)
    if not (data and _has_items(data) and isinstance(data.get('activity_fp'), list)):
        return False
    if data.get('info') == 'seasons' and stop_window_open():
        return False  # Back right after a video is shown at once (or built, which asks the services itself)
    if _eplist_expired(data) or _eplist_dropped(data):
        return False  # it will be built again anyway
    uses = activity_uses(data.get('info'))
    ask = activities_need_refresh(data) or any(  # a stamp moved: bring the local marks up to it before they are compared
        use == 'asked' and before != after and not (not after and _no_answer(service, ''))
        for before, after, use, service in zip(data['activity_fp'], activity_fps(uses), uses, _ACTIVITY_SERVICES))
    if ask:
        _ASKED[paramstring] = uses
    return ask


def _read_eplist(paramstring, items=True):
    """The saved list if it may be shown, else None."""
    try:
        data = _read_eplist_raw(paramstring)
        if not data:
            return None
        valid = _eplist_valid(data) if _has_items(data) else False
        if not valid:
            return None
        if items:
            _unpack_items(data)
        data['_stale'] = valid == 'stale'
        data['_prior'] = (data.get('built') or 0) < _home_float(EPLIST_SINCE)
        return data
    except Exception:
        return None


def eplist_fresh(paramstring):
    return _read_eplist(paramstring, items=False) is not None


def list_sort_methods(container_content, sort_methods):
    """The list's own sort methods; an episode list without any shows its rating on the right (Kodi's default is the duration).
    labelMask %L keeps the built label ('1x01. Title'): without it Kodi shows the bare title."""
    if sort_methods or container_content != 'episodes':
        return sort_methods or []
    from xbmcplugin import SORT_METHOD_NONE
    return [{'sortMethod': SORT_METHOD_NONE, 'labelMask': '%L', 'label2Mask': '%R  %D'}]


def load_eplist_cache(paramstring, handle, validated=None):
    """Show the saved episode list. Returns the saved data, or None (nothing was added: build as usual).
    validated: when the list was checked against the services (a list saved in an earlier session carries this as its WatchStamp, not its old build time)."""
    asked = _ASKED.pop(paramstring, None)
    if asked:
        _note_no_answer(asked)  # after the ask, so a parallel request does not skip it while the marks are still being synced
    data = _read_eplist(paramstring)
    if data is None:
        return None
    from xbmcplugin import addDirectoryItems, setPluginCategory, setContent, setProperty, addSortMethod, endOfDirectory
    try:
        if data.get('day') != _eplist_day():
            _eplist_refresh_days(data['items'])  # built on an earlier day: the 'x days ago / in x days' values are counted again
        if data.get('info') == 'seasons':
            _restamp_season_paths(data['items'])
        kodi_items = _cached_listitems(data, trim=False, path_infolabel=True)  # a full list view, not a skin row: nothing trimmed
    except Exception as exc:
        kodi_log(f'EpList: saved list not usable: {exc}', 1)
        return None
    for k, v in (data.get('params') or {}).items():
        setProperty(handle, k, v)
    addDirectoryItems(handle, kodi_items)
    setPluginCategory(handle, data.get('plugin_category', ''))
    setContent(handle, data.get('container_content', ''))
    for i in list_sort_methods(data.get('container_content'), data.get('sort_methods')):
        addSortMethod(handle, **i)
    # 7.5.151 (GitHub issue #22): kept by Kodi like any list; a TV show / season list carries its build time (WatchStamp, container._stamp_watched)
    keep = data.get('cache_to_disc', True)
    if data.get('container_content') in ('tvshows', 'seasons') and data.get('built'):
        stamp = validated if (validated and not data.get('_stale')) else data['built']  # checked now: an old stamp would refresh it once on Back
        setProperty(handle, WATCH_STAMP_PROPERTY, f'{float(stamp):.3f}')
    endOfDirectory(handle, updateListing=False, cacheToDisc=keep)
    _note_list_used(eplist_key(paramstring))
    if data.get('_stale'):
        import time
        xbmcgui.Window(10000).setProperty(STALE_SERVED, str(time.time()))
        kodi_log(f'EpList: HIT (stop window, built before the video) {eplist_key(paramstring)} ({len(kodi_items)} items)', 2)
    else:
        kodi_log(f'EpList: HIT {eplist_key(paramstring)} ({len(kodi_items)} items{", saved in an earlier session" if data.get("_prior") else ""})', 2)
    if data.get('_restamp'):
        _write_activity_fp(paramstring, data['built'], data['_restamp'])
    return data


def _restamp_season_paths(items):
    """A season item's path carries the reload stamp of the moment it was built (_stamp_season_path); Bingie loads the episodes again only when
    the path changes, so a saved list takes the current stamp (7.5.165)."""
    from jurialmunkey.window import get_property
    stamp = get_property('Widgets.Reload')
    if not stamp:
        return
    for item in items:
        if (item.get('infolabels') or {}).get('mediatype') != 'season':
            continue
        for name, value in list(item.items()):
            if isinstance(value, str) and value.startswith('plugin://') and 'info=episodes' in value:
                item[name] = re.sub(r'&lreload=[^&]*', '', value) + f'&lreload={stamp}'


def _write_activity_fp(paramstring, built, fps):
    """Only the activity stamps change, and only if the file is still the list that was shown."""
    try:
        data = _read_eplist_raw(paramstring)
        if data and data.get('built') == built:
            data['activity_fp'] = fps
            key = eplist_key(paramstring)
            if '_blob' in data:  # only the first line changes: the items stay as they are
                _write_atomic(_list_path(key), _pack_head(data) + b'\n' + data['_blob'])
            else:
                _write_list(key, data)
    except Exception as exc:
        kodi_log(f'EpList: activity stamps not updated: {exc}', 1)


def _paused_unanswered(uses, fps):
    """The services this list asks that gave no answer because the add-on holds them back (request limit). Their empty stamp is not a sign-out."""
    from tmdbhelper.lib.addon.api_limit import blocked_until
    return [name for use, fp, name in zip(uses, fps, _ACTIVITY_SERVICES) if use == 'asked' and not fp and blocked_until(name)]


def save_eplist_cache(paramstring, items, built, container, seasons_total=None, before=None):
    """built / before: time.time() and activity_snapshot() from before the build started."""
    if not items or container.container_update or container.container_refresh:
        return
    if _kodi_closing():
        kodi_log(f'WidgetCache: episode list not saved, Kodi is closing ({len(items)} items built)', 1)
        return
    try:
        cached_items = _serialize_items(items)
        if not cached_items:
            return
        info = (getattr(container, 'params', None) or {}).get('info')
        uses = activity_uses(info)
        fps = activity_fps(uses)
        if any(use != 'off' and old and not _activity_expired(old) and _activity_fp(old, name) != new for old, new, use, name in zip(before or [], fps, uses, _ACTIVITY_SERVICES)):
            return  # a service's data moved while the list was built: it may hold the older answer (an expired one was asked again first)
        tmdb_id = (getattr(container, 'params', None) or {}).get('tmdb_id')
        season = eplist_season(getattr(container, 'params', None))
        marks = marks_fp(tmdb_id, info, season)
        if marks is None or marks != getattr(container, 'eplist_marks', None):
            kodi_log(f'EpList: not saved, the marks of the show moved or were not read while the list was built ({eplist_key(paramstring)})', 2)
            return
        if getattr(container, 'eplist_settings', None) not in (None, settings_state()):
            return  # a setting changed while the list was built: the name would say the new settings, the items the old ones
        today = _eplist_day()
        max_age, until, days_ok = _eplist_life(cached_items, today, season)
        data = {
            'items': cached_items,
            'plugin_category': container.plugin_category,
            'container_content': container.container_content,
            'params': container.property_params,
            'sort_methods': container.sort_methods,
            'cache_to_disc': container.cache_to_disc,
            'info': info,
            'built': built,
            'seasons_total': seasons_total,
            'activity_fp': fps,
            'paused': _paused_unanswered(uses, fps),  # 7.5.173: no stamp because the service was paused
            'signed': _drawn_services(container, uses),  # 7.5.181
            'tmdb_id': tmdb_id,
            'season': season,
            'marks_fp': marks,
            'day': today,
            'fmt': LIST_FORMAT,
            'stable': _eplist_stable(cached_items),
            'max_age': max_age,
            'until': until,
            'days_ok': days_ok,
            'state': settings_state(),
        }
        _write_list(eplist_key(paramstring), data)
        kodi_log(f'EpList: SAVED {eplist_key(paramstring)} ({len(cached_items)} items)', 2)
    except Exception as exc:
        kodi_log(f'EpList: failed to save: {exc}', 1)


def cleanup_eplists(abort=None):
    """Delete the saved season / episode lists (`ep_*`) and search lists (`se_*`) that can never be shown again (life over, covered by a later drop,
    unused under other settings, unreadable), convert old JSON ones, then keep the rest under LISTS_MAX_BYTES, least recently used first.
    Returns how many were removed. abort: a callable that returns True when Kodi is closing."""
    import time
    removed = evicted = 0
    kept = []
    try:
        cache_dir = _get_cache_dir()
        names = os.listdir(cache_dir)
    except OSError:
        return 0
    state = settings_state()
    for fname in names:
        if abort and abort():
            break
        path = os.path.join(cache_dir, fname)
        if fname.startswith(('epfloor_', 'rowfloor_tv_', 'rowfloor_movie_')):
            try:
                if time.time() - os.path.getmtime(path) > EPLIST_ENDED_MAX_AGE:  # no list this old is shown anyway
                    os.remove(path)
            except OSError:
                pass
            continue
        key, ext = os.path.splitext(fname)
        if ext not in ('.json', LIST_EXT) or not fname.startswith(('ep_', 'se_')):
            continue
        try:
            mtime = os.path.getmtime(path)
            data = _read_list_file(path)
            search = fname.startswith('se_')
            if ext == '.json' and os.path.isfile(_list_path(key)):
                reason = 'replaced'
            elif data is None:
                reason = 'unreadable'
            elif not _has_items(data):
                reason = 'empty'
            else:
                reason = (_search_expired if search else _eplist_expired)(data)
                if reason in ('age', 'day') and not search and ext == LIST_EXT and time.time() - mtime < MOVED_USED_WITHIN:
                    reason = ''  # 7.5.185: never shown, but it says which list to build again
                if not reason and _list_dead(data, search):
                    reason = 'dropped'
                if not reason and data.get('state') and data['state'] != state and time.time() - mtime > LIST_OTHER_STATE_AGE:
                    reason = 'settings'
            if reason:
                os.remove(path)
                removed += 1
                continue
            if ext == '.json':
                _write_atomic(_list_path(key), _pack_list(data))
                os.utime(_list_path(key), (mtime, mtime))
                os.remove(path)
                path = _list_path(key)
            kept.append((mtime, os.path.getsize(path), path))
        except OSError:
            continue
        except Exception as exc:
            kodi_log(f'EpList: cleanup skipped {fname}: {exc}', 1)
    total = sum(size for _, size, _ in kept)
    for _, size, path in sorted(kept):
        if total <= LISTS_MAX_BYTES or (abort and abort()):
            break
        try:
            os.remove(path)
            total -= size
            evicted += 1
        except OSError:
            pass
    if removed or evicted:
        kodi_log(f'EpList: cleanup removed {removed} dead and {evicted} least used list(s) (season / episode / search), {total} bytes kept', 2)
    return removed + evicted


def run_eplist_cleanup(abort=None):
    """Once every EPLIST_CLEANUP_EVERY (the time of the last run is the file's modification time, so it holds across restarts). Returns the number removed, or None when not due."""
    import time
    marker = os.path.join(_get_cache_dir(), EPLIST_CLEANUP_FILE)
    try:
        if time.time() - os.path.getmtime(marker) < EPLIST_CLEANUP_EVERY:
            return None
    except OSError:
        pass
    removed = cleanup_eplists(abort)
    if abort and abort():
        return removed  # cut short: not marked, so the next start continues
    try:
        _write_atomic(marker, str(time.time()))
    except Exception as exc:
        kodi_log(f'EpList: cleanup marker not written: {exc}', 1)
    return removed


def open_seasons_paramstring():
    """The paramstring of the season list of a show now open in the Videos window, else ''."""
    import xbmc
    if not eplist_enabled() or not xbmc.getCondVisibility('Window.IsVisible(MyVideoNav.xml)'):
        return ''
    path = xbmc.getInfoLabel('Container.FolderPath') or ''
    head = 'plugin://plugin.video.themoviedb.helper/?'
    if not path.startswith(head):
        return ''
    paramstring = path[len(head):]
    parts = paramstring.split('&')
    if 'info=seasons' not in parts or 'widget=true' in parts:
        return ''
    return paramstring


def rebuild_seasons_list(paramstring):
    """After the watch services synced: build the open season list here (the service) and save it, so the Container.Refresh that follows is a cache
    hit and no second busy dialog shows. True when saved. Any failure only means the refresh builds the list itself, as before 7.5.131."""
    import time
    try:
        from tmdbhelper.lib.monitor.widget_warmer import WidgetWarmer
        built, before = time.time(), activity_snapshot()
        items, container = WidgetWarmer._build(paramstring)
        if not items:
            return False
        save_eplist_cache(paramstring, items, built, container, None, before)
        kodi_log(f'EpList: rebuilt after the stop {eplist_key(paramstring)} ({time.time() - built:.1f} s)', 2)
        return True
    except Exception as exc:
        kodi_log(f'EpList: rebuild after the stop failed: {exc}', 1)
        return False


# ---- 7.5.184: lists lost to a drop of their show, or to marks that moved, are built again by the service (monitor/widget_warmer.py).
REBUILD_QUIET = 4.0  # seconds after the last drop: one stop drops two or three times
REBUILD_FLOOR_AGE = 24 * 3600  # a drop older than this is not followed up (after a restart)
REBUILD_MAX = 12  # lists per show and per look; the others are built when opened
REBUILD_USER_WAIT = 3.0  # the user is moving through lists: leave the device to that
MOVED_LOOK_MAX = 40  # most recently shown lists whose marks are compared after a sync
MOVED_USED_WITHIN = 7 * 24 * 3600


def _read_list_head(path):
    """The fields of a saved list without its items, else None."""
    from json import loads as json_loads
    try:
        with open(path, 'rb') as f:
            data = json_loads(f.readline().decode('utf-8'))
        return data if isinstance(data, dict) else None
    except Exception:
        return None


def _head_paramstring(data):
    """The request a saved list was built for, from the parameters it holds (without the reload stamps)."""
    return _strip_stamps('&'.join(f'{k[6:]}={v}' for k, v in (data.get('params') or {}).items() if k.startswith('Param.')))


def _saved_heads(shows=None):
    """[(key, last used, head)] of the saved season / episode lists of the current format and settings (shows: only these ids)."""
    state, found = settings_state(), []
    with os.scandir(_get_cache_dir()) as entries:
        files = [(e.name[:-len(LIST_EXT)], e.path, e.stat().st_mtime) for e in entries if e.name.startswith('ep_') and e.name.endswith(LIST_EXT)]
    for key, path, used in files:
        data = _read_list_head(path)
        if data and data.get('n') and data.get('fmt') == LIST_FORMAT and data.get('state') == state and (shows is None or str(data.get('tmdb_id')) in shows):
            found.append((key, used, data))
    return found


def _rebuild_order(entries, seasons):
    """Keys: the season list first, then the season just watched, the next, the previous, and so on; last used first when no season is known."""
    def rank(entry):
        _, used, data = entry
        if data.get('info') == 'seasons':
            return (0, 0, False, -used)
        near, own = seasons.get(str(data.get('tmdb_id'))), str(data.get('season') or '')
        if not (near and own.isdigit()):
            return (1, 0, False, -used)
        gap = int(own) - int(near)
        return (1, abs(gap), gap < 0, -used)
    count, kept = {}, []
    for entry in sorted(entries, key=rank):
        show = str(entry[2].get('tmdb_id'))
        count[show] = count.get(show, 0) + 1
        if count[show] <= REBUILD_MAX:
            kept.append(entry[0])
    return kept


def _lost(data):
    return _eplist_dropped(data) in ('show', 'stop-window')


def _marks_why(data):
    """'' while the show's marks are what the list was built with (or cannot be read), else 'marks:' and the services whose marks differ."""
    marks = marks_fp(data.get('tmdb_id'), data.get('info'), data.get('season') or '')
    saved = data.get('marks_fp')
    if marks is None or marks == saved:
        return ''
    names = [name for name, before, after in zip(_ACTIVITY_SERVICES, saved or [], marks) if before != after]
    return f'marks:{",".join(names) or "format"}'


def _marks_moved(data):
    return bool(_marks_why(data))


def lost_eplists(after):
    """Keys of the saved lists ended by a drop of their show noted since `after`, in the order to build them. A drop of everything is not followed up."""
    import time
    after = max(after, time.time() - REBUILD_FLOOR_AGE)
    shows, seasons, newest = set(), {}, {}
    with os.scandir(_get_cache_dir()) as entries:
        for entry in entries:
            if not (entry.name.startswith('epfloor_') and entry.name.endswith('.dat')):
                continue
            when = entry.stat().st_mtime
            if when < after:
                continue
            tmdb_id, _, part = entry.name[8:-4].partition('_')
            shows.add(tmdb_id)
            if part.isdigit() and when > newest.get(tmdb_id, 0):
                newest[tmdb_id], seasons[tmdb_id] = when, part
    if not shows:
        return []
    return _rebuild_order([e for e in _saved_heads(shows) if _lost(e[2])], seasons)


def moved_eplists(stop):
    """Keys of the lists shown lately whose show has other marks in the local copy now (another device, a sync). Nothing is asked of a service.
    stop: a callable, True ends the look."""
    import time
    now, found = time.time(), []
    heads = sorted((e for e in _saved_heads() if now - e[1] < MOVED_USED_WITHIN), key=lambda e: -e[1])[:MOVED_LOOK_MAX]
    for entry in heads:
        if stop():
            return []
        if not _eplist_dropped(entry[2]) and _marks_moved(entry[2]) and not _eplist_expired(entry[2]):
            found.append(entry)
    return _rebuild_order(found, {})[:REBUILD_MAX]


def rebuild_wait(key=''):
    """True while a rebuild has to wait: a stop still being reported, a drop just made, or the user moving through lists."""
    import time
    now = time.time()
    if stop_window_open() and _home_float(STOP_AT) >= _home_float(PLAY_AT):  # (a video that never started leaves the window open: not waited for)
        return True
    if 0 <= now - _home_float(SHOW_DROPPED) < REBUILD_QUIET:
        return True
    asked, _, paramstring = xbmcgui.Window(10000).getProperty(EPLIST_LATEST).partition('|')
    try:
        age = now - float(asked or 0)
    except ValueError:
        return False
    return 0 <= age < REBUILD_USER_WAIT or bool(key and 0 <= age < EPLIST_CLAIM_MAX and eplist_key(paramstring) == key)


def rebuild_lost_list(key):
    """Build and save one lost list. 'saved', 'skip' (nothing to do any more) or 'retry'."""
    import time
    from tmdbhelper.lib.monitor.widget_warmer import WidgetWarmer
    path = _list_path(key)
    head = _read_list_head(path)
    if not head or not (_lost(head) or (not _eplist_dropped(head) and _marks_moved(head))):
        return 'skip'  # cleared, dropped with everything else, or built again meanwhile
    paramstring = _head_paramstring(head)
    if eplist_key(paramstring) != key:
        kodi_log(f'EpList: not rebuilt, the request cannot be told from the file: {key} {paramstring}', 2)
        return 'skip'
    return _build_and_save(key, paramstring, head.get('seasons_total'), None, 'in the background')


def _build_and_save(key, paramstring, seasons_total, used, why, marks_reset=True):
    """Build one list and save it. used: the file time to keep, None = the one the file has now. 'saved', 'skip' or 'retry'."""
    import time
    from tmdbhelper.lib.monitor.widget_warmer import WidgetWarmer
    path = _list_path(key)
    claim = claim_eplist(paramstring)
    if not claim:
        return 'retry'
    try:
        built, before = time.time(), activity_snapshot()
        items, container = WidgetWarmer._build(paramstring, marks_reset=marks_reset)
        if not items:
            return 'skip'
        if used is None:
            used = os.path.getmtime(path)  # the file time says when the USER last saw it (size limit, moved_eplists): kept over the save
        save_eplist_cache(paramstring, items, built, container, seasons_total, before)
        if (_read_list_head(path) or {}).get('built') != built:
            return 'retry'
        os.utime(path, (used, used))
        kodi_log(f'EpList: rebuilt {why} {key} {paramstring} ({time.time() - built:.1f} s)', 2)
        return 'saved'
    finally:
        release_eplist(claim)


# 7.5.185: the lists used lately that have no usable copy under today's settings, sign-ins and date are built before they are opened.
# An older copy (any settings) only says which show and season to build; nothing of its content is used.
WANTED_MAX = 20  # builds per look
WANTED_KEYS = frozenset(('info', 'tmdb_type', 'tmdb_id', 'season', 'lseason', 'hidewatched', 'reload', 'lreload'))


def _plain_request(head):
    """The request that would open this list today, from a list saved under any settings; '' when it is not a plain season / episode list
    or would not be asked for today."""
    from tmdbhelper.lib.addon.plugin import get_setting
    params = {k[6:]: str(v) for k, v in (head.get('params') or {}).items() if k.startswith('Param.')}
    if set(params) - WANTED_KEYS or params.get('info') not in EPLIST_INFOS or params.get('tmdb_type') != 'tv':
        return ''
    if not params.get('tmdb_id', '').isdigit() or (params['info'] == 'episodes') != params.get('season', '').isdigit():
        return ''
    source = params.get('hidewatched')
    if source is not None:
        if not get_setting('widgets_hidewatched'):
            params.pop('hidewatched')  # Hide watched is off now: the show's items no longer carry it
        else:  # the list was opened from that service's In Progress row: without the service there is no such row
            names = list(_ACTIVITY_SERVICES)
            signed = signed_in()
            if source not in names or not get_setting(f'service_{source}') or (signed and not signed[names.index(source)]):
                return ''
    return _strip_stamps('&'.join(f'{k}={v}' for k, v in params.items()))


def _eplist_unusable(head):
    """'' when this copy would be shown if it were opened now, else why not. The rules of _eplist_valid for a list of an earlier moment, without
    its log lines."""
    if not head:
        return 'no-copy'
    if not head.get('n') or not head.get('tmdb_id') or not isinstance(head.get('marks_fp'), list):
        return 'format'
    reason = _eplist_expired(head) or _eplist_dropped(head) or _marks_why(head)
    if reason:
        return reason
    uses = activity_uses(head.get('info'))
    now, signed, saved = activity_fps(uses), signed_in(), head.get('activity_fp') or []
    if len(saved) != len(now):
        return 'format'
    for i, use in enumerate(uses):
        reason = _service_reason(head, i, saved[i], now[i], signed) if use == 'asked' else ''
        if reason:
            return reason
    return ''


def _eplist_usable(head):
    return not _eplist_unusable(head)


def _log_wanted(key, head, why):
    """7.5.195: why a recent list is built again ahead of time. head = the copy saved under the current settings; for no-copy, the newest one saved
    under any settings."""
    import time
    info = ''
    if head:
        season = f' season {head.get("season")}' if head.get('season') else ''
        info = f' tmdb {head.get("tmdb_id")} {head.get("info")}{season}, {"other copy saved" if why == "no-copy" else "saved"} {time.strftime("%m-%d %H:%M:%S", time.localtime(head.get("built") or 0))}'
    kodi_log(f'EpList: to rebuild {key} ({why}){info}', 2)


def recent_requests():
    """{key under the current settings: (last used, paramstring, head)} of the lists used lately, whatever settings they were saved under."""
    import time
    now = time.time()
    with os.scandir(_get_cache_dir()) as entries:
        files = [(e.stat().st_mtime, e.path) for e in entries if e.name.startswith('ep_') and e.name.endswith(LIST_EXT)]
    files = sorted((f for f in files if now - f[0] < MOVED_USED_WITHIN), reverse=True)[:MOVED_LOOK_MAX * 3]
    salt, state, found = eplist_salt(), settings_state(), {}
    for used, path in files:  # newest first: the first copy of a request is the one that counts
        head = _read_list_head(path)
        if not head or not head.get('n') or head.get('fmt') != LIST_FORMAT:
            continue
        paramstring = _plain_request(head)
        if not paramstring:
            continue
        key = eplist_key(paramstring, salt)
        if head.get('state') == state and os.path.basename(path) != key + LIST_EXT:
            kodi_log(f'EpList: not built, the request cannot be told from the file: {os.path.basename(path)} {paramstring}', 2)
            continue
        if key not in found:
            found[key] = (used, paramstring, head)
            if len(found) >= MOVED_LOOK_MAX:
                break
    return found


def wanted_eplists(stop, recent=None):
    """{key: (paramstring, last used, seasons_total)} of the recent lists with no usable copy, in build order.
    stop: a callable, True ends the look."""
    recent = recent_requests() if recent is None else recent
    wanted, reasons = [], {}
    for key, (used, _, head) in recent.items():
        if stop():
            return {}
        copy = _read_list_head(_list_path(key))
        why = _eplist_unusable(copy)
        if why:
            wanted.append((key, used, head))
            reasons[key] = (copy or head, why)
    result = {}
    for key in _rebuild_order(wanted, {})[:WANTED_MAX]:
        used, paramstring, head = recent[key]
        result[key] = (paramstring, used, head.get('seasons_total'))
        _log_wanted(key, *reasons[key])
    return result


def rebuild_wanted(key, paramstring, used, seasons_total):
    """Build one list of wanted_eplists. 'saved', 'skip' or 'retry'."""
    if eplist_key(paramstring) != key or _eplist_usable(_read_list_head(_list_path(key))):
        return 'skip'  # the settings changed again, or the user opened it meanwhile
    result = _build_and_save(key, paramstring, seasons_total, used, 'ahead of time', marks_reset=False)
    if result != 'saved':
        return result
    head = _read_list_head(_list_path(key))
    if _eplist_usable(head):
        return 'saved'
    uses = activity_uses((head or {}).get('info'))
    now, signed = activity_fps(uses), signed_in() or [False] * len(uses)
    if any(use == 'asked' and signed[i] and not now[i] for i, use in enumerate(uses)):
        return 'skip'  # a service does not answer: asking again at once would not help
    return 'retry'


def eplist_neighbours(paramstring, seasons_total=None):
    """The next and the previous season of the same show, as paramstrings (not for the season layout's `lseason=` paths)."""
    parts = paramstring.split('&')
    if any(i.startswith('lseason=') for i in parts):
        return []
    token = next((i for i in parts if i.startswith('season=')), None)
    try:
        season = int(token[7:])
    except (TypeError, ValueError):
        return []
    if season < 1:
        return []
    try:
        total = int(seasons_total)
    except (TypeError, ValueError):
        total = 0  # unknown: try the next one anyway
    wanted = [i for i in (season + 1, season - 1) if i >= 1 and not (total and i > total and i > season)]
    return ['&'.join(f'season={n}' if i == token else i for i in parts) for n in wanted]


# ---- Search list cache (7.5.141): a Bingie type-as-you-go search (`fastsearch=true`), the fully built listing
# (marks, resume bars and context menu already baked in) kept so repeating or backspacing a query skips the TMDb
# call, the watch-service marks and the menu build entirely. Not in the widget index (cacheable_info excludes
# 'search'): the warmer never rebuilds these on its own; a stale hit is revalidated inline (container._revalidate_search).
# 7.5.154: a saved list lives SEARCH_MAX_AGE (30 days), also after a Kodi restart; one that holds a title not released yet lives until that date, at most
# SEARCH_FUTURE_MAX_AGE. No TMDb lookups decide this (a search result carries no show status). A list built before the last change the user made (the
# search floor file `search_floor.dat`: a sign-in change, a manual re-read, new artwork) or by another add-on version is never shown. A mark or list
# edit (7.5.170, `search_change.dat`) keeps it: rebuilt for SEARCH_CHANGE_FRESH seconds, then shown at once and built again. A list older than SEARCH_FRESH,
# or one a sync came after, is shown at once and built again in the background (the stale path, as before). Expired files are removed by the
# daily cleanup (`cleanup_eplists`); the cronjob's 24 h age cleanup skips `se_*.json`.
SEARCH_FRESH = 600  # a cache this young is served with no revalidation
SEARCH_LATEST = 'TMDbHelper.Search.Latest'  # token of the newest search request: a revalidation gives up if it is no longer this
SEARCH_REVALIDATE_WAIT = 1.0
SEARCH_RECENT = 'TMDbHelper.Search.Recent.'  # + type: JSON list of recent settled queries for that search type
SEARCH_RECENT_MAX = 3  # kept per search type
SEARCH_RECENT_AGE = 30 * 24 * 3600  # a recent entry older than this is dropped (7.5.154: 30 days, was 48 h; kept across a restart in search_recent.dat)
SEARCH_RECENT_FILE = 'search_recent.dat'  # NOT .json: the 24h prune in cronjob.py and clear_cache() only match .json
SEARCH_RECENT_CONFIRM_WAIT = 3.0  # a typed query must stay the latest request this long before it is recorded as settled
SEARCH_PREDICT_WAIT = 1.5
SEARCH_PREWARM_AFTER_TYPING = 120  # seconds since the last search request before prewarm may build
SEARCH_MAX_AGE = 30 * 24 * 3600  # 7.5.154: how long a saved search list is kept (the ceiling for any saved value)
SEARCH_FUTURE_MAX_AGE = 14 * 24 * 3600  # a list that holds a title not released yet: until its date, but no longer than this
SEARCH_FLOOR_FILE = 'search_floor.dat'  # time of the last hard reload (HardInvalidated): no search list built before it is shown, also after a restart (not .json: clear_cache and the age cleanup leave it)


SEARCH_CHANGE_FILE = 'search_change.dat'  # time of the last mark / list edit of a title: saved searches from before it are refreshed, not thrown away
SEARCH_CHANGE_FRESH = 30  # seconds after an edit in which such a list is rebuilt before it is shown (the search on screen is asked again at once)


def note_search_change():
    import time
    from json import dumps as json_dumps
    try:
        _write_atomic(os.path.join(_get_cache_dir(), SEARCH_CHANGE_FILE), json_dumps({'t': time.time()}))
    except Exception as exc:
        kodi_log(f'SearchCache: change not noted: {exc}', 1)
        persist_search_floor()  # not noted: never show the old marks as current


def _search_change():
    from json import loads as json_loads
    try:
        with open(os.path.join(_get_cache_dir(), SEARCH_CHANGE_FILE), 'r', encoding='utf-8') as f:
            return float(json_loads(f.read()).get('t') or 0)
    except Exception:
        return 0.0


def search_enabled():
    return rowcache_enabled()


def search_prewarm_enabled():
    try:
        from tmdbhelper.lib.addon.plugin import get_setting
        return bool(get_setting('search_prewarm') and prewarm_enabled() and search_enabled())
    except Exception:
        return False


def search_predict_enabled():
    try:
        from tmdbhelper.lib.addon.plugin import get_setting
        return bool(get_setting('search_predict') and search_enabled())
    except Exception:
        return False


def _search_parts(paramstring):
    """(type, query, paramstring without reload=) for the recent-search / prediction helpers."""
    from urllib.parse import parse_qsl
    ps = strip_reload(paramstring)
    parts = dict(parse_qsl(ps, keep_blank_values=True))
    q = (parts.get('query') or '').strip().lower()
    return parts.get('type', ''), q, ps


def search_key(paramstring):
    """The same search, however its query text was cased or its parameters ordered, shares one key."""
    from urllib.parse import parse_qsl, quote_plus
    clean = []
    for part in _strip_stamps(paramstring).split('&'):
        if not part:
            continue
        if part.startswith('query='):
            try:
                value = parse_qsl(part, keep_blank_values=True)[0][1]
            except (IndexError, ValueError):
                value = part[6:]
            part = 'query=' + quote_plus(value.strip().lower())
        clean.append(part)
    clean = '&'.join(sorted(clean))
    return 'se_' + _get_cache_key(clean, row=True, salt=_get_settings_salt(True) + '|search|')


def note_search_request(paramstring):
    """Called for every fastsearch list the skin asks for. Returns the token a revalidation checks."""
    import time
    token = f'{time.time()}|{paramstring}'
    xbmcgui.Window(10000).setProperty(SEARCH_LATEST, token)
    return token


def note_recent_search(paramstring, token):
    """Called for every fastsearch list the skin asks for, right after note_search_request. Cheap: no property
    read/write, no wait - just packages what confirm_recent_search needs once this query is confirmed settled."""
    type_, q, ps = _search_parts(paramstring)
    return token, type_, q, ps


def confirm_recent_search(settled):
    """Actually records a query as a recent search - but only once it has stayed the latest request for
    SEARCH_RECENT_CONFIRM_WAIT, so a transient mid-typing or mid-backspace prefix the user moved past is never
    recorded (GitHub issue #13-style staleness, same shape as _predict_search's own wait)."""
    if not settled:
        return
    token, type_, q, ps = settled
    if len(q) < 2:
        return
    if not (search_prewarm_enabled() or search_predict_enabled()):
        return
    # Query-only check, not search_still_latest's exact-token match: the skin fires one fastsearch request per
    # search type (movie/tv/...) for the same typed word a few ms apart, each overwriting SEARCH_LATEST with its
    # own type-specific token - an exact-token wait would make every type but the last-to-register bail out as
    # "superseded" even though the user never typed anything else. Comparing query text alone lets every type
    # of the same settled word confirm independently.
    if not _query_still_latest(q, SEARCH_RECENT_CONFIRM_WAIT):
        return
    try:
        from json import loads as json_loads, dumps as json_dumps
        home = xbmcgui.Window(10000)
        prop = SEARCH_RECENT + type_
        try:
            entries = json_loads(home.getProperty(prop) or '[]')
        except Exception:
            entries = []
        import time
        now = time.time()
        entry = {'q': q, 'ps': ps, 't': now}
        if entries and (q.startswith(entries[0].get('q', '')) or entries[0].get('q', '').startswith(q)):
            entries[0] = entry
        else:
            entries = [entry] + [e for e in entries if e.get('q') != q]
        entries = [e for e in entries if now - e.get('t', 0) < SEARCH_RECENT_AGE][:SEARCH_RECENT_MAX]
        home.setProperty(prop, json_dumps(entries))
    except Exception as exc:
        kodi_log(f'WidgetCache: failed to record recent search: {exc}', 1)


def recent_searches():
    """(type, entry) for every unexpired recent search in movie/tv/collection/person, newest first per type."""
    import time
    home = xbmcgui.Window(10000)
    now = time.time()
    out = []
    for type_ in ('movie', 'tv', 'collection', 'person'):
        try:
            from json import loads as json_loads
            entries = json_loads(home.getProperty(SEARCH_RECENT + type_) or '[]')
        except Exception:
            entries = []
        for e in entries:
            if now - e.get('t', 0) < SEARCH_RECENT_AGE:
                out.append((type_, e))
    return out


def _recent_searches_path():
    return os.path.join(_get_cache_dir(), SEARCH_RECENT_FILE)


def persist_recent_searches(last_text):
    """Service-thread only: write the 4 recent-search properties to disk, but only when they changed since the
    last call (single writer, no per-keystroke I/O). Returns the text now on disk (pass it back in next time)."""
    from json import dumps as json_dumps
    home = xbmcgui.Window(10000)
    data = {}
    for type_ in ('movie', 'tv', 'collection', 'person'):
        val = home.getProperty(SEARCH_RECENT + type_)
        if val:
            data[type_] = val
    text = json_dumps(data, sort_keys=True)
    if text == last_text:
        return last_text
    try:
        _write_atomic(_recent_searches_path(), text)
    except Exception as exc:
        kodi_log(f'WidgetCache: failed to persist recent searches: {exc}', 1)
        return last_text
    return text


def preload_recent_searches():
    """Service-thread only, at startup: load search_recent.dat into the window properties (only where a property
    is still empty, so a mid-run reload never clobbers anything already set this session). Returns the raw text
    read, to seed persist_recent_searches's change check."""
    path = _recent_searches_path()
    try:
        with open(path, 'r', encoding='utf-8') as f:
            text = f.read()
        from json import loads as json_loads
        data = json_loads(text)
    except Exception:
        return None
    import time
    home = xbmcgui.Window(10000)
    now = time.time()
    for type_, val in data.items():
        prop = SEARCH_RECENT + type_
        if home.getProperty(prop):
            continue
        try:
            entries = [e for e in json_loads(val) if now - e.get('t', 0) < SEARCH_RECENT_AGE]
        except Exception:
            continue
        if entries:
            from json import dumps as json_dumps
            home.setProperty(prop, json_dumps(entries))
    return text


def search_needs_warm(paramstring):
    """True if this search's cache is absent, unreadable, empty or a miss (per _search_state) - i.e. worth a
    background rebuild. False for an already fresh or stale (SWR-served) entry: those don't need warming."""
    key = search_key(paramstring)
    try:
        data = _read_list(key)
        if not _has_items(data):
            return True
        return _search_state(data) is None or (data.get('built') or 0) <= _search_change()
    except Exception:
        return True


def predict_search(paramstring):
    """A recent, different, still-needs-warming query that the current (settled) query is a prefix of - or None."""
    type_, q, _ps = _search_parts(paramstring)
    if len(q) < 2:
        return None
    for t, e in recent_searches():
        if t != type_ or e.get('q') == q or not e.get('q', '').startswith(q):
            continue
        if search_needs_warm(e.get('ps', '')):
            return e.get('ps')
    return None


def search_still_latest(token, wait=0.0):
    """False once another search was asked for, a video plays or Kodi shuts down; waits up to `wait` seconds first."""
    import time
    import xbmc
    home = xbmcgui.Window(10000)
    monitor = xbmc.Monitor()
    end = time.time() + wait
    while True:
        if home.getProperty(SEARCH_LATEST) != token or xbmc.Player().isPlayingVideo():
            return False
        if time.time() >= end:
            return not monitor.abortRequested()
        if monitor.waitForAbort(0.1):
            return False


def _search_latest_query():
    """The query text of the current SEARCH_LATEST token, or None if empty/malformed - never raises (same
    defensive shape as the SEARCH_LATEST read in _warm_search)."""
    try:
        raw = xbmcgui.Window(10000).getProperty(SEARCH_LATEST)
        if not raw or '|' not in raw:
            return None
        _, ps = raw.split('|', 1)
        return _search_parts(ps)[1]
    except Exception:
        return None


def _query_still_latest(q, wait=0.0):
    """Like search_still_latest, but compares only the query text, ignoring type - so a different search type
    firing for the SAME settled query does not make this one bail out as superseded."""
    import time
    import xbmc
    monitor = xbmc.Monitor()
    end = time.time() + wait
    while True:
        if _search_latest_query() != q or xbmc.Player().isPlayingVideo():
            return False
        if time.time() >= end:
            return not monitor.abortRequested()
        if monitor.waitForAbort(0.1):
            return False


def persist_search_floor():
    """Write the time of a hard reload (a change the user made) to disk, so HardInvalidated also holds for the saved search lists after a restart.
    Not the episode lists' floor: that one also moves on a video stop, a library note and a sync, which would end every saved search list too often."""
    import time
    from json import dumps as json_dumps
    try:
        _write_atomic(os.path.join(_get_cache_dir(), SEARCH_FLOOR_FILE), json_dumps({'t': time.time()}))
    except Exception as exc:
        kodi_log(f'SearchCache: floor not written: {exc}', 1)


def _search_floor():
    from json import loads as json_loads
    try:
        with open(os.path.join(_get_cache_dir(), SEARCH_FLOOR_FILE), 'r', encoding='utf-8') as f:
            return float(json_loads(f.read()).get('t') or 0)
    except Exception:
        return 0.0


def _search_life(cached_items, day):
    """(max age in seconds, 'until' date or '') of a search list built on `day`: a title not released yet (a date after `day` in the list) ends it early."""
    until = _eplist_next_air(cached_items, day)
    return (SEARCH_FUTURE_MAX_AGE, until) if until else (SEARCH_MAX_AGE, '')


def _search_expired(data):
    """'' while a saved search list is within its life, else the reason: format, age or day (a title in it reached its release date)."""
    import time
    if data.get('fmt') != LIST_FORMAT:
        return 'format'
    try:
        max_age = min(float(data.get('max_age') or SEARCH_MAX_AGE), SEARCH_MAX_AGE)
    except (TypeError, ValueError):
        max_age = SEARCH_MAX_AGE
    if time.time() - (data.get('built') or 0) >= max_age:
        return 'age'
    until = str(data.get('until') or '')
    if until and _eplist_day() >= until:
        return 'day'
    return ''


def _search_state(data):
    """'fresh' (serve), 'stale' (serve now; the caller revalidates) or None (miss). `built` is the build START time."""
    import time
    built = data.get('built') or 0
    if _search_expired(data):
        return None
    if built <= get_lists_invalidated() or built <= _search_floor():  # a change the user made (the search floor file holds it across a restart): never served
        return None
    change = _search_change()
    if built <= change:
        return None if time.time() - change < SEARCH_CHANGE_FRESH else 'stale'
    if built > get_last_invalidated() and time.time() - built < SEARCH_FRESH:
        return 'fresh'
    return 'stale'


def load_search_cache(paramstring, handle):
    """Show the saved search list. Returns 'fresh' or 'stale' (shown either way), or None (nothing was added: build as usual)."""
    key = search_key(paramstring)
    try:
        data = _read_list(key)
        if not _has_items(data):
            return None
        state = _search_state(data)
        if not state:
            return None
        from xbmcplugin import addDirectoryItems, setPluginCategory, setContent, setProperty, endOfDirectory
        _unpack_items(data)
        kodi_items = _cached_listitems(data)
        for k, v in (data.get('params') or {}).items():
            setProperty(handle, k, v)
        addDirectoryItems(handle, kodi_items)
        setPluginCategory(handle, data.get('plugin_category', ''))
        setContent(handle, data.get('container_content', ''))
        endOfDirectory(handle, updateListing=False, cacheToDisc=True)  # search rows: _keep_saved_copy() keeps them
        _note_list_used(key)
        origin = data.get('origin')
        tag = f' ({origin})' if origin else ''
        kodi_log(f"SearchCache: {'HIT' if state == 'fresh' else 'STALE'}{tag} {key} ({len(kodi_items)} items)", 2)
        return state
    except Exception:
        return None


def save_search_cache(paramstring, items, built, container, origin=None):
    """built: time.time() from before the build started. origin: 'prewarm'/'predict' when not a normal live
    plugin-call save, logged so a live test can tell which path produced the cache entry."""
    if not items or container.container_update or container.container_refresh:
        return
    if _kodi_closing():
        kodi_log(f'WidgetCache: search list not saved, Kodi is closing ({len(items)} items built)', 1)
        return
    try:
        cached_items = _serialize_items(items)
        if not cached_items:
            return
        max_age, until = _search_life(cached_items, _eplist_day())
        data = {
            'items': cached_items,
            'plugin_category': container.plugin_category,
            'container_content': container.container_content,
            'params': container.property_params,
            'built': built,
            'fmt': LIST_FORMAT,
            'max_age': max_age,
            'until': until,
        }
        if origin:
            data['origin'] = origin
        key = search_key(paramstring)
        _write_list(key, data)
        tag = f' ({origin})' if origin else ''
        kodi_log(f'SearchCache: SAVED{tag} {key} ({len(cached_items)} items)', 2)
    except Exception as exc:
        kodi_log(f'WidgetCache: failed to save search list: {exc}', 1)


def clear_cache():
    """Clear all cached widget files. Called from settings/maintenance."""
    cache_dir = _get_cache_dir()
    try:
        for f in os.listdir(cache_dir):
            if f.endswith(('.json', LIST_EXT)):
                os.remove(os.path.join(cache_dir, f))
        recent_path = _recent_searches_path()
        if os.path.isfile(recent_path):
            os.remove(recent_path)
        home = xbmcgui.Window(10000)
        for type_ in ('movie', 'tv', 'collection', 'person'):
            home.clearProperty(SEARCH_RECENT + type_)
        kodi_log('WidgetCache: Cleared all cached widgets', 2)
    except Exception as exc:
        kodi_log(f'WidgetCache: Failed to clear: {exc}', 1)
