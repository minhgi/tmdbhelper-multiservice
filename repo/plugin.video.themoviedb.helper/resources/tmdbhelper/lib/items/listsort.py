"""'Sort by' in the context menu of the titles inside a list.

The choice travels in the list's own path as list_sort=<key>, so it lasts while that list is open and its next pages.
Settings -> Widgets -> Remember sort choice (list_sort_remember, off by default) keeps it per list for the next visit.
A widget / skin row of such a list (7.5.207) keeps the sort picked on it until Default order, whatever that setting says:
the row's address gets list_sort=<key>, so its saved copy and the service's rebuild follow.
Trending-type rows (7.5.208, ROW_ONLY) are built and saved in default order as before; the pick only rearranges the
titles as they are shown, so a row that picks at random (Because you watched) keeps the titles it has.
"""
import threading
from tmdbhelper.lib.addon.plugin import get_setting, get_localized, get_condvisibility

PARAM = 'list_sort'
DEFAULT = 'default'  # list_sort value for "Default order": its own address, so Kodi cannot answer with a saved page
SETTING = 'list_sort_remember'
FILE = 'special://profile/addon_data/plugin.video.themoviedb.helper/list_sort.json'
ROW_FILE = 'special://profile/addon_data/plugin.video.themoviedb.helper/widget_sort.json'
ROW_IGNORE = ('reload', 'lreload', 'widget', PARAM, 'list_genre', 'list_name', 'plugin_category')  # not part of which row it is
MEDIATYPES = ('movie', 'tvshow', 'season', 'episode')

# Most used first: this is the order the menu shows. key: (string id, sort_by, sort_how, Trakt extended)
OPTIONS = {
    'added_desc': (32893, 'added', 'desc', None),
    'collected_desc': (32894, 'collected', 'desc', None),
    'released_desc': (32896, 'released', 'desc', 'full'),
    'title_asc': (32897, 'title', 'asc', None),
    'rating_desc': (32900, 'percentage', 'desc', 'full'),
    'popularity_desc': (32901, 'popularity', 'desc', 'full'),
    'watched_desc': (32895, 'watched', 'desc', 'sync'),
    'runtime_asc': (32903, 'runtime', 'asc', 'full'),
    'rank_asc': (32899, 'rank', 'asc', None),
    'plays_desc': (32905, 'plays', 'desc', 'sync'),
    'votes_desc': (32904, 'votes', 'desc', 'full'),
    'released_asc': (32898, 'released', 'asc', 'full'),
    'added_asc': (32906, 'added', 'asc', None),
    'title_desc': (32907, 'title', 'desc', None),
    'runtime_desc': (32909, 'runtime', 'desc', 'full'),
    'random': (32912, 'random', None, None),
    'year_desc': (32902, 'year', 'desc', None),
    'year_asc': (32908, 'year', 'asc', None),
    'rank_desc': (32910, 'rank', 'desc', None),
    'plays_asc': (32911, 'plays', 'asc', 'sync'),
}
STRING_DEFAULT = 32913  # Default order
STRING_MENU = 32287  # the add-on's own 'Sort by'
# Left out of the "Sort by" dialog (near duplicates or rarely wanted); "Browse sorted list", saved choices and addresses still take them
MENU_HIDDEN = ('year_desc', 'year_asc', 'rank_desc', 'plays_asc')


def _keys(*fields):
    return frozenset(k for k, v in OPTIONS.items() if v[1] in fields)


# Only what each list can really sort by. Trakt account lists are sorted from the synced database (api/trakt/sync/itemlist.py),
# which has no rank or popularity (rating is the Trakt community score stored there, sort_by=percentage).
_SYNC = ('released', 'title', 'year', 'runtime', 'percentage', 'votes', 'random')
_TITLE = _keys('title')
_DATED = _keys('title', 'released')
_DATED_ADDED = _keys('title', 'released', 'added')

