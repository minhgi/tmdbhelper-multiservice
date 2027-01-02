"""'Watched seasons' and 'Watched episodes' entries of the Trakt, MDBList, Simkl and WeTrakr options menus: tick several seasons or episodes
of a show and mark them watched at once. Seasons are only a way of ticking: exactly the listed episodes are sent, never a bare season.

The list holds the show's aired episodes that are not watched on the service whose menu it is. ONE request per service: to that service
first, then mirrored to the others (and to WeTrakr, setting cross_sync_wetrakr_menu) when Cross-Service Sync is on. Trakt adds a second
play for an episode that is already watched, so every service gets only episodes shown to be unwatched there, and a read that fails
means nothing is sent.
Simkl keeps no episode rows, so its list asks Simkl about the one show (one request). An anime is read and marked by its Simkl entry
(cour) and the number inside it, as the single Simkl mark does; other shows only where Simkl numbers the season like TMDb.
"""
from xbmcgui import Dialog
from tmdbhelper.lib.files.ftools import cached_property
from tmdbhelper.lib.addon.dialog import BusyDialog
from tmdbhelper.lib.addon.logger import kodi_log
from tmdbhelper.lib.addon.plugin import executebuiltin, get_setting
from tmdbhelper.lib.script.sync.unwatch_lists import (
    BULK, SERVICE_CLASSES, SERVICE_NAMES, UnwatchedListBase, _Service, _json, _rows, build_payload, read_watched, season_label)


def _today():
    from datetime import date
    return date.today().isoformat()


def aired_episodes(tmdb_id):
    """[(season, episode, title)] of every episode with an air date up to today, or None when any season could not be read."""
    try:
        from tmdbhelper.lib.api.tmdb.api import TMDb
        tmdb, today = TMDb(), _today()
        details = tmdb.get_request_sc('tv', int(tmdb_id)) or {}
        if not details.get('seasons'):
            return None
        found = []
        for number in sorted(int(s['season_number']) for s in details['seasons'] if s.get('season_number') is not None):
            season = tmdb.get_request_sc('tv', int(tmdb_id), 'season', number)
            if not season or season.get('episodes') is None:
                return None
            for item in season['episodes']:
                aired = item.get('air_date')
                if aired and aired <= today and item.get('episode_number') is not None:
                    found.append((number, int(item['episode_number']), item.get('name')))
        return found
    except Exception as exc:
        kodi_log(f'watch_lists: TMDb episode list failed: {exc}', 2)
        return None


def trakt_state(api, tmdb_id):
    """(listed, watched) sets of (season, episode) from one live read of Trakt's progress, or None when it cannot be told."""
    try:
        slug = api.get_id(int(tmdb_id), 'tmdb', 'show', output_type='trakt')
        if not slug:
            return None
        response = api.get_response('shows', slug, 'progress/watched', hidden='true', specials='true', count_specials='false')
        if getattr(response, 'status_code', None) != 200:
            return None
        seasons = response.json().get('seasons')
        if not isinstance(seasons, list) or not seasons:
            return None
        listed, watched = set(), set()
        for season in seasons:
            for episode in season.get('episodes') or []:
                key = (int(season['number']), int(episode['number']))
                listed.add(key)
                if episode.get('completed'):
                    watched.add(key)
        return listed, watched
    except Exception as exc:
        kodi_log(f'watch_lists: Trakt progress read failed: {exc}', 2)
        return None


def fresh_mdblist(handle):
    """Force a pull of MDBList's watched episodes. False when it failed (refresh() of the unwatch pickers swallows that)."""
    try:
        from jurialmunkey.modimp import importmodule
        sd = handle.syncdata()
        route = importmodule(*sd.routes['plays'])(sd, 'show')
        route.clear_timerlock()
        if route.sync_data() is None:
            return False
        route.store_last_activity()
        return True
    except Exception as exc:
        kodi_log(f'watch_lists: MDBList read failed: {exc}', 2)
        return False


