"""MyDramaList, Viki and Douban ratings for Korean, Japanese and Chinese live action, as rating properties for the skins
(monitor/common.py get_asian_ratings). Anime keeps MyAnimeList / AniList (api/anilist/scores.py), whose cache file is shared.

  mydramalist_rating, mydramalist_rank   from Kuryana (kuryana.tbdh.app, a free third-party reader of MyDramaList)
  douban_rating, douban_votes            from Douban's mobile address (unofficial)
  viki_rating                            from the search Viki's own website uses (unofficial); only titles Viki carries

Only the title, year, TMDb id and IMDb id of the title are sent. A wrong title's score is worse than none, so a hit is taken only
when its year is within one of TMDb's and its title matches, or when the id is exact. Viki gives no year: its hit needs
the same kind, country and title, and to have been added near TMDb's year (an older show Viki added late gets nothing). A later season's score is never used.

Douban: the page of an id is found through Wikidata (TMDb id -> Douban id, exact), else through Douban's search by IMDb id, else
by the original title. The search asks for a login after a few quick requests (403 need_login), so only one title per SEARCH_GAP
uses it and a refusal sets it aside for WALL_TTL. Never work around that refusal.

Saved on disk per title (scores 2 days, "not there" 3 days, Douban id 90 days). A lookup runs in its own thread and waits at most
WAIT seconds; a slower one finishes in the background and is served from the file next time. cache_only (read-ahead, season and
episode pages) makes no request.
"""
import re
import threading
import time
import unicodedata
from urllib.parse import quote

from tmdbhelper.lib.addon.logger import kodi_log
from tmdbhelper.lib.api.anilist.scores import _int, _offline, _read, _save, _valid, pick

KURYANA = 'https://kuryana.tbdh.app'
DOUBAN = 'https://m.douban.com/rexxar/api/v2'
WIKIDATA = 'https://query.wikidata.org/sparql'
VIKI = 'https://api.viki.io/v4/search.json'
VIKI_APP = '100000a'       # the id Viki's website sends, not a secret
BROWSER = 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36'
LANGUAGES = {'ko': ('korean',), 'ja': ('japanese',), 'zh': ('chinese', 'taiwanese', 'hong kong'), 'cn': ('hong kong', 'chinese')}
COUNTRIES = {'ko': ('韩国',), 'ja': ('日本',), 'zh': ('中国大陆', '中国台湾', '台湾', '中国香港', '香港'), 'cn': ('中国香港', '香港', '中国大陆')}
VIKI_COUNTRIES = {'ko': ('kr',), 'ja': ('jp',), 'zh': ('cn', 'tw', 'hk'), 'cn': ('hk', 'cn')}
VIKI_NATIVE = {'ko': ('ko',), 'ja': ('ja',), 'zh': ('zh', 'zt'), 'cn': ('zt', 'zh')}
KINDS = {'tv': ('drama', 'tv show'), 'movie': ('movie', 'special')}
LATER_SEASON = re.compile(
    r'第\s*(?:[二三四五六七八九]|十[一二三四五六七八九]?|[2-9]|1\d)\s*(?:季|期|シーズン|シリーズ)'
    r'|(?:season|series|시즌|シーズン)\s*(?:[2-9]|1\d)(?!\d)|(?<!\d)(?:2nd|3rd|[4-9]th)\s+season'
    r'|[^\d\s]\s+(?:[2-9]|II|III|IV)\s*(?:$|[:：(\-])', re.I)
FIRST_SEASON = re.compile(r'\s*(?:第\s*[一1]\s*季|(?:season|시즌|シーズン)\s*1)\s*$', re.I)
TIMEOUT, WAIT, SETTLE = 4, 2.5, 0.4
DAY = 24 * 3600
SCORES_TTL, NONE_TTL, ID_TTL, NO_ID_TTL = 2 * DAY, 3 * DAY, 90 * DAY, 7 * DAY
FAIL_TTL, WALL_TTL = 15 * 60, 30 * 60
SEARCH_GAP = 30          # seconds between titles that need Douban's search
MAX_DETAILS = 3
_state = threading.Lock()
_running, _latest = {}, [None]
_held_until = {}         # also in memory: the shared cache file can lose a write (Windows, file open in another thread)
_fails = {}              # failures in a row per source