SUPPORT = {
    'trakt_watchlist': _keys('added', *_SYNC),
    'trakt_watchlist_released': _keys('added', *_SYNC) - _keys('random'),  # random drops the date these lists filter on
    'trakt_watchlist_anticipated': _keys('added', *_SYNC) - _keys('random'),  # random drops the date these lists filter on
    'trakt_favorites': _keys('added', 'watched', 'plays', *_SYNC),
    'trakt_collection': _keys('collected', 'watched', 'plays', *_SYNC),
    'trakt_history': _keys('watched', 'plays', *_SYNC),
    'trakt_mostwatched': _keys('watched', 'plays', *_SYNC),
    'trakt_inprogress': _keys('watched', 'plays', *_SYNC),
    # A Trakt user list is sorted from the list response itself, which has everything but a collected date
    'trakt_userlist': frozenset(OPTIONS) - _keys('collected'),
    # MDBList / Simkl / WeTrakr use the global sort: release date, title, and date added where the service sends one
    'mdblist_watchlist': _DATED_ADDED, 'mdblist_collection': _DATED_ADDED, 'mdblist_history': _DATED, 'mdblist_upnext': _DATED,
    'mdblist_dropped': _DATED, 'mdblist_userlist': _DATED, 'mdblist_nextup': _TITLE,
    'simkl_plantowatch': _DATED_ADDED, 'simkl_history': _DATED, 'simkl_upnext': _DATED, 'simkl_dropped': _DATED,
    'simkl_watching': _DATED, 'simkl_hold': _DATED, 'simkl_nextup': _TITLE,
    'wetrakr_plantowatch': _DATED_ADDED, 'wetrakr_dropped': _DATED_ADDED, 'wetrakr_watching': _DATED_ADDED,
    'wetrakr_hold': _DATED_ADDED, 'wetrakr_history': _DATED, 'wetrakr_upnext': _DATED, 'wetrakr_nextup': _TITLE,
}


MENU_SKINS = ('skin.titan.bingie.mod', 'skin.bingie')  # Bingie Mod and Bingie, which share a design


def skin_has_menus():
    """On those skins Sort by and Genre are on home rows and opened lists. On any other only on opened lists: nothing on
    its home screen, and the picks saved for rows are kept but not applied."""
    import xbmc
    return xbmc.getSkinDir() in MENU_SKINS


def get_options(params):
    """Keys this list can be sorted by, most used first; empty for a list without Sort by."""
    info = params.get('info')
    keys = SUPPORT.get(info) or ()
    if info == 'trakt_inprogress' and params.get('tmdb_type') == 'movie':  # paused movies: no plays or watched date
        keys = frozenset(keys) - _keys('watched', 'plays')
    return [k for k in OPTIONS if k in keys]


def menu_options(params):
    """What the "Sort by" dialog offers. A user list has Popularity, so Votes is left out there."""
    hidden = MENU_HIDDEN + (('votes_desc', ) if params.get('info') == 'trakt_userlist' else ())
    return [k for k in get_options(params) if k not in hidden]


def _list_id(params):
    from tmdbhelper.lib.items.listgenre import is_anime, asian_kind
    # every Discover list has the same info, and Similar / search lists differ only in their query: the whole query is the name
    if asian_kind(params) == 'asked' or (shown_media(params) and not is_anime(params)):
        return row_id({k: v for k, v in params.items() if k not in ('page', 'nextpage', 'update_listing', 'history')})
    keys = ('info', 'tmdb_type', 'list_slug', 'user_slug', 'list_id', 'anime_only', 'asian_only', 'other_only')
    if is_anime(params):  # one address name for several lists: each keeps its own remembered Genre
        keys += ('period', 'anime_format', 'genres', 'tags')
    return '|'.join(str(params.get(k) or '') for k in keys)


def _read(path=FILE):
    import json
    import xbmcvfs
    try:
        with open(xbmcvfs.translatePath(path), encoding='utf-8') as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def remember(params, key=None):
    """Save the choice for this list; no key forgets it."""
    _store(FILE, _list_id(params), key)


def _store(file, name, key=None):
    import json
    import os
    import xbmcvfs
    from tmdbhelper.lib.items.widget_cache import _write_atomic
    data = _read(file)
    if key:
        data[name] = key
    else:
        data.pop(name, None)
    path = xbmcvfs.translatePath(file)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    _write_atomic(path, json.dumps(data))