class _WeTrakr(_Service):
    """Not in SERVICE_CLASSES: the 'Unwatched' pickers loop over that dict and WeTrakr has its own path there."""
    key = 'wetrakr'
    setting = 'service_wetrakr'

    def _make_api(self):
        from tmdbhelper.lib.api.wetrakr.api import WeTrakrAPI
        return WeTrakrAPI()

    def _authorized(self):
        return bool(self.api and self.api.is_authorized)

    def syncdata(self):
        return self.api.wetrakr_syncdata

    def cache(self):
        return self.api.wetrakr_syncdata.cache


def origin_handle(service):
    return _WeTrakr() if service == 'wetrakr' else SERVICE_CLASSES[service]()


def fresh_wetrakr(handle):
    """Bring the local copy of WeTrakr's watched episodes up to date (one change check; a read only when it moved). False = not read."""
    try:
        from tmdbhelper.lib.api.wetrakr.sync.activity import WETRAKR_LASTACTIVITIES_DATA
        from tmdbhelper.lib.api.wetrakr.sync.datatype import WeTrakrSyncWatched
        syncdata = handle.syncdata()
        syncdata.window.get_property(WETRAKR_LASTACTIVITIES_DATA, clear_property=True)
        route = WeTrakrSyncWatched(syncdata, 'show')
        route.clear_timerlock()
        return bool(route.sync())
    except Exception as exc:
        kodi_log(f'watch_lists: WeTrakr read failed: {exc}', 2)
        return False


def simkl_lookup(api, items):
    """Simkl's answer for `items` (one per show or anime entry), one request: for each a set of watched (season, episode) and the set of
    episodes it listed. None when anything cannot be told, so nothing is ever read as unwatched by mistake."""
    try:
        url = f'https://api.simkl.com/sync/watched?extended=episodes&client_id={api.client_id}'
        response = api.get_api_request(url, postdata=items, method='json', headers=api.auth_headers)
        if response is None or not 200 <= int(getattr(response, 'status_code', 200) or 200) < 300:
            return None
        reply = response.json()
        if not isinstance(reply, list) or len(reply) != len(items):
            return None
        answers = []
        for entry in reply:
            result = entry.get('result')
            if result is False or result == 'not_found':
                answers.append((set(), None))      # not in the library: nothing of it is watched
                continue
            if result is not True:
                return None
            watched, listed = set(), set()
            for season in entry.get('seasons') or []:
                for episode in season.get('episodes') or []:
                    if not isinstance(episode.get('watched'), bool):
                        return None
                    key = (int(season['number']), int(episode['number']))
                    listed.add(key)
                    if episode['watched']:
                        watched.add(key)
            if not listed or (not watched and int(entry.get('episodes_watched') or 0) > 0):
                return None
            answers.append((watched, listed))
        return answers
    except Exception as exc:
        kodi_log(f'watch_lists: Simkl lookup failed: {exc}', 2)
        return None


def is_anime(tmdb_id):
    try:
        from tmdbhelper.lib.api.anilist import fribb
        return bool(fribb.tv_entries(int(tmdb_id)))
    except Exception as exc:
        kodi_log(f'watch_lists: anime index failed: {exc}', 2)
        return False


def anime_entries(tmdb_id, episodes):
    """{(season, episode): (simkl ids, number inside the entry)} for those the anime index can place; None when it cannot be asked."""
    try:
        from tmdbhelper.lib.api.anilist.entry_map import forward_entry
        from tmdbhelper.lib.api.tmdb.api import TMDb
        tmdb, cache, found = TMDb(), {}, {}
        for season, episode, *_ in episodes:
            status, entry = forward_entry(int(tmdb_id), season, episode, tmdb, cache)
            if status == 'ok':
                found[(season, episode)] = (entry['ids'], int(entry['number']))
        return found
    except Exception as exc:
        kodi_log(f'watch_lists: anime entry lookup failed: {exc}', 2)
        return None