class Unavailable(Exception):
    """Not asked now (set aside, or waiting for the search turn): nothing is saved, it is asked again later."""


class Failed(Unavailable):
    """A request for this title got no usable answer."""


def _held(name):
    now = time.time()
    return now < _held_until.get(name, 0) or bool(_valid(_read().get(name), now))


def _hold(name, ttl, on_disk=True):
    now = time.time()
    _held_until[name] = now + ttl
    if on_disk:
        _save({name: {'ts': now, 'ttl': ttl, 'v': 0}}, now)


def _refused(source, why, code=None):
    """A refusal (401/403/429) sets the source aside at once, another failure only when it is the second in a row."""
    with _state:
        _fails[source] = count = _fails.get(source, 0) + 1
    ttl = WALL_TTL if code in (401, 403, 429) else FAIL_TTL if count >= 2 else 0
    if ttl:
        kodi_log(f'Asian scores: {source} set aside for {ttl // 60} min: {why}', 1)
        _hold(f'wait:{source}', ttl)
    raise Failed()


def _json(source, url, params=None, headers=None, need=None):
    """The JSON of a 200 answer (holding the key `need`), None for a 404. Anything else raises Failed."""
    import requests
    if _held(f'wait:{source}'):
        raise Unavailable()
    try:
        response = requests.get(url, params=params, timeout=TIMEOUT, headers=headers or {'User-Agent': 'TMDbHelper'})
        code = response.status_code
        data = response.json() if code == 200 else None
    except Exception as exc:
        code, data = type(exc).__name__, None
    if code == 404:
        return None
    if code != 200 or not isinstance(data, dict):
        _refused(source, code, code)
    if need and need not in data:
        _refused(source, 'unexpected answer')       # a changed route or a block page is not "no such title"
    _fails.pop(source, None)
    return data


def _norm(text):
    text = unicodedata.normalize('NFKC', text if isinstance(text, str) else '').casefold()
    return ''.join(c for c in text if c.isalnum())


def _names(*texts):
    return {n for n in (_norm(t) for t in texts) if len(n) >= 2}


def _off(year, info):
    """Years between a candidate and TMDb's year (99 when it has none)."""
    return abs(_int(year) - info['year']) if _int(year) else 99


def _later_season(info, *names):
    """A name marks a later season that TMDb's own title does not."""
    marked = lambda text: isinstance(text, str) and bool(LATER_SEASON.search(unicodedata.normalize('NFKC', text)))
    if info['type'] != 'tv' or marked(info['title']) or marked(info['original']):
        return False
    return any(marked(n) for n in names)


def _texts(value):
    return [v for v in (value if isinstance(value, list) else [value]) if isinstance(v, str)]


# MyDramaList

def _mdl_props(hit):
    try:
        rating = float(hit.get('rating') or 0)
    except (TypeError, ValueError):
        rating = 0
    if rating <= 0:
        return {}
    out = {'mydramalist_rating': f'{rating:.1f}'}
    rank = _int(str(hit.get('ranking') or '').lstrip('#').replace(',', ''))
    if rank:
        out['mydramalist_rank'] = str(rank)
    return out


def _mdl_candidates(hits, info):
    kinds = {f'{country} {kind}' for country in LANGUAGES[info['language']] for kind in KINDS[info['type']]}
    own = _norm(info['title'])

    def kind_fits(h):
        if str(h.get('type') or '').lower() in kinds:
            return True
        # a re-cut listed as a "Special" has its own score: taken only when TMDb uses that very title
        return info['type'] == 'tv' and _is_special(h) and _norm(h.get('title')) == own

    return [h for h in hits if isinstance(h, dict) and h.get('slug') and _off(h.get('year'), info) <= 1
            and kind_fits(h) and not _later_season(info, h.get('title'))]


