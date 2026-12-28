"""'Genre' in the context menu of titles, directly above 'Sort by' (movie, TV, anime and Asian lists).

The same lists and rows as Sort by. The user's own lists carry the pick in their path as list_genre=<key> and are
filtered as a whole before they are cut into pages. Every other list of titles filters the ones on the page, as they are
shown. Anime titles outside the AniList lists are asked of AniList by id. Nothing here runs until a genre is picked. A title's genres: what the service's row carries, TMDb's genre ids and
TMDb's keywords (for the genres TMDb does not have). A pick that matches nothing shows the list unfiltered.
"""
import threading
from contextlib import contextmanager
from tmdbhelper.lib.addon.plugin import get_setting, get_localized, get_condvisibility
from tmdbhelper.lib.items import listsort
from tmdbhelper.lib.api.anilist.genres import GENRES as ANIME_GENRES

PARAM = 'list_genre'
ALL = 'all'
FILE = 'special://profile/addon_data/plugin.video.themoviedb.helper/list_genre.json'
ROW_FILE = 'special://profile/addon_data/plugin.video.themoviedb.helper/widget_genre.json'
INDEX = 'special://profile/addon_data/plugin.video.themoviedb.helper/title_genres.json'
INDEX_DAYS = 30  # then the whole file starts again, so a title's changed genres are picked up
NOTE = 'ListGenreNote'  # window property: set by a pick, so "no such titles" is said once
STRING_MENU = 515  # Kodi's "Genre"
STRING_ALL = 32916
STRING_NONE = 32917
STRING_NONE_CHECKED = 32943  # nothing so far, with pages left unchecked
MAX_LOOKUPS = 100  # titles not in the cache that one build may ask TMDb for
M, T, B = 'movie', 'tv', 'both'

# key: (label: TMDb genre id (negative) or string id, where the menu offers it, TMDb genre ids, service slugs, TMDb keywords)
GENRES = {
    'action': (-28, M, (28, 10759), ('action',), ()),
    'adventure': (-12, M, (12, 10759), ('adventure',), ()),
    'action-adventure': (-10759, T, (10759,), ('action', 'adventure'), ()),
    'animation': (-16, B, (16,), ('animation',), ()),
    'comedy': (-35, B, (35,), ('comedy',), ()),
    'crime': (-80, B, (80,), ('crime',), ()),
    'documentary': (-99, B, (99,), ('documentary',), ()),
    'drama': (-18, B, (18,), ('drama',), ()),
    'family': (-10751, B, (10751,), ('family',), ()),
    'fantasy': (-14, M, (14, 10765), ('fantasy',), ()),
    'scifi-fantasy': (-10765, T, (10765,), ('science-fiction', 'fantasy', 'sci-fi'), ()),
    'history': (-36, B, (36,), ('history',), ('history',)),
    'horror': (-27, B, (27,), ('horror',), ('horror',)),
    'kids': (-10762, T, (10762,), ('kids', 'children'), ()),
    'music': (-10402, M, (10402,), ('music',), ()),
    'mystery': (-9648, B, (9648,), ('mystery',), ()),
    'news': (-10763, T, (10763,), ('news',), ()),
    'reality': (-10764, T, (10764,), ('reality',), ()),
    'romance': (-10749, B, (10749,), ('romance',), ('romance',)),
    'science-fiction': (-878, M, (878, 10765), ('science-fiction', 'sci-fi'), ()),
    'soap': (-10766, T, (10766,), ('soap',), ()),
    'talk': (-10767, T, (10767,), ('talk', 'talk-show'), ()),
    'thriller': (-53, B, (53,), ('thriller',), ('thriller', 'psychological thriller')),
    'tv-movie': (-10770, M, (10770,), ('tv-movie',), ()),
    'war': (-10752, M, (10752, 10768), ('war',), ()),
    'war-politics': (-10768, T, (10768,), ('war',), ()),
    'western': (-37, B, (37,), ('western',), ()),
    # genres TMDb does not have
    'superhero': (32918, B, (), ('superhero',), ('superhero',)),
    'holiday': (32919, B, (), ('holiday',), ('christmas', 'holiday')),
    'musical': (32920, B, (), ('musical',), ('musical',)),
    'biography': (32921, B, (), ('biography',), ('biography',)),
    'martial-arts': (32922, B, (), ('martial-arts',), ('martial arts',)),
    'sport': (32923, B, (), ('sport', 'sports', 'sporting-event'), ('sports',)),
    'suspense': (32924, B, (), ('suspense',), ('suspense', 'suspenseful')),
    'film-noir': (32925, B, (), ('film-noir',), ('film noir', 'neo-noir')),
    'food': (32926, B, (), ('food',), ('food', 'cooking')),
    'travel': (32927, B, (), ('travel',), ('travel',)),
    'short': (32928, M, (), ('short',), ('short film',)),
    'mini-series': (32929, T, (), ('mini-series',), ('miniseries',)),
    'game-show': (32930, T, (), ('game-show',), ('game show',)),
    'indie': (32931, B, (), ('indie',), ('independent film',)),
    'podcast': (32932, B, (), ('podcast',), ('podcast',)),
}
_MIXED_SKIP = ('action-adventure', 'scifi-fantasy', 'war-politics')  # a mixed list's Action, Fantasy and War match the TV ones
_ASIAN_COUNTRIES = {'kr', 'cn', 'jp', 'th', 'tw', 'hk'}