def _leave_out(left_out, aired, usable):
    """Collect in `left_out` (a list, or None = not wanted) the aired episodes that cannot be sent to the service."""
    if left_out is not None:
        kept = {(x[0], x[1]) for x in usable}
        left_out.extend(x for x in aired if (x[0], x[1]) not in kept)


def simkl_candidates(handle, tmdb_id, aired, entries, left_out=None):
    """(aired episodes Simkl shows as unwatched, how many could not be checked), or (None, 0). `entries` is filled for an anime."""
    specials_out = [x for x in aired if x[0] > 0]
    if is_anime(tmdb_id):
        placed = anime_entries(tmdb_id, specials_out)
        if placed is None:
            return None, 0
        keys = sorted({tuple(sorted(ids.items())) for ids, _ in placed.values()})
        if not keys:
            _leave_out(left_out, aired, [])
            return [], len(aired)
        answers = simkl_lookup(handle.api, [{**dict(k), 'type': 'tv'} for k in keys])
        if answers is None:
            return None, 0
        by_entry = dict(zip(keys, answers))
        found, fit, listable = [], [], 0
        for x in specials_out:
            entry = placed.get((x[0], x[1]))
            if not entry:
                continue
            watched, listed = by_entry[tuple(sorted(entry[0].items()))]
            numbers = None if listed is None else {e for s, e in listed if s == 1}      # an entry's own episodes; specials aside
            if numbers is not None and entry[1] not in numbers:
                continue
            listable += 1
            fit.append(x)
            if (1, entry[1]) not in watched:
                found.append(x)
                entries[(x[0], x[1])] = entry
        _leave_out(left_out, aired, fit)
        return found, len(aired) - listable
    same = simkl_same_seasons(tmdb_id, sorted({x[0] for x in specials_out}), handle.api)
    agreed = [x for x in specials_out if x[1] in same.get(x[0], ())]
    if not agreed:
        _leave_out(left_out, aired, [])
        return [], len(aired)
    answers = simkl_lookup(handle.api, [{'tmdb': int(tmdb_id), 'type': 'tv'}])
    if answers is None:
        return None, 0
    watched, listed = answers[0]
    listable = [x for x in agreed if listed is None or (x[0], x[1]) in listed]
    _leave_out(left_out, aired, listable)
    return [x for x in listable if (x[0], x[1]) not in watched], len(aired) - len(listable)


def simkl_watched(handle, tmdb_id, aired, entries):
    """(aired episodes Simkl has as watched and that can be removed there, how many watched ones are left out, every episode could be
    checked), or None when it cannot be told. `entries` is filled for an anime. For the 'Unwatched episodes' entry of the Simkl menu."""
    numbered = [x for x in aired if x[0] > 0]
    if is_anime(tmdb_id):
        placed = anime_entries(tmdb_id, numbered)
        if placed is None:
            return None
        keys = sorted({tuple(sorted(ids.items())) for ids, _ in placed.values()})
        if not keys:
            return [], 0, False
        answers = simkl_lookup(handle.api, [{**dict(k), 'type': 'tv'} for k in keys])
        if answers is None:
            return None
        seen = {(k, e) for k, (watched, _) in zip(keys, answers) for s, e in watched if s == 1}
        found = []
        for x in numbered:
            entry = placed.get((x[0], x[1]))
            if entry and (tuple(sorted(entry[0].items())), entry[1]) in seen:
                found.append(x)
                entries[(x[0], x[1])] = entry
        return found, max(0, len(seen) - len(found)), len(placed) == len(numbered)
    answers = simkl_lookup(handle.api, [{'tmdb': int(tmdb_id), 'type': 'tv'}])
    if answers is None:
        return None
    watched = answers[0][0]
    same = simkl_same_seasons(tmdb_id, sorted({s for s, _ in watched if s > 0}), handle.api)
    found = [x for x in numbered if (x[0], x[1]) in watched and x[1] in same.get(x[0], ())]
    return found, len(watched) - len(found), True