def row_id(params):
    """Which widget row this is: the same list shown in two hubs has one address, so one id and one sort."""
    from urllib.parse import urlencode
    return urlencode(sorted((k, str(v)) for k, v in params.items() if v and k not in ROW_IGNORE))


ROW_ONLY = (
    'popular', 'top_rated', 'upcoming', 'trending_day', 'trending_week', 'now_playing', 'airing_today', 'on_the_air', 'revenue_movies', 'most_voted',
    'trakt_trending', 'trakt_popular', 'trakt_mostplayed', 'trakt_mostviewers', 'trakt_mostviewers_monthly', 'trakt_anticipated', 'trakt_boxoffice',
    'trakt_recommendations', 'trakt_becauseyouwatched', 'trakt_becausemostwatched',
    'asian_trending', 'asian_mostwatched', 'asian_movie_trending', 'asian_movie_mostwatched',
    'anime_season', 'anime_trending', 'anime_popular', 'anime_top100', 'anime_genre', 'discover')
ROW_ONLY_SORTS = ('released_desc', 'title_asc', 'rating_desc', 'popularity_desc', 'votes_desc', 'released_asc', 'title_desc')

# 7.5.221: every other list of titles, sorted and filtered as it is shown (opened lists and rows). info -> the kind of titles it
# holds, whatever its address says; None = what its tmdb_type says. Episode, season, person and menu lists are never in here.
SHOWN = dict.fromkeys(ROW_ONLY + (
    'recommendations', 'similar', 'all_items', 'search', 'tmdb_v4_recommendations', 'tmdb_v4_favorites', 'tmdb_v4_watchlist',
    'tmdb_v4_rated', 'tvdb_genre', 'trakt_towatch', 'trakt_ondeck_unwatched', 'trakt_calendar', 'random_genres', 'random_keyword',
    'random_trending', 'random_popular', 'random_mostplayed', 'random_mostviewers', 'random_anticipated'))
SHOWN.update({
    'collection': 'movie', 'stars_in_movies': 'movie', 'crew_in_movies': 'movie', 'stars_in_tvshows': 'tv', 'crew_in_tvshows': 'tv',
    'trakt_dropped': 'tv', 'trakt_myairing': 'tv'})
SHOWN.update(dict.fromkeys((
    'stars_in_both', 'crew_in_both', 'credits_in_both', 'tmdb_list', 'tmdb_v4_list', 'tvdb_award_category', 'scoped_search',
    'anime_recommendations', 'anime_genre_pick', 'random_trendinglists', 'random_popularlists', 'random_likedlists', 'random_mylists'), 'both'))
MOVIES_ONLY = ('trakt_ondeck_unwatched', 'trakt_calendar')  # their TV side is episodes
# Another list on every build: a pick on the opened list reopens the list it became
PICKS_ANEW = (
    'trakt_becauseyouwatched', 'trakt_becausemostwatched', 'anime_genre_pick', 'random_genres', 'random_keyword',
    'random_trendinglists', 'random_popularlists', 'random_likedlists', 'random_mylists')


def shown_media(params):
    """'movie', 'tv' or 'both' for a list of titles sorted and filtered as it is shown; '' for any other."""
    info = params.get('info')
    if info not in SHOWN or str(params.get('fastsearch') or '').lower() == 'true':  # search as you type: no menus
        return ''
    media = SHOWN[info] or params.get('tmdb_type')
    if info == 'scoped_search' and params.get('search_media') in ('movie', 'tv'):
        media = params['search_media']
    if info in MOVIES_ONLY and media != 'movie':
        return ''
    return media if media in ('movie', 'tv', 'both') else ''


def row_only_options(params):
    """Sorts of a list that is not one of the user's own: they rearrange the titles it shows."""
    if not shown_media(params):
        return []
    return [k for k in OPTIONS if k in ROW_ONLY_SORTS]


def row_only_choice(name):
    key = _read(ROW_FILE).get(name)
    return key if key in ROW_ONLY_SORTS and skin_has_menus() else None