# Asian Movies and Asian Drama. TMDb tags these by keyword (keyword ids, any of them) or by a genre id; it cannot OR the two.
# key: (label as in GENRES, TMDb genre id or 0, TMDb keyword ids), in menu order
_ROMANCE = (
    9840, 128, 157303, 289844, 324429, 248451, 282984, 240305, 282988, 323305, 282986, 10048, 9673, 165086, 7277, 182325, 3691,
    699, 304976, 212796, 324571, 212760, 389245)
ASIAN = {
    'asian-romance': (-10749, 0, _ROMANCE),
    'asian-romcom': (32937, 35, _ROMANCE),
    'asian-costume': (32938, 0, (
        195013, 12995, 248451, 15126, 373813, 192772, 232421, 15060, 5511, 191599, 250198, 236217, 289928, 382510, 256052, 1462,
        282633, 299333, 190446, 232750, 235497, 298506)),
    'asian-wuxia': (32939, 0, (234890, 184656, 779, 1400)),
    'asian-fantasy': (-14, 10765, ()),
    'asian-crime': (-80, 80, ()),
    'asian-mystery': (-9648, 9648, ()),
    'asian-thriller': (32940, 0, (9748, 316362, 288394, 10349, 12565, 50009, 374901, 314730, 313317, 319190)),
    'asian-action': (-28, 10759, ()),
    'asian-comedy': (-35, 35, ()),
    'asian-family': (-10751, 10751, ()),
    'asian-youth': (32941, 0, (
        6270, 10683, 293194, 10873, 235790, 190116, 13160, 295738, 41355, 285902, 41525, 33910, 201057, 212059, 269719, 221135,
        3616, 193400, 296608, 7920, 296473)),
    'asian-medical-law': (32942, 0, (
        11612, 3262, 258786, 13005, 208788, 263525, 161698, 362784, 384761, 428, 10909, 298545, 33519, 162813, 6148, 49950,
        222517, 284631)),
}

# Films have TMDb genres for more of these than TV does (all of them required); the rest use the keywords above
ASIAN_MOVIE_IDS = {
    'asian-romance': (10749,), 'asian-romcom': (10749, 35), 'asian-fantasy': (14,), 'asian-crime': (80,), 'asian-mystery': (9648,),
    'asian-thriller': (53,), 'asian-action': (28,), 'asian-comedy': (35,), 'asian-family': (10751,)}


def _asian_rule(key, movie):
    """(TMDb genre ids, TMDb keyword ids) this pick asks of a film or a drama."""
    if movie and key in ASIAN_MOVIE_IDS:
        return ASIAN_MOVIE_IDS[key], ()
    _, genre_id, keyword_ids = ASIAN[key]
    return ((genre_id,) if genre_id else ()), keyword_ids


def _split(value):
    import re
    return set(re.split(r'[^a-z]+', str(value or '').lower())) - {''}


# The AniList lists: their Genre is another set of names (api/anilist/genres.py), and AniList does the filtering
ANIME = ('anime_season', 'anime_trending', 'anime_popular', 'anime_top100', 'anime_genre', 'anime_genre_pick')


def _flag(params, name):
    return str(params.get(name) or '').lower() == 'true'