def unwatched_local(service, handle, tmdb_id, episodes):
    """Those of `episodes` [(season, episode, ...)] that the local copy of MDBList / Simkl does not have as watched."""
    cache, tmdb_id = handle.cache(), int(tmdb_id)
    show = _rows(cache, "SELECT watched_episodes, plays FROM simplecache WHERE id=?", (f'tv.{tmdb_id}',))
    if show and int(show[0][0] or 0) >= BULK:
        return []
    bulk = {int(r[0]) for r in _rows(cache, "SELECT season_number FROM simplecache WHERE tmdb_id=? AND item_type='season' AND watched_episodes>=?",
                                     (tmdb_id, BULK)) if r[0] is not None}
    seen = {(s, e) for s, e, _ in read_watched(cache, tmdb_id)[1]}
    return [x for x in episodes if x[0] not in bulk and (x[0], x[1]) not in seen]


def candidates(service, handle, tmdb_id, aired, entries=None, left_out=None):
    """(aired episodes not watched on `service` (the menu's own), how many could not be checked). The list is None when it cannot be told."""
    if service == 'simkl':
        return simkl_candidates(handle, tmdb_id, aired, {} if entries is None else entries, left_out)
    if service == 'trakt':
        state = trakt_state(handle.api, tmdb_id)
        if state is None:
            return None, 0
        listed, watched = state
        _leave_out(left_out, aired, [x for x in aired if (x[0], x[1]) in listed])
        return [x for x in aired if (x[0], x[1]) in listed and (x[0], x[1]) not in watched], 0
    if not (fresh_wetrakr(handle) if service == 'wetrakr' else fresh_mdblist(handle)):
        from tmdbhelper.lib.addon import outbox
        if not outbox.would_save(service):      # paused with the queue on: the local copy is the best there is
            return None, 0
    return unwatched_local(service, handle, tmdb_id, aired), 0


def order(episodes, season=None):
    """The season the menu was opened on first, then the rest in order; Specials after the numbered seasons."""
    return sorted(episodes, key=lambda x: (season is None or x[0] != int(season), x[0] == 0, x[0], x[1]))


def season_rows(found, left_out=()):
    """([(label, [episodes])], seasons without a row that hold episodes which cannot be sent). Seasons keep the order of `found`; a label
    counts what will be sent, so a season that can only be sent in part is never shown as a whole one."""
    groups, missing = {}, {}
    for x in found:
        groups.setdefault(x[0], []).append(x)
    for x in left_out:
        missing[x[0]] = missing.get(x[0], 0) + 1
    rows = []
    for season, episodes in groups.items():
        note = f', {missing[season]} left out' if season in missing else ''
        rows.append((f'{season_label(season)} ({len(episodes)} to mark{note})', episodes))
    return rows, len(set(missing) - set(groups))


def nest(episodes):
    nested = {}
    for season, episode, *_ in episodes:
        nested.setdefault(season, []).append(episode)
    return nested


def mark_payload(service, tmdb_id, episodes, entries=None):
    """One body for the ticked episodes, or None for none: a body without seasons would mark the whole show."""
    if not episodes:
        return None
    if service == 'simkl' and entries:      # an anime: by entry and the number inside it, never the TMDb numbers
        grouped = {}
        for season, episode, *_ in episodes:
            ids, number = entries[(season, episode)]
            grouped.setdefault(tuple(sorted(ids.items())), []).append(number)
        return {'anime': [{'ids': dict(k), 'episodes': [{'number': n} for n in sorted(v)]} for k, v in grouped.items()]}
    if service != 'simkl':
        return build_payload(service, tmdb_id, [], nest(episodes))
    seasons = [{'number': s, 'episodes': [{'number': e} for e in sorted(eps)]} for s, eps in sorted(nest(episodes).items())]
    return {'shows': [{'ids': {'tmdb': int(tmdb_id)}, 'seasons': seasons}]}