def _is_special(hit):
    return str(hit.get('type') or '').lower().endswith(' special')


def _mdl_match(detail, hit, info):
    """2: the native title is TMDb's original title. 1: only another name matches. 0: not this title."""
    data = (detail or {}).get('data') or {}
    others = data.get('others') or {}
    native, aka = _texts(others.get('native_title')), _texts(others.get('also_known_as'))
    title = re.sub(r'\s*\(\d{4}\)$', '', str(data.get('title') or ''))
    if _later_season(info, title, *native):
        return 0
    original = _norm(info['original'])
    if original and original in {_norm(n) for n in native}:
        return 2
    if _names(title, *native, *aka) & _names(info['title'], info['original']):
        return 1
    short = len(original) >= 3 and any(len(n) >= 3 and (original in n or n in original) for n in _names(*native))
    return 1 if short and _off(hit.get('year'), info) == 0 else 0    # one site keeps only the short native title


def _mdl(info):
    names, pool = _names(info['title'], info['original']), {}
    for query in dict.fromkeys(q.replace('/', ' ') for q in (info['title'], info['original']) if q):
        data = _json('kuryana', f'{KURYANA}/search/q/{quote(query, safe="")}', need='results')
        if data is None:
            continue
        hits = (data.get('results') or {}).get('dramas')
        if not isinstance(hits, list):
            _refused('kuryana', 'unexpected answer')
        found = _mdl_candidates(hits, info)
        exact = [h for h in found if _norm(h.get('title')) in names and _off(h.get('year'), info) == 0]
        if info['type'] == 'tv':
            exact = [h for h in exact if not _is_special(h)] or exact
        if len(exact) == 1:
            return _mdl_props(exact[0])
        pool = {**{h['slug']: h for h in found}, **pool}      # the native-title search ranks the right one first: its hits lead
    order = sorted(pool.values(), key=lambda h: (_norm(h.get('title')) not in names, info['type'] == 'tv' and _is_special(h), _off(h.get('year'), info)))
    strong, weak = [], []
    for hit in order[:MAX_DETAILS]:
        match = _mdl_match(_json('kuryana', f'{KURYANA}/id/{quote(hit["slug"], safe="")}'), hit, info)
        if match == 2:
            if _off(hit.get('year'), info) == 0:
                return _mdl_props(hit)
            strong.append(hit)
        elif match:
            weak.append(hit)
    # without the native title, only a single candidate, of the exact year, is safe
    if not strong and len(weak) == 1 and _off(weak[0].get('year'), info) == 0:
        strong = weak
    return _mdl_props(strong[0]) if len(strong) == 1 else {}


# Viki

def _viki_match(hit, info):
    if hit.get('type') != {'tv': 'series', 'movie': 'film'}[info['type']]:
        return False
    if (hit.get('origin') or {}).get('country') not in VIKI_COUNTRIES[info['language']]:
        return False
    added = _int(str(hit.get('created_at') or '')[:4])
    if added and not info['year'] - 1 <= added <= info['year'] + 2:
        return False                    # no year in the reply: added to Viki too early or late may be another version
    titles = hit.get('titles') or {}
    natives = [titles.get(k) for k in VIKI_NATIVE[info['language']]]
    if _later_season(info, titles.get('en'), *natives):
        return False
    original, native = _norm(info['original']), {n for n in map(_norm, natives) if n}
    if original and original in native:
        return True
    if not _names(titles.get('en')) & _names(info['title']):
        return False
    # the same English name: the native titles, where both sides have one, must not be two different ones
    return not (original and native) or any(original in n or n in original for n in native)