def is_anime(params):
    return params.get('info') in ANIME and not any(_flag(params, k) for k in ('anime_only', 'asian_only'))


def anime_named(params):
    """The list's Genre is the anime one: AniList is asked for the list (is_anime), or all its titles are anime."""
    if is_anime(params):
        return True
    info = params.get('info') or ''
    if _flag(params, 'anime_only'):
        return bool(info in listsort.SUPPORT or listsort.shown_media(params))
    if info == 'anime_recommendations':
        return True
    if info == 'scoped_search':
        return params.get('search_scope') == 'anime'
    return info == 'trakt_calendar' and 'anime' in _split(params.get('genres'))


def _numbers(value):
    import re
    return set(re.findall(r'\d+', str(value or '').replace('%2C', ',').replace('%7C', '|')))


def _only_asian(countries):
    countries = _split(countries)
    return bool(countries) and countries <= _ASIAN_COUNTRIES


def asian_kind(params):
    """'asked': an Asian Movies or Asian Drama Discover list, which TMDb itself filters. 'shown': another list of those menus,
    filtered as shown. 'own': one of your own lists narrowed to Asian titles. '' for every other list."""
    if anime_named(params):
        return ''
    info = params.get('info') or ''
    if _flag(params, 'asian_only'):
        if info in listsort.SUPPORT:
            return 'own'
        return 'shown' if listsort.shown_media(params) else ''
    if info == 'scoped_search':
        return 'shown' if params.get('search_scope') == 'asian' else ''
    if info in ('asian_trending', 'asian_mostwatched', 'asian_movie_trending', 'asian_movie_mostwatched'):
        return 'shown'
    media = params.get('tmdb_type')
    if media not in (M, T):
        return ''
    if info.startswith('trakt_'):
        return 'shown' if listsort.shown_media(params) and _only_asian(params.get('countries')) else ''
    if info != 'discover' or not params.get('with_id') or not _only_asian(params.get('with_origin_country')):
        return ''
    left_out = _numbers(params.get('without_genres'))  # what the two menus always leave out
    if media == M:
        return 'asked' if {'16', '99'} <= left_out else ''
    return 'asked' if '18' in _numbers(params.get('with_genres')) and {'16', '10764', '10767'} <= left_out else ''


def is_asked(params):
    """A list whose service is asked for the Genre: anime (AniList) and Asian Discover (TMDb)."""
    return is_anime(params) or asian_kind(params) == 'asked'


def asian_choice(params):
    """The Genre this Asian Discover list is asked for, or ''."""
    key = params.get(PARAM)
    return key if asian_kind(params) == 'asked' and key in options(params) else ''


def asian_apply(params, key, tmdb_type=T):
    """The translated Discover query with the Genre added to it."""
    genre_ids, keyword_ids = _asian_rule(key, tmdb_type == M)
    params = dict(params)
    have = _numbers(params.get('with_genres'))
    add = [str(i) for i in genre_ids if str(i) not in have]
    if add:
        params['with_genres'] = '%2C'.join(([str(params['with_genres'])] if params.get('with_genres') else []) + add)
    if keyword_ids:
        params['with_keywords'] = '%7C'.join(str(i) for i in keyword_ids)
    return params


def _asian_match(key, details, ids=(), movie=False):
    genre_ids, keyword_ids = _asian_rule(key, movie)
    if not set(genre_ids) <= set(ids) | {i.get('id') for i in details.get('genres') or []}:
        return False
    if not keyword_ids:
        return True
    keywords = details.get('keywords') or {}
    keywords = (keywords.get('keywords') or keywords.get('results') or []) if isinstance(keywords, dict) else []
    return any(i.get('id') in keyword_ids for i in keywords)


def valid_key(params, key):
    if asian_kind(params):
        return key in options(params)
    return key in (ANIME_GENRES if anime_named(params) else GENRES)


def anime_choice(params):
    """The Genre this anime list is asked for, or ''."""
    key = params.get(PARAM)
    return key if is_anime(params) and key in ANIME_GENRES else ''


def allowed(params):
    """A list of titles that can be filtered; Next Up lists are episodes."""
    info = params.get('info') or ''
    if info.endswith('_nextup'):
        return False
    if anime_named(params) or asian_kind(params):
        return True
    return info in listsort.SUPPORT or bool(listsort.shown_media(params))