def post_mark(service, handle, payload):
    api = handle.api
    if service == 'trakt':
        return api.post_response('sync', 'history', postdata=payload)
    if service == 'mdblist':
        url = api.get_request_url('sync', 'watched')
    else:
        url = f'https://api.simkl.com/sync/history?client_id={api.client_id}'
    return api.get_api_request(url, postdata=payload, method='json', headers=api.auth_headers)


def reply(response):
    """(ok, number of episodes added or None when the reply carries no count)."""
    status = getattr(response, 'status_code', None)
    if response is None or (status is not None and not 200 <= int(status) < 300):
        return False, None
    body = _json(response)
    counts = body.get('added') if isinstance(body.get('added'), dict) else body.get('updated')
    number = counts.get('episodes') if isinstance(counts, dict) else None
    if isinstance(number, list):
        number = len(number)
    if number == 0 and any((body.get('not_found') or {}).values() if isinstance(body.get('not_found'), dict) else []):
        return False, 0
    return True, number if isinstance(number, int) else None


def after_mark(service, handle, tmdb_id, episodes, sent):
    """Bring the local copy in line, so the lists show the marks at once."""
    try:
        api = handle.api
        if service == 'trakt':
            api.trakt_syncdata.reset_lastactivities()
            from tmdbhelper.lib.api.trakt.methods.lists import mark_lists_changed
            mark_lists_changed()
            return
        from tmdbhelper.lib.script.sync import cross_sync
        if service == 'mdblist':
            from tmdbhelper.lib.script.sync.mdblist_sync import clear_resume_point
            for season, episode, *_ in episodes:
                cross_sync._update_mdb_watched_db(api, 'tv', tmdb_id, season, episode, True)
                if sent:
                    clear_resume_point('tv', tmdb_id, season, episode)
            return
        from tmdbhelper.lib.script.sync.simkl_sync import clear_resume_point
        api.simkl_syncdata.reset_lastactivities()      # Simkl keeps no episode rows: the next list re-reads its totals
        if sent:
            for season, episode, *_ in episodes:
                clear_resume_point('tv', tmdb_id, season, episode)
    except Exception as exc:
        kodi_log(f'watch_lists: {service} local update failed: {exc}', 2)


def send(service, handle, tmdb_id, episodes, entries=None):
    """One request for the ticked episodes. Returns (ok, text)."""
    try:
        response = post_mark(service, handle, mark_payload(service, tmdb_id, episodes, entries))
    except Exception as exc:
        kodi_log(f'watch_lists: {service} request failed: {exc}', 2)
        response = None
    ok, number = reply(response)
    if ok:
        after_mark(service, handle, tmdb_id, episodes, True)
        return True, 'done' if number is None else f'{number} marked as watched'
    from tmdbhelper.lib.addon import outbox
    if outbox.saved_recently(service):
        after_mark(service, handle, tmdb_id, episodes, False)
        return False, f'saved - it will be sent when {SERVICE_NAMES[service]} answers again'
    status = getattr(response, 'status_code', None)
    return False, f'failed{f" (HTTP {status})" if status and not 200 <= int(status) < 300 else ""}'


def simkl_same_seasons(tmdb_id, seasons, simkl_api):
    """{season: episode numbers that are the same episode on TMDb and Simkl}. simkl_numbering.season_lists for all seasons at once, so
    Simkl's episode list is asked for once (one request of the daily allowance), not once per season. {} when nothing can be said."""
    if not seasons:
        return {}
    try:
        from tmdbhelper.lib.api.tmdb.api import TMDb
        from tmdbhelper.lib.script.sync.simkl_numbering import redirect_search, same_numbers, season_lists
        tmdb = TMDb(language='en-US')

        def tmdb_get(number):
            return tmdb.get_request_sc('tv', int(tmdb_id)) if number is None else tmdb.get_request_sc('tv', int(tmdb_id), 'season', number)

        def simkl_get(kind, value):
            if kind == 'search':
                return redirect_search(value, simkl_api.client_id, 'TMDb Helper')
            return simkl_api.get_api_request_json(f'https://api.simkl.com/tv/episodes/{value}?extended=full&client_id={simkl_api.client_id}')
        lists = season_lists(int(tmdb_id), seasons, simkl_get, tmdb_get)
        return {} if lists is None else {s: same_numbers(*lists[s]) for s in seasons}
    except Exception as exc:
        kodi_log(f'watch_lists: Simkl numbering check failed: {exc}', 2)
        return {}