def _viki(info):
    for query in dict.fromkeys(q for q in (info['title'], info['original']) if q):
        data = _json('viki', VIKI, {'term': query, 'app': VIKI_APP, 'per_page': 10}, need='response')
        if data is None:
            continue
        hits = data.get('response')
        if not isinstance(hits, list):
            _refused('viki', 'unexpected answer')
        found = [h for h in hits if isinstance(h, dict) and _viki_match(h, info)]
        if len(found) > 1:
            return {}                   # two shows fit and there is no year to tell them apart
        if found:
            stats = found[0].get('review_stats') or {}
            try:
                rating = float(stats.get('average_rating') or 0)
            except (TypeError, ValueError):
                rating = 0
            return {'viki_rating': f'{rating:.1f}'} if rating > 0 else {}
    return {}


# Douban

def _douban_json(source, path, need, **params):
    return _json(source, f'{DOUBAN}/{path}', params or None, {'User-Agent': BROWSER, 'Referer': 'https://m.douban.com/'}, need)


def _wikidata(info):
    key, now = f'wikidata:{info["key"]}', time.time()
    entry = _read().get(key)
    if _valid(entry, now):
        return entry['v']
    prop = {'tv': 'P4983', 'movie': 'P4947'}[info['type']]
    query = f'SELECT DISTINCT ?d WHERE {{?i wdt:{prop} "{info["id"]}"; wdt:P4529 ?d}}'
    data = _json('wikidata', WIKIDATA, {'format': 'json', 'query': query}, need='results')
    ids = [b['d']['value'] for b in ((data or {}).get('results') or {}).get('bindings') or [] if _int(b['d']['value'])]
    _save({key: {'ts': now, 'ttl': NO_ID_TTL, 'v': ids}}, now)
    return ids


def _douban_same(subject, info, by_id):
    if not subject or _off(subject.get('year'), info) > 1:
        return False
    if _later_season(info, subject.get('title'), subject.get('original_title')):
        return False
    if by_id:
        return True
    if not set(_texts(subject.get('countries'))) & set(COUNTRIES[info['language']]):
        return False
    names = [FIRST_SEASON.sub('', n) for n in
             _texts(subject.get('title')) + _texts(subject.get('original_title')) + _texts(subject.get('aka'))]
    return bool(subject.get('is_tv')) == (info['type'] == 'tv') and bool(_names(*names) & _names(info['title'], info['original']))


def _douban_best(ids, info, by_id):
    """The matching subject whose year is closest to TMDb's (an exact year ends the search), or None."""
    best = None
    for douban_id in ids:
        subject = _douban_json('douban', f'subject/{douban_id}', 'id')
        if not _douban_same(subject, info, by_id):
            continue
        if best is None or _off(subject.get('year'), info) < _off(best.get('year'), info):
            best = subject
        if _off(best.get('year'), info) == 0:
            break
    return best


def _douban_search_turn():
    """One title per SEARCH_GAP may use the search; saved on disk so a restart does not forget it."""
    with _state:
        if _held('gap:doubansearch'):
            raise Unavailable()
        _hold('gap:doubansearch', SEARCH_GAP)


def _douban_find(info):
    try:
        ids = _wikidata(info)
    except Unavailable:
        ids = None            # Wikidata down: the search can still answer
    subject = _douban_best((ids or [])[:3], info, True)
    if subject:
        return subject
    _douban_search_turn()
    for query, by_id in ((info['imdb'], True), (info['original'] or info['title'], False)):
        if not query:
            continue
        data = _douban_json('doubansearch', 'search', 'subjects', type='movie', count=8, q=query)
        if data is None:
            _refused('doubansearch', 'search address not found')
        items = (data.get('subjects') or {}).get('items') or []
        found = [x['target'] for x in items if x.get('target_type') == info['type']
                 and (x.get('target') or {}).get('id') and _off(x['target'].get('year'), info) <= 1]
        found.sort(key=lambda t: _off(t.get('year'), info))
        subject = _douban_best([t['id'] for t in found[:1 if by_id else 2]], info, by_id)
        if subject:
            return subject
    if ids is None:
        raise Failed()        # not "not on Douban": the exact id could not be asked
    return {}