def options(params):
    if anime_named(params):
        return list(ANIME_GENRES)
    media = listsort.shown_media(params) or params.get('tmdb_type')
    if asian_kind(params):  # a list that already asks for a keyword keeps it: only the genre-id picks fit
        movie = media == M
        return [k for k in ASIAN if not (params.get('with_keywords') and _asian_rule(k, movie)[1])]
    if media in (M, T):
        return [k for k, v in GENRES.items() if v[1] in (media, B)]
    return [k for k in GENRES if k not in _MIXED_SKIP]


def _genre_ids():
    """TMDb's genre names in the add-on's language: {name: id}."""
    from tmdbhelper.lib.api.tmdb.api import TMDb
    return TMDb().genres or {}


def label(key, names=None):
    if key in ANIME_GENRES:
        return ANIME_GENRES[key][0]
    number = (GENRES.get(key) or ASIAN[key])[0]
    if number > 0:
        return get_localized(number)
    names = {v: k for k, v in (_genre_ids() if names is None else names).items()}
    return names.get(-number) or key.replace('-', ' ').title()


def _slug(value):
    return str(value).strip().lower().replace(' & ', '-').replace(' ', '-')


def _matches(key, ids=(), slugs=(), keywords=()):
    _, _, want_ids, want_slugs, want_keywords = GENRES[key]
    return bool(set(want_ids).intersection(ids) or set(want_slugs).intersection(slugs) or set(want_keywords).intersection(keywords))


def _facts(details):
    """[TMDb genre ids, the keywords a genre here goes by, the keyword ids an Asian genre goes by]: all the filter needs."""
    keywords = details.get('keywords') or {}
    keywords = (keywords.get('keywords') or keywords.get('results') or []) if isinstance(keywords, dict) else []
    wanted = {k for v in GENRES.values() for k in v[4]}
    asian = {k for v in ASIAN.values() for k in v[2]}
    return [
        [i.get('id') for i in details.get('genres') or []],
        [n for n in (str(i.get('name') or '').lower() for i in keywords) if n in wanted],
        [i.get('id') for i in keywords if i.get('id') in asian]]


def _details_match(key, details):
    ids, keywords = _facts(details)[:2]
    return _matches(key, ids=ids, keywords=keywords)


def _hit(key, facts, movie):
    """Whether a title with these saved facts is of the picked genre."""
    if key not in ASIAN:
        return _matches(key, ids=facts[0], keywords=facts[1])
    genre_ids, keyword_ids = _asian_rule(key, movie)
    return set(genre_ids) <= set(facts[0]) and (not keyword_ids or bool(set(keyword_ids) & set(facts[2])))


class _Index:
    """The facts of every title filtered so far: reading each one's full details on every page took seconds on a long list."""

    def __init__(self):
        import time
        data = listsort._read(INDEX)
        if time.time() - (data.get('made') or 0) > INDEX_DAYS * 86400:
            data = {'made': int(time.time()), 'titles': {}}
        self.data, self.titles, self.changed = data, data.setdefault('titles', {}), False

    def get(self, api, tmdb_type, tmdb_id, asian=False):
        name = f'{tmdb_type}.{tmdb_id}'
        facts = self.titles.get(name)
        if facts is None or (asian and len(facts) < 3):  # saved before 7.5.221: no Asian keyword ids
            details = _details(api, tmdb_type, tmdb_id)
            if not details:
                return None
            self.put(tmdb_type, tmdb_id, _facts(details))
            facts = self.titles[name]
        return facts

    def put(self, tmdb_type, tmdb_id, facts):
        self.titles[f'{tmdb_type}.{tmdb_id}'] = facts
        self.changed = True

    def save(self):
        if not self.changed:
            return
        import json
        import os
        import xbmcvfs
        from tmdbhelper.lib.items.widget_cache import _write_atomic
        path = xbmcvfs.translatePath(INDEX)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        _write_atomic(path, json.dumps(self.data, separators=(',', ':')))


def _api():
    from tmdbhelper.lib.api.tmdb.api import TMDb
    return TMDb()


def _details(api, tmdb_type, tmdb_id, network=False):
    """The details as the item builder asks for them, so it is the same cache entry. Without network: even an expired one."""
    kwargs = {} if network else {'cache_only': True}
    return api.get_request_lc(tmdb_type, tmdb_id, append_to_response=api.append_to_response, **kwargs) or {}