def target_episodes(key, handle, tmdb_id, episodes):
    """(episodes to copy to a mirror, note). None instead of a list = it could not be checked."""
    if key == 'trakt':
        state = trakt_state(handle.api, tmdb_id)
        if state is None:
            return None, 'could not be checked'
        listed, watched = state
        return [x for x in episodes if (x[0], x[1]) in listed and (x[0], x[1]) not in watched], ''
    todo = unwatched_local(key, handle, tmdb_id, episodes)     # local copy: no extra read of MDBList's or Simkl's daily allowance
    if key != 'simkl' or not todo:
        return todo, ''
    same = simkl_same_seasons(tmdb_id, sorted({x[0] for x in todo} - {0}), handle.api)
    agreed = [x for x in todo if x[1] in same.get(x[0], ())]
    skipped = len(todo) - len(agreed)
    return agreed, f', {skipped} skipped - numbered differently or not checked' if skipped else ''


def mark(origin, tmdb_id, episodes, entries=None):
    """Mark `episodes` [(season, episode, title)] on `origin`, then mirror. Returns [(service key, ok, text)], like unwatch()."""
    results, mirror = [], bool(get_setting('cross_sync_services'))
    others = tuple(k for k in SERVICE_CLASSES if k != origin)
    if origin == 'wetrakr':
        from tmdbhelper.lib.script.sync import cross_sync
        handle = origin_handle(origin)
        if not handle.enabled():
            return [(origin, False, 'not available')]
        ok, text, changed = cross_sync.send_bulk_watched_to_wetrakr(handle.api, tmdb_id, nest(episodes))
        if not ok:
            return [(origin, False, text + ' - nothing else was changed')]
        results.append((origin, ok, text))
        # the same rules as the single 'Set as watched' of this menu: copied only with the menu setting On, and only a real change
        mode = cross_sync._wetrakr_menu_mode() if mirror and changed else 0
        if mode == 1:
            kodi_log(f'watch_lists: log only: On would send these episodes of tv {tmdb_id} to Trakt, MDBList and Simkl', 1)
        keys = others if mode == 2 else ()
    else:
        keys = (origin, *others) if mirror else (origin,)
    for key in keys:
        handle = SERVICE_CLASSES[key]()
        if not handle.enabled():
            if key == origin:
                return [(key, False, 'not available')]
            continue
        todo, note = (episodes, '') if key == origin else target_episodes(key, handle, tmdb_id, episodes)
        if not todo:
            text = 'skipped - could not be checked' if todo is None else (note.lstrip(', ') or 'already watched there')
            results.append((key, None, text))
            continue
        ok, text = send(key, handle, tmdb_id, todo, entries if key == origin else None)
        if key == origin and not ok:
            return [(key, False, text + ' - nothing else was changed')]
        results.append((key, ok, text + note))
    if mirror and origin != 'wetrakr':
        from tmdbhelper.lib.script.sync import cross_sync
        answer = cross_sync.mirror_bulk_watched_to_wetrakr(tmdb_id, nest(episodes))
        if answer:
            results.append(('wetrakr', *answer))
    return results