def _douban(info):
    key, now = f'doubanid:{info["key"]}', time.time()
    entry = _read().get(key)
    if _valid(entry, now):
        subject = (_douban_json('douban', f'subject/{entry["v"]}', 'id') or {}) if entry['v'] else {}
    else:
        subject = _douban_find(info)
        found = _int(subject.get('id')) or 0
        _save({key: {'ts': now, 'ttl': ID_TTL if found else NO_ID_TTL, 'v': found}}, now)
    rating = subject.get('rating') or {}
    if not rating.get('value'):
        return {}
    return {'douban_rating': f'{float(rating["value"]):.1f}', 'douban_votes': str(_int(rating.get('count')) or 0)}


# Lookup

SOURCES = {'mdl': _mdl, 'viki': _viki, 'douban': _douban}
AT = {'mdl': 'wait:kuryana', 'viki': 'wait:viki', 'douban': 'wait:douban'}


def _saved(key):
    """(properties saved for the title, names of the sources with no valid answer)"""
    table, now, out, missing = _read(), time.time(), {}, []
    for source in SOURCES:
        entry = table.get(f'{source}:{key}')
        if _valid(entry, now):
            out.update(entry.get('v') or {})
        else:
            missing.append(source)
    return out, missing


def _one(source, info):
    name = f'{source}:{info["key"]}'
    try:
        value = SOURCES[source](info)
    except Failed:
        return _hold(f'title:{name}', FAIL_TTL, on_disk=False)
    except Unavailable:
        return _hold(f'title:{name}', SEARCH_GAP, on_disk=False)
    except Exception as exc:
        kodi_log(f'Asian scores: {source} failed: {type(exc).__name__}', 1)
        return _hold(f'title:{name}', FAIL_TTL, on_disk=False)
    now = time.time()
    _save({name: {'ts': now, 'ttl': SCORES_TTL if value else NONE_TTL, 'v': value}}, now)


def _work(info, missing):
    try:
        time.sleep(SETTLE)                      # scrolling past: a newer title took over, ask nothing
        if _latest[0] != info['key']:
            return
        threads = [threading.Thread(target=_one, args=(source, info), daemon=True) for source in missing]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
    finally:
        with _state:
            if _running.get(info['key']) is threading.current_thread():
                del _running[info['key']]


def focus(tmdb_type, tmdb_id):
    """The title now under the cursor, whatever it is: a title scrolled past is then not asked."""
    _latest[0] = f'{tmdb_type}:{_int(tmdb_id)}'


def lookup(tmdb_type, tmdb_id, info, cache_only=False, wait=WAIT):
    """info: title, original, year, language, imdb. Returns whatever is saved within `wait` seconds, one source alone too."""
    if tmdb_type not in ('movie', 'tv') or not _int(tmdb_id) or info.get('language') not in LANGUAGES:
        return {}
    key = f'{tmdb_type}:{_int(tmdb_id)}'
    if not cache_only:
        _latest[0] = key
    out, missing = _saved(key)
    if cache_only or not info.get('title') or not _int(info.get('year')):
        return out
    now = time.time()
    missing = [s for s in missing if now >= _held_until.get(f'title:{s}:{key}', 0) and not _held(AT[s])]
    if not missing:
        return out
    if pick(_offline(_int(tmdb_id)) or [], tmdb_type):
        return {}                               # anime has MyAnimeList / AniList
    info = {**info, 'key': key, 'type': tmdb_type, 'id': _int(tmdb_id), 'year': _int(info['year'])}
    with _state:
        worker = _running.get(key)
        if worker is None:
            worker = _running[key] = threading.Thread(target=_work, args=(info, missing), daemon=True)
            worker.start()
    worker.join(wait)
    return _saved(key)[0]