def shown_remembered(params):
    """The sort remembered for an opened list that is sorted as shown, when its address names none; else ''."""
    if params.get(PARAM) or not get_setting(SETTING):
        return ''
    key = _read().get(_list_id(params))
    return key if key in ROW_ONLY_SORTS else ''


def is_own_tile(item):
    """A Next page tile that opens one of your own lists (a random list turned into one): a page pick does not go with it."""
    if isinstance(item, dict):
        from urllib.parse import urlsplit, parse_qsl
        info = dict(parse_qsl(urlsplit(item.get('url') or '').query)).get('info')
    else:
        info = (getattr(item, 'params', None) or {}).get('info')
    return info in SUPPORT


def _tag_next_page(item, key):
    """The Next page tile (built item, or saved one as a dict) takes the sort to the page it opens."""
    if is_own_tile(item):
        return
    if isinstance(item, dict):
        url = item.get('url') or ''
        if 'page=' in url and PARAM + '=' not in url:
            item['url'] = f'{url}&{PARAM}={key}'
    elif getattr(item, 'next_page', None):
        item.params[PARAM] = key


def _number(value):
    try:
        return float(value or 0)
    except (TypeError, ValueError):
        return 0.0


def sort_shown(items, key):
    """Finished titles (built items, or saved ones as dicts) in the picked order; no value = after the others, Next page last.
    A row that stands before the first title (Restore Dropped Shows) stays first."""
    from tmdbhelper.lib.items.globalsort import _title_key
    _, field, how, _ = OPTIONS[key]

    def part(i, name):
        return (i.get(name) if isinstance(i, dict) else getattr(i, name, None)) or {}

    def value(i):
        labels = part(i, 'infolabels')
        if field == 'title':
            return _title_key({'title': labels.get('title')})
        if field == 'released':
            return str(labels.get('premiered') or '')[:10]
        if field == 'popularity':
            return _number(part(i, 'infoproperties').get('popularity'))
        return _number(labels.get('rating' if field == 'percentage' else 'votes'))

    def is_title(i):
        return part(i, 'infolabels').get('mediatype') in ('movie', 'tvshow')

    items = [i for i in items if i]
    first = next((x for x, i in enumerate(items) if is_title(i)), len(items))
    titles = [(value(i), i) for i in items[first:] if is_title(i)]
    rest = [i for i in items[first:] if not is_title(i)]
    known = sorted((t for t in titles if t[0]), key=lambda t: t[0], reverse=how == 'desc')
    for i in items[:first] + rest:
        _tag_next_page(i, key)
    return items[:first] + [i for _, i in known] + [i for v, i in titles if not v] + rest


def row_choice(params):
    """The sort saved for this widget row, or None."""
    options = get_options(params)
    if not options or params.get(PARAM) or not skin_has_menus():
        return None
    key = _read(ROW_FILE).get(row_id(params))
    return key if key in options else None


def _params_of(paramstring):  # as items/router.py reads it
    from jurialmunkey.parser import parse_paramstring, reconfigure_legacy_params
    return reconfigure_legacy_params(**parse_paramstring(paramstring))


def row_suffix(params):
    """What the picks of an own-list row add to its address: always sort, then genre, so both sides name one saved copy."""
    from tmdbhelper.lib.items.listgenre import row_choice as genre_choice, is_asked
    key = row_choice(params)
    genre = genre_choice(params) if params.get('info') in SUPPORT or is_asked(params) else ''
    return (f'&{PARAM}={key}' if key else '') + (f'&list_genre={genre}' if genre else '')


def row_paramstring(paramstring):
    """The address a row with a saved sort or genre is built and saved under."""
    return paramstring + row_suffix(_params_of(paramstring))


def row_command(name, target=''):
    """Context menu command of a title in a widget row: it carries the row, as Home cannot be asked which one it is.
    target: the address a list that picks anew turned into, for when the row is open as a list."""
    from urllib.parse import quote
    path = f',path={quote(target, safe="")}' if target else ''
    return f'RunScript(plugin.video.themoviedb.helper,sort_widget_row,row={quote(name, safe="")}{path})'