class WatchedListBase(UnwatchedListBase):
    """Listed wherever the 'Unwatched episodes' entry is, for the same service; nothing is read until it is picked."""
    episodes = True

    @property
    def name(self):
        return 'Watched episodes'

    @cached_property
    def handle(self):
        return origin_handle(self.service)

    def empty_text(self, aired, skipped, left_out):
        if not skipped:
            return f'Every aired episode is already marked as watched on {SERVICE_NAMES[self.service]}.'
        if skipped < len(aired):
            return (f'Every aired episode that could be checked is already marked as watched on {SERVICE_NAMES[self.service]}. '
                    f'{skipped} not listed: Specials or numbered differently there.')
        return 'No episode can be listed: Simkl numbers this show differently, or it could not be checked. Nothing was changed.'

    def rows(self, found, skipped, left_out):
        """(heading, [(label, [episodes])])"""
        heading = f'{self.name} ({skipped} not listed)' if skipped else self.name
        return heading, [(f'{s}x{e:02d}' + (f'. {t}' if t else ''), [(s, e, t)]) for s, e, t in found]

    def sync(self):
        entries, skipped, left_out = {}, 0, []
        with BusyDialog():
            aired = aired_episodes(self.tmdb_id)
            found = None
            if aired is not None:
                found, skipped = candidates(self.service, self.handle, self.tmdb_id, aired, entries, left_out)
        if found is None:
            Dialog().ok(self.name, 'The list could not be read. Nothing was changed.')
            return
        if not found:
            Dialog().ok(self.name, self.empty_text(aired, skipped, left_out))
            return
        heading, rows = self.rows(order(found, self.season), skipped, left_out)
        picked = Dialog().multiselect(heading, [label for label, _ in rows])
        if not picked:
            return
        with BusyDialog():
            results = mark(self.service, self.tmdb_id, [x for i in picked for x in rows[i][1]], entries)
        lines = [f'{SERVICE_NAMES[key]}: {text}' for key, _, text in results]
        Dialog().ok(self.name, '\n'.join(lines) if lines else 'Nothing was sent.')
        from tmdbhelper.lib.script.method.kodi_utils import reload_widgets
        from tmdbhelper.lib.items.widget_cache import lists_scope, title_scope
        executebuiltin('Container.Refresh')
        reload_widgets(shows=lists_scope([(self.tmdb_type, self.tmdb_id)]), titles=title_scope([(self.tmdb_type, self.tmdb_id)]))


class ItemTraktWatchedEpisodes(WatchedListBase):
    service = 'trakt'


class ItemMDbListWatchedEpisodes(WatchedListBase):
    service = 'mdblist'


class ItemSimklWatchedEpisodes(WatchedListBase):
    service = 'simkl'


class ItemWeTrakrWatchedEpisodes(WatchedListBase):
    service = 'wetrakr'


class WatchedSeasonsBase(WatchedListBase):
    """The same unwatched episodes, ticked by season. Exactly the listed episodes are sent, never a bare season."""
    episodes = False      # not offered on an episode (get_self)

    @property
    def name(self):
        return 'Watched seasons'

    def empty_text(self, aired, skipped, left_out):
        service = SERVICE_NAMES[self.service]
        if not left_out:
            return f'Every aired episode is already marked as watched on {service}.'
        if len(left_out) < len(aired):
            return (f'Every aired episode that could be checked is already marked as watched on {service}. '
                    f'{len(left_out)} left out: Specials or numbered differently there.')
        return f'No season can be listed: {service} numbers this show differently, or it could not be checked. Nothing was changed.'

    def rows(self, found, skipped, left_out):
        rows, hidden = season_rows(found, left_out)
        return (f'{self.name} ({hidden} not listed)' if hidden else self.name), rows


class ItemTraktWatchedSeasons(WatchedSeasonsBase):
    service = 'trakt'


class ItemMDbListWatchedSeasons(WatchedSeasonsBase):
    service = 'mdblist'


class ItemSimklWatchedSeasons(WatchedSeasonsBase):
    service = 'simkl'


class ItemWeTrakrWatchedSeasons(WatchedSeasonsBase):
    service = 'wetrakr'