def _row_title(row):
    """(tmdb_type, tmdb_id, service genre slugs) of a list row: a service's dict or a Trakt item; None for anything else."""
    part = (lambda name: row.get(name)) if isinstance(row, dict) else (lambda name: getattr(row, name, None))
    labels = part('infolabels') or {}
    media = part('mediatype') or labels.get('mediatype') or part('type')
    tmdb_type = {'movie': M, 'show': T, 'tv': T, 'tvshow': T}.get(media)
    if not tmdb_type:
        return
    inner = part(media) if isinstance(part(media), dict) else {}
    ids = inner.get('ids') or part('ids') or {}
    tmdb_id = (part('unique_ids') or {}).get('tmdb') or ids.get('tmdb') or part('tmdb_id') or part('id')
    genres = part('genres') or part('genre') or labels.get('genre') or inner.get('genres') or []
    if isinstance(genres, str):
        genres = [genres]
    slugs = [_slug(i.get('slug') or i.get('name') or i.get('title') or '') if isinstance(i, dict) else _slug(i) for i in genres]
    return (tmdb_type, str(tmdb_id), slugs) if tmdb_id else None


_local = threading.local()


@contextmanager
def scope(key):
    """The genre of the list being built on this thread. It ends with the build: a service thread lives on."""
    _local.key = key if key in GENRES or key in ASIAN or key in ANIME_GENRES else ''
    try:
        yield
    finally:
        _local.key = ''


def request_params():
    """Extra query for an MDBList list request: its titles' genres, asked for only while a genre is picked."""
    return {'append_to_response': 'genres'} if getattr(_local, 'key', '') in GENRES else {}


def filter_rows(rows):
    """One of the user's own lists, before it is cut into pages."""
    key = getattr(_local, 'key', '')
    if not key or not rows:
        return rows
    keep = _anime_keep(key, rows) if key in ANIME_GENRES else _tmdb_keep(key, rows)
    filtered = [row for row, wanted in zip(rows, keep) if wanted]
    if not filtered:
        note_none(key)
        return rows
    clear_note(key)
    return filtered


def _tmdb_keep(key, rows):
    """Which rows are of a general or Asian genre: the service's own names, then TMDb's genres and keywords."""
    api, index, asian = _api(), _Index(), key in ASIAN
    keep, unknown = [False] * len(rows), {}
    for x, row in enumerate(rows):
        title = _row_title(row)
        if not title:
            continue
        tmdb_type, tmdb_id, slugs = title
        if not asian and _matches(key, slugs=slugs):
            keep[x] = True
            continue
        facts = index.get(api, tmdb_type, tmdb_id, asian=asian)
        if facts:
            keep[x] = _hit(key, facts, tmdb_type == M)
        elif asian or not slugs or not GENRES[key][2]:  # nothing known, or a genre only TMDb's keywords can tell
            unknown.setdefault((tmdb_type, tmdb_id), []).append(x)
    if unknown:
        _look_up(api, key, unknown, keep, index)
    index.save()
    return keep


def _anime_names(titles):
    """{(tmdb_type, tmdb_id): the AniList genres and tags of the title}: the saved ones, then AniList, 50 titles a request."""
    index, found = _Index(), {}
    for title in titles:
        saved = index.titles.get('anime.%s.%s' % title)
        if saved is not None:
            found[title] = saved
    ask = [t for t in dict.fromkeys(titles) if t not in found]
    if ask:
        from tmdbhelper.lib.api.anilist.genres import of_titles
        failed = []
        answered = of_titles(ask, failed)
        if failed:
            _local.anime_failed = True
        for title, names in answered.items():
            found[title] = index.titles['anime.%s.%s' % title] = names
            index.changed = True
        index.save()
    return found


def anime_unanswered(clear=False):
    """True when AniList failed to answer on this thread since the last clear."""
    failed = getattr(_local, 'anime_failed', False)
    if clear:
        _local.anime_failed = False
    return failed


def _anime_keep(key, rows):
    titles = [_row_title(row) for row in rows]
    names = _anime_names([t[:2] for t in titles if t])
    wanted = ANIME_GENRES[key][2]
    return [bool(t) and wanted in names.get(t[:2], ()) for t in titles]