def current_command(target=''):
    """Context menu command of a title in an opened list; target as for row_command."""
    from urllib.parse import quote
    path = f',path={quote(target, safe="")}' if target else ''
    return f'RunScript(plugin.video.themoviedb.helper,sort_current_list{path})'


def _on_screen(path=None):
    """The params of the list a pick is for: the address on screen, or the one a list that picks anew turned into."""
    from urllib.parse import urlsplit, parse_qsl, unquote
    from tmdbhelper.lib.addon.plugin import get_infolabel
    query = unquote(path) if path else urlsplit(get_infolabel('Container.FolderPath')).query
    params = dict(parse_qsl(query))
    if 'type' in params:
        params['tmdb_type'] = params.pop('type')
    return params


def _pick(options, current):
    """The "Sort by" dialog: 0 = Default order, n = options[n - 1], -1 = cancelled."""
    from xbmcgui import Dialog
    labels = [get_localized(STRING_DEFAULT)] + [get_localized(OPTIONS[k][0]) for k in options]
    preselect = options.index(current) + 1 if current in options else 0
    return Dialog().select(get_localized(STRING_MENU), labels, preselect=preselect)


def sort_widget_row(row=None, path=None, **kwargs):
    """RunScript from the context menu of a widget row: the pick is kept for that row and the row reloads."""
    from urllib.parse import unquote, parse_qsl
    if get_condvisibility('Window.IsVisible(MyVideoNav.xml)'):
        return sort_current_list(path=path)  # a widget address opened as a list carries this menu too
    name = unquote(row or '')
    params = dict(parse_qsl(name))
    own = menu_options(params)
    options = own or row_only_options(params)
    if not options:
        return
    current = _read(ROW_FILE).get(name)
    x = _pick(options, current)
    if x == -1:
        return
    key = options[x - 1] if x else None
    if key == current and key != 'random':
        return
    from tmdbhelper.lib.items.widget_cache import forget_row_sorts
    from tmdbhelper.lib.script.method.kodi_utils import reload_widgets
    _store(ROW_FILE, name, key)
    if own:  # only these rows change their address with the sort
        forget_row_sorts(lambda ps: row_id(_params_of(ps)) == name)
    reload_widgets(invalidate=False)  # only asks the skin for the rows again: no saved list is dropped, no bridge run


_override = threading.local()


def get_override():
    """The sort key picked for the MDBList / Simkl / WeTrakr list being built on this thread, or None."""
    return getattr(_override, 'value', None)


def apply(params, browsing=False):
    """Turn the list's choice into what the list code reads. Called once as the list is set up; changes params in place.
    browsing: the list is open in the video window, the only place a remembered choice is used. Returns the key used."""
    _override.value = None
    options = get_options(params)
    if not options:
        return
    key = params.get(PARAM)
    if not key and browsing and not params.get('sort_by') and get_setting(SETTING):
        key = _read().get(_list_id(params))
    if key not in options:
        return
    params[PARAM] = key
    _, sort_by, sort_how, extended = OPTIONS[key]
    if not params['info'].startswith('trakt_'):
        _override.value = key
        return key
    params['sort_by'] = sort_by
    if sort_how:
        params['sort_how'] = sort_how
    else:
        params.pop('sort_how', None)
    if extended and params['info'] == 'trakt_userlist' and params.get('extended') != 'inprogress':
        params['extended'] = extended
    return key


REPLACE = 'ListSortReplace'  # window property: the next build of this list takes the old list's place in Kodi's history


def _replace_token(params):
    return f'{_list_id(params)}|{params.get(PARAM) or ""}|{params.get("list_genre") or ""}'


def take_replace(params):
    """True once, for the listing Sort by has just asked for, so Back still goes where it went before."""
    from jurialmunkey.window import get_property
    from tmdbhelper.lib.items.listgenre import is_asked
    if not (get_options(params) or is_asked(params) or shown_media(params)) or get_property(REPLACE) != _replace_token(params):
        return False
    get_property(REPLACE, clear_property=True)
    return True


START = 'ListStart'  # window property: the address the Videos window was opened with; Back leaves the window only from there
LAST = 'ListLast'  # window property: the last of our lists built in that window


def _query(address):
    from urllib.parse import parse_qsl
    return dict(parse_qsl(str(address or '').partition('?')[2]))


def note_opened(paramstring):
    """Called for every list built in the Videos window: remember the address the window was opened with."""
    from jurialmunkey.parser import try_int
    from jurialmunkey.window import get_property
    from tmdbhelper.lib.addon.plugin import get_infolabel, PLUGINPATH
    folder = get_infolabel('Container.FolderPath') or ''
    own = f'?{paramstring}'
    last = get_property(LAST)
    get_property(LAST, set_property=own)
    if not folder.startswith(PLUGINPATH.rstrip('/')):
        get_property(START, clear_property=True)  # came in from another add-on or from Kodi's own lists
        return
    if _query(folder) != _query(own) or try_int(get_infolabel('Container.NumItems')):
        return  # opened from another of our lists, or a refresh
    if last == own:
        return  # back from a video or another window, or the window was reopened where it was left
    get_property(START, set_property=folder)


def opened_directly():
    """The list on screen (any page of it) is the one the Videos window was opened with."""
    from jurialmunkey.window import get_property
    from tmdbhelper.lib.addon.plugin import get_infolabel
    start, folder = get_property(START), get_infolabel('Container.FolderPath')
    if not start or not folder:
        return False
    if get_property('BaseWindow', prefix=-1):  # Bingie's own: closing the window would open its information dialog again
        return False
    skip = ['page', PARAM, 'list_genre', 'plugin_category', 'reload', 'lreload']  # a widget=true list's Next page carries reload
    if _query(start).get('info') in SUPPORT:
        skip += ['sort_by', 'sort_how', 'extended']  # your own list: apply() writes its sort into the Next page tile
    same = [{k: v for k, v in _query(i).items() if k not in skip} for i in (start, folder)]
    return start == folder or same[0] == same[1]


def reopen(params):
    """Show the list with the picks in params in place of the one on screen."""
    from jurialmunkey.window import get_property
    from tmdbhelper.lib.addon.plugin import executebuiltin, encode_url, PLUGINPATH
    path = encode_url(PLUGINPATH, **params)
    # Back leaves the window only from its start address, so a list the window was opened with moves that address along.
    # Not to the start address itself: Kodi would reopen the window on the page it was left on
    if opened_directly() and _query(path) != _query(get_property(START)):
        get_property(REPLACE, clear_property=True)
        get_property(START, set_property=path)
        executebuiltin(f'ReplaceWindow(Videos,"{path}",return)')
        return
    get_property(REPLACE, set_property=_replace_token(params))
    executebuiltin(f'Container.Update({path})')  # not ",replace": that wipes Kodi's history, so Back went to the add-on's root


def sort_current_list(path=None, **kwargs):
    """RunScript from the context menu: pick a sort for the list on screen and reopen it that way."""
    from tmdbhelper.lib.addon.plugin import encode_url, PLUGINPATH

    params = _on_screen(path)
    own = menu_options(params)  # your own list: its service sorts it, and sort_by is how. Elsewhere sort_by is part of the list
    options = own or row_only_options(params)
    if not options:
        return
    current = params.get(PARAM)
    if not current and get_setting(SETTING) and not (own and params.get('sort_by')):
        current = _read().get(_list_id(params))

    x = _pick(options, current)
    if x == -1:
        return
    key = options[x - 1] if x else None

    before = encode_url(PLUGINPATH, **params)
    sorted_address = bool(current or own and params.get('sort_by'))  # sort_by: opened from "Browse sorted list"
    for k in (PARAM, 'page') + (('sort_by', 'sort_how') if own else ()):
        params.pop(k, None)
    if own and params.get('extended') != 'inprogress':
        params.pop('extended', None)
    if get_setting(SETTING):
        remember(params, key)
    if not key and not sorted_address:
        return  # "Default order" on a list already in it
    params[PARAM] = key or DEFAULT
    path = encode_url(PLUGINPATH, **params)
    if path == before:
        return
    reopen(params)