def _look_up(api, key, unknown, keep, index):
    from tmdbhelper.lib.addon.thread import ParallelThread
    titles = list(unknown)[:MAX_LOOKUPS]
    if len(unknown) > MAX_LOOKUPS:
        from tmdbhelper.lib.addon.logger import kodi_log
        kodi_log(f'Genre filter: {len(unknown) - MAX_LOOKUPS} titles not looked up yet', 1)

    def look_up(title):
        details = _details(api, *title, network=True)
        return title, _facts(details) if details else None

    with ParallelThread(titles, look_up) as pt:
        results = pt.queue
    for result in results:
        if not result or not result[1]:
            continue
        index.put(*result[0], result[1])
        if _hit(key, result[1], result[0][0] == M):
            for x in unknown[result[0]]:
                keep[x] = True


def filter_shown(items, key, first_page=True, fetch=False):
    """Finished titles (built items, or saved ones as dicts) of a list filtered as shown: the ones of the genre, Next page kept.
    fetch: an opened list asks TMDb for a title whose details are not saved (a row never waits for that)."""
    if (key not in GENRES and key not in ASIAN and key not in ANIME_GENRES) or not items:
        return items

    def part(i, name):
        return (i.get(name) if isinstance(i, dict) else getattr(i, name, None)) or {}

    def title_of(i):
        tmdb_id = part(i, 'unique_ids').get('tmdb')
        media = {'movie': M, 'tvshow': T}.get(part(i, 'infolabels').get('mediatype'))
        return (media, str(tmdb_id)) if media and tmdb_id else None

    if key in ANIME_GENRES:
        anime = _anime_names([t for t in (title_of(i) for i in items if i) if t])
    else:
        names, api = _genre_ids(), _api()

    def wanted(i, mediatype):
        if key in ANIME_GENRES:
            return ANIME_GENRES[key][2] in anime.get(title_of(i), ())
        genres = part(i, 'infolabels').get('genre') or []
        genres = [genres] if isinstance(genres, str) else genres
        if key in ASIAN:
            tmdb_id = part(i, 'unique_ids').get('tmdb')
            movie = mediatype == 'movie'
            details = _details(api, M if movie else T, tmdb_id, network=fetch) if tmdb_id else {}
            return _asian_match(key, details, [names.get(g) for g in genres], movie)
        if _matches(key, ids=[names.get(g) for g in genres], slugs=[_slug(g) for g in genres]):
            return True
        if genres and not GENRES[key][4]:
            return False  # its genres are known and keywords could not add this one
        tmdb_id = part(i, 'unique_ids').get('tmdb')
        return bool(tmdb_id) and _details_match(key, _details(api, M if mediatype == 'movie' else T, tmdb_id, network=fetch))

    result, titles, found, more = [], 0, 0, False
    for i in items:
        if not i:
            continue
        mediatype = part(i, 'infolabels').get('mediatype')
        if mediatype not in ('movie', 'tvshow'):
            more = more or _leads_on(i)
            _tag_next_page(i, key)
        else:
            titles += 1
            if not wanted(i, mediatype):
                continue
            found += 1
        result.append(i)
    if titles and not found and first_page:  # never an empty row: its titles are where the menu is
        note_none(key, more=more)
        return items
    if found:
        clear_note(key)
    return result


def surely_not(item, key, names):
    """True when a list row, as TMDb or Trakt sent it, certainly is not of the genre: its details are then never asked for.
    names: _genre_ids()."""
    if not isinstance(item, dict) or item.get('next_page') or (key not in GENRES and key not in ASIAN):
        return False
    labels = item.get('infolabels') or {}
    genres = labels.get('genre') or []
    genres = [genres] if isinstance(genres, str) else genres
    if labels.get('mediatype') not in ('movie', 'tvshow') or not genres or any(g not in names for g in genres):
        return False
    ids = [names[g] for g in genres]
    if key in ASIAN:
        return not set(_asian_rule(key, labels['mediatype'] == 'movie')[0]) <= set(ids)
    if GENRES[key][4]:
        return False  # its keywords can add this one
    return not _matches(key, ids=ids, slugs=[_slug(g) for g in genres])


def _leads_on(item):
    """A Next page tile of a list that is filtered page by page: pages after this one were not looked at."""
    if listsort.is_own_tile(item):  # one of the user's own lists: filtered whole, before paging
        return False
    if isinstance(item, dict):
        return 'page=' in (item.get('url') or '')
    return bool(getattr(item, 'next_page', None))


def _tag_next_page(item, key):
    if listsort.is_own_tile(item):
        return
    if isinstance(item, dict):
        url = item.get('url') or ''
        if 'page=' in url and PARAM + '=' not in url:
            item['url'] = f'{url}&{PARAM}={key}'
    elif getattr(item, 'next_page', None):
        item.params[PARAM] = key


def clear_note(key):
    """Something matched: the pick has had its answer, so a later empty build says nothing."""
    from jurialmunkey.window import get_property
    if get_property(NOTE) == key:
        get_property(NOTE, clear_property=True)


def note_none(key, more=False):
    from jurialmunkey.window import get_property
    if get_property(NOTE) != key:
        return
    get_property(NOTE, clear_property=True)
    from xbmcgui import Dialog
    message = get_localized(STRING_NONE_CHECKED if more else STRING_NONE)
    Dialog().notification('TMDbHelper', message.format(label(key)))


def saved_row(name):
    """The genre saved under this row id, or ''."""
    if not listsort.skin_has_menus():
        return ''
    key = listsort._read(ROW_FILE).get(name)
    return key if key in GENRES or key in ASIAN or key in ANIME_GENRES else ''


def row_choice(params):
    """The genre saved for this widget row, or ''."""
    if params.get(PARAM) or not allowed(params) or not listsort.skin_has_menus():
        return ''
    key = listsort._read(ROW_FILE).get(listsort.row_id(params))
    return key if key in options(params) else ''


def list_choice(params, browsing=False):
    """The genre named by this list's address, or the one remembered for it; '' for all."""
    if not allowed(params):
        return ''
    key = params.get(PARAM)
    if not key and browsing and get_setting(listsort.SETTING):
        key = listsort._read(FILE).get(listsort._list_id(params))
    return key if valid_key(params, key) else ''


def _pick(params, current):
    """The dialog: the chosen key, ALL, or None when cancelled."""
    from xbmcgui import Dialog
    names = {} if anime_named(params) else _genre_ids()
    choices = [(label(k, names), k) for k in options(params)]
    if not asian_kind(params):
        choices.sort()  # the Asian ones keep their own order
    keys = [ALL] + [k for _, k in choices]
    x = Dialog().select(
        get_localized(STRING_MENU), [get_localized(STRING_ALL)] + [n for n, _ in choices],
        preselect=keys.index(current) if current in keys else 0)
    return None if x == -1 else keys[x]


def _flag_pick(key):
    from jurialmunkey.window import get_property
    get_property(NOTE, set_property=key) if key != ALL else get_property(NOTE, clear_property=True)


def genre_widget_row(row=None, path=None, **kwargs):
    """RunScript from the context menu of a widget row: the pick is kept for that row and the row reloads."""
    from urllib.parse import unquote, parse_qsl
    if get_condvisibility('Window.IsVisible(MyVideoNav.xml)'):
        return genre_current_list(path=path)
    name = unquote(row or '')
    params = dict(parse_qsl(name))
    if not allowed(params):
        return
    current = listsort._read(ROW_FILE).get(name) or ALL
    key = _pick(params, current)
    if key is None or key == current:
        return
    from tmdbhelper.lib.items.widget_cache import forget_row_sorts
    from tmdbhelper.lib.script.method.kodi_utils import reload_widgets
    listsort._store(ROW_FILE, name, None if key == ALL else key)
    _flag_pick(key)
    if params.get('info') in listsort.SUPPORT or is_asked(params):  # only these rows change their address with the pick
        forget_row_sorts(lambda ps: listsort.row_id(listsort._params_of(ps)) == name)
    reload_widgets(invalidate=False)


def genre_current_list(path=None, **kwargs):
    """RunScript from the context menu: pick a genre for the list on screen and reopen it that way."""

    params = listsort._on_screen(path)
    if not allowed(params):
        return
    current = params.get(PARAM)
    if not current and get_setting(listsort.SETTING):
        current = listsort._read(FILE).get(listsort._list_id(params))
    current = current or ALL
    key = _pick(params, current)
    if key is None or key == current:
        return
    if get_setting(listsort.SETTING):
        listsort._store(FILE, listsort._list_id(params), None if key == ALL else key)
    params.pop('page', None)
    params[PARAM] = key  # "all" stays in the address, so Kodi cannot answer with a saved page
    _flag_pick(key)
    listsort.reopen(params)
