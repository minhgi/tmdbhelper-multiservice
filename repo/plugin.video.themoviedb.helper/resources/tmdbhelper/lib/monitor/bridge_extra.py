"""Background sync of values the watched / watchlist bridge does not carry: ratings, dropped / on hold, favorites, custom lists.

Unlike BridgeSync._reconcile (presence only, a first run copies everything missing), this compares each service with what it held
last time and carries only what CHANGED since then:
  * the first run of a domain only records a baseline and sends nothing; so does a run after more than 7 days without one;
  * a removal is carried after two runs, is limited per run, and only to a service that still holds the removed value;
  * a service that cannot be read takes no part, and nothing is changed anywhere in that domain that run.
Each domain has its own setting: 0 off, 1 log only (default), 2 on. State: addon_data/bridge_extra_v1.json.
"""
import json
import os
import time
from tmdbhelper.lib.addon.logger import kodi_log
from tmdbhelper.lib.monitor import resume_cleared
from tmdbhelper.lib.script.sync import extra_writes

_STATE_FILE = 'bridge_extra_v1.json'
_ADDONDATA = 'special://profile/addon_data/plugin.video.themoviedb.helper/'
_STALE_SECONDS = 7 * 86400
_REMOVE_WAIT = 180
_ECHO_SECONDS = 3600
_FULL_SECONDS = 86400
_CAP = 50
_SIMKL_CAP = 10
_MASS_MIN, _MASS_PART = 10, 0.05
_ORDER = ('trakt', 'mdblist', 'simkl', 'wetrakr')
_NAMES = {'trakt': 'Trakt', 'mdblist': 'MDBList', 'simkl': 'Simkl', 'wetrakr': 'WeTrakr'}


class Merge:
    """The comparison itself, free of any service call: state in, writes out through `writer(service, key, value, at, old)`."""

    def __init__(self, state, domain, mode, removal_mode, now=None, log=kodi_log):
        self.fold = (lambda s, v: None if v == 'hold' and s in ('trakt', 'mdblist') else v) if domain == 'status' else (lambda s, v: v)
        self.state, self.domain, self.mode, self.removal_mode, self.log = state, domain, mode, removal_mode, log
        self.now = time.time() if now is None else now
        self.written = {}

    def _part(self, name):
        return self.state.setdefault(name, {}).setdefault(self.domain, {})

    def forget(self):
        for name in ('base', 'gone', 'sent', 'tries', 'view', 'stamp', 'last'):
            self.state.get(name, {}).pop(self.domain, None)

    def run(self, views, writer):
        """views {service: {key: [value, date]} or None when it could not be read}. Returns {service: writes made}."""
        if not self.mode:
            self.forget()                              # turned on later, it starts from a fresh baseline
            return {}
        if len(views) < 2 or any(view is None for view in views.values()):
            return {}                                  # nothing moves, so no change is lost
        last = self.state.setdefault('last', {})
        if last.get(self.domain) and self.now - last[self.domain] > _STALE_SECONDS:
            self.state.get('base', {}).pop(self.domain, None)
            self.state.get('gone', {}).pop(self.domain, None)
            self.state.get('sent', {}).pop(self.domain, None)
        last[self.domain] = self.now
        base = self._part('base')
        for service in [s for s in base if s not in views]:
            del base[service]                          # absent this run: recorded again when it returns
        current = {s: {k: v[0] for k, v in view.items()} for s, view in views.items()}
        old = [s for s in _ORDER if s in views and s in base]
        for service in [s for s in views if s not in base]:
            base[service] = dict(current[service])
            self.log(f'BridgeSync ({self.domain}): {len(current[service])} on {_NAMES[service]} recorded, only later changes are copied', 1)
        if len(old) < 2:
            return {}
        changes = self._changes(old, base, views, current)
        changes = self._removals(old, base, changes)
        self._apply(old, base, current, changes, writer)
        return self.written

    def _changes(self, old, base, views, current):
        changes = {}
        sent = self._part('sent')
        for service in old:
            pending = sent.get(service) or {}
            for key in set(current[service]) | set(base[service]) | set(pending):
                value, known = current[service].get(key), base[service].get(key)
                if key in pending:
                    new, before, at = pending[key]
                    if value == new:
                        del pending[key]
                        self._set(base[service], key, value)
                        continue
                    if value == before:
                        if self.now - at >= _ECHO_SECONDS:
                            del pending[key]           # accepted but never shown: not a removal by the user
                            self._set(base[service], key, value)
                            self.log(f'BridgeSync ({self.domain}): {_NAMES[service]} took {key} but does not show it', 1)
                        continue
                    del pending[key]
                if value != known:
                    date = (views[service].get(key) or [None, ''])[1] or ''
                    changes.setdefault(key, {})[service] = (value, date)
        return changes

    def _removals(self, old, base, changes):
        gone = self._part('gone')
        for service in old:
            waiting = gone.setdefault(service, {})
            removed = [k for k, by in changes.items() if service in by and by[service][0] is None]
            for key in [k for k in waiting if k not in removed]:
                del waiting[key]                       # it is back
            if not removed:
                continue
            if not self.removal_mode:
                for key in removed:
                    base[service].pop(key, None)
                    changes[key].pop(service)
                continue
            ready = []
            for key in removed:
                first = waiting.setdefault(key, self.now)
                if self.now - first >= _REMOVE_WAIT:
                    ready.append(key)
                else:
                    changes[key].pop(service)          # second check later; the base stays
            limit = max(_MASS_MIN, int(len(base[service]) * _MASS_PART))
            if len(ready) > limit:
                self.log(f'BridgeSync ({self.domain}): {len(ready)} removals on {_NAMES[service]} at once - none carried', 2)
                for key in ready:
                    changes[key].pop(service)
                continue
            for key in ready:
                waiting.pop(key, None)
                if self.removal_mode == 1:
                    self.log(f'BridgeSync ({self.domain}, removals log only): {key} was removed on {_NAMES[service]}', 1)
                    base[service].pop(key, None)
                    changes[key].pop(service)
        return {k: v for k, v in changes.items() if v}

    @staticmethod
    def _set(store, key, value):
        if value is None:
            store.pop(key, None)
        else:
            store[key] = value

    def _apply(self, old, base, current, changes, writer):
        sent, tries, full = self._part('sent'), self._part('tries'), self.state.setdefault('full', {})
        counts, would = {}, []
        for key in sorted(changes):
            by = changes[key]
            sets = [(s, v, d) for s, (v, d) in by.items() if v is not None]
            if sets:
                source, winner, date = max(sets, key=lambda c: (c[2], -_ORDER.index(c[0])))
                removed = None
            else:
                source = min(by, key=_ORDER.index)
                winner, date, removed = None, '', base[source].get(key)
            targets = [s for s in old if s != source and current[s].get(key) != self.fold(s, winner)]
            if winner is None:
                targets = [s for s in targets if current[s].get(key) == removed]
            if self.mode == 1:
                would.extend(f'{key}={self.fold(t, winner) or "removed"} to {_NAMES[t]}' for t in targets)
                for service in by:
                    self._set(base[service], key, current[service].get(key))
                continue
            done = True
            for target in targets:
                limit = _SIMKL_CAP if target == 'simkl' else _CAP
                blocked = full.get(f'{self.domain}|{target}')
                if counts.get(target, 0) >= limit or (winner is not None and blocked and self.now - blocked < _FULL_SECONDS):
                    done = False
                    continue
                before = current[target].get(key)
                value = self.fold(target, winner)
                result = writer(target, key, value, date, removed if winner is None else before)
                if result != extra_writes.SKIP:
                    counts[target] = counts.get(target, 0) + 1
                if result == extra_writes.FULL:
                    full[f'{self.domain}|{target}'] = self.now
                    self.log(f'BridgeSync ({self.domain}): {_NAMES[target]} is full - nothing more sent there for a day', 2)
                    done = False
                    continue
                if result == extra_writes.FAIL:
                    name = f'{target}|{key}'
                    tries[name] = tries.get(name, 0) + 1
                    if tries[name] < 3:
                        done = False
                        continue
                    self.log(f'BridgeSync ({self.domain}): {_NAMES[target]} did not take {key} three times - given up', 2)
                    result = extra_writes.SKIP
                tries.pop(f'{target}|{key}', None)
                if result == extra_writes.OK:
                    sent.setdefault(target, {})[key] = [value, before, self.now]
                    self._set(base[target], key, value)
                    self.written[target] = self.written.get(target, 0) + 1
                else:
                    self._set(base[target], key, before)
            if done:
                for service in by:
                    if service not in targets:
                        self._set(base[service], key, current[service].get(key))
                self._set(base[source], key, current[source].get(key))
        if would:
            self.log(f'BridgeSync ({self.domain}, log only): would send {len(would)} - {"; ".join(would[:10])}', 1)
        for target, n in self.written.items():
            self.log(f'BridgeSync →{_NAMES[target]}: {n} {self.domain}', 1)


def _words(data, words, path=''):
    found = []
    if isinstance(data, dict):
        for key in sorted(data):
            here = f'{path}.{key}'
            if any(w in str(key) for w in words):
                found.append((here, data[key]))
            found += _words(data[key], words, here)
    return found


def activity_stamp(data, words):
    """The parts of a last_activities answer that matter to a domain (the whole answer when none is named that way), or None."""
    if not isinstance(data, dict) or not data:
        return None
    return json.dumps(_words(data, words) or data, sort_keys=True, default=str)


def _tmdb_of(media):
    try:
        return int((media.get('ids') or {}).get('tmdb') or media.get('tmdb_id') or media.get('tmdb') or 0)
    except (TypeError, ValueError, AttributeError):
        return 0


def _complete(view, rows, ignored=0):
    """A read with rows of which none could be understood is a failed read, never an empty list (that would look like removals)."""
    return None if rows and not view and ignored < rows else view


class BridgeExtra:
    """Mixed into BridgeSync."""

    # ── settings / state ───────────────────────────────────────────────────

    @staticmethod
    def _extra_mode(setting):
        from tmdbhelper.lib.addon.plugin import get_current_setting as get_setting
        try:
            mode = int(get_setting(setting, 'int'))
        except Exception:
            return 1
        return mode if 0 <= mode <= 2 else 1

    def _extra_path(self):
        import xbmcvfs
        return xbmcvfs.translatePath(_ADDONDATA + _STATE_FILE)

    def _extra_load(self):
        """The saved state; {} when there is none; None when it exists and cannot be read (then nothing is written anywhere)."""
        try:
            with open(self._extra_path(), 'r', encoding='utf-8') as f:
                data = json.load(f)
            if isinstance(data, dict):
                return data
        except FileNotFoundError:
            return {}
        except (OSError, ValueError):
            pass
        kodi_log('BridgeSync: the ratings / lists state file cannot be read - nothing copied from it', 2)
        return None

    def _extra_save(self, state):
        try:
            path = self._extra_path()
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path + '.tmp', 'w', encoding='utf-8') as f:
                json.dump(state, f)
            os.replace(path + '.tmp', path)
            return True
        except OSError as exc:
            kodi_log(f'BridgeSync: ratings / lists state not saved - {type(exc).__name__}', 2)
            return False

    def _extra_api(self, service):
        return {'trakt': self.trakt, 'mdblist': self.mdb, 'simkl': self.simkl}.get(service) if service != 'wetrakr' else self._wetrakr_client()

    def _extra_activity(self, service):
        """/sync/last_activities of Trakt / MDBList, asked once per run."""
        seen = getattr(self, '_extra_seen', None)
        if seen is None:
            seen = self._extra_seen = {}
        if service not in seen:
            seen[service] = (self.trakt.get_response_json('sync', 'last_activities') if service == 'trakt'
                             else self._mdb_get('sync', 'last_activities'))
        return seen[service]

    def _extra_stamp(self, service, words):
        try:
            if service == 'trakt':
                return activity_stamp(self._extra_activity(service), words)
            if service == 'mdblist':
                return activity_stamp(self._extra_activity(service), words)
            if service == 'wetrakr':
                return activity_stamp(self._wetrakr_activity(), words)
        except Exception:
            pass
        return None

    def _extra_views(self, state, domain, readers, words, known=None):
        """Each service's view, read again only when its last_activities moved."""
        views = {}
        cache = state.setdefault('view', {}).setdefault(domain, {})
        stamps = state.setdefault('stamp', {}).setdefault(domain, {})
        for service, reader in readers.items():
            if known is not None:
                stamp = known.get(service)
            elif service == 'simkl' or not words or (service == 'trakt' and domain == 'status'):   # Trakt does not move hidden_at reliably
                stamp = None
            else:
                stamp = self._extra_stamp(service, words)
            if (state.get('gone', {}).get(domain) or {}).get(service):
                stamp = None                           # a removal waits for its second check: read it again
            if stamp is not None and stamps.get(service) == stamp and service in cache:
                views[service] = cache[service]
                continue
            try:
                view = reader()
            except Exception as exc:
                kodi_log(f'BridgeSync ({domain}): {_NAMES[service]} read failed - {type(exc).__name__}', 2)
                view = None
            views[service] = view
            if view is None:
                kodi_log(f'BridgeSync ({domain}): {_NAMES[service]} could not be read - nothing copied this run', 1)
                stamps.pop(service, None)
                continue
            cache[service], stamps[service] = view, stamp
        return views

    def _extra_run(self, domain, setting, readers, words, context=None, known=None):
        state = self._extra_load()
        if state is None:
            return
        mode = self._extra_mode(setting)
        merge = Merge(state, domain, mode, self._removal_mode())
        if not mode or len(readers) < 2:
            if not mode:
                merge.forget()
                self._extra_save(state)
            return
        views = self._extra_views(state, domain, readers, words, known)
        if mode == 2 and not self._extra_save(state):
            return                                     # state that cannot be saved would send the same things again

        def writer(service, key, value, at, old):
            extra = context(service, key) if context else {}
            if service == 'simkl' and domain == 'ratings':
                self._status_pace()
            if domain == 'status':
                extra['old'] = old
            return extra_writes.write(domain.partition(':')[0], service, self._extra_api(service), key, value, at, **extra)

        written = merge.run(views, writer)
        for service, n in written.items():
            state.get('stamp', {}).get(domain, {}).pop(service, None)
            self._pushed[service] = self._pushed.get(service, 0) + n
            if service == 'wetrakr':
                self._wetrakr_forget_activity()
                self._meta.pop('wetrakr_tracking', None)
            if service == 'simkl':
                self._anime_dirty = True                # _simkl_finish then keeps no stamp: read again next run
        self._extra_save(state)

    # ── ratings ────────────────────────────────────────────────────────────

    def _sync_ratings(self):
        readers = {}
        if self._trakt_ok:
            readers['trakt'] = self._ratings_trakt
        if self._mdb_ok:
            readers['mdblist'] = self._ratings_mdblist
        if self._simkl_ok:
            readers['simkl'] = self._ratings_simkl
        if self._wetrakr_ok:
            from tmdbhelper.lib.script.sync.cross_sync import _wetrakr_ratings_mode
            if _wetrakr_ratings_mode() == 2:
                readers['wetrakr'] = self._ratings_wetrakr
        self._extra_run('ratings', 'cross_sync_ratings', readers, ('rat',))

    def _ratings_trakt(self):
        from tmdbhelper.lib.script.sync.dropped import trakt_get_pages
        view, rows_read, ignored = {}, 0, 0
        for kind in ('movies', 'shows', 'episodes'):
            rows = trakt_get_pages(self.trakt, 'sync', 'ratings', kind)
            if rows is None:
                return None
            for row in rows:
                rows_read += 1
                if kind == 'episodes':
                    tmdb, ep = _tmdb_of(row.get('show') or {}), row.get('episode') or {}
                    if ep.get('season') == 0:
                        ignored += 1
                        continue
                    key = f'episode:{tmdb}:{ep.get("season")}:{ep.get("number")}' if tmdb and ep.get('season') and ep.get('number') else ''
                else:
                    tmdb = _tmdb_of(row.get(kind[:-1]) or {})
                    key = f'{kind[:-1]}:{tmdb}' if tmdb else ''
                if key and row.get('rating'):
                    view[key] = [int(row['rating']), str(row.get('rated_at') or '')[:19]]
        return _complete(view, rows_read, ignored)

    def _ratings_mdblist(self):
        raw = self._mdb_get_paginated('sync', 'ratings')
        if raw is None:
            return None
        view, rows_read = {}, 0
        for bucket, kind in (('movies', 'movie'), ('shows', 'show'), ('episodes', 'episode')):
            for row in raw.get(bucket) or []:
                rows_read += 1
                if kind == 'episode':
                    ep = row.get('episode') or row
                    tmdb = _tmdb_of(ep.get('show') or row.get('show') or {})
                    season = ep.get('season', ep.get('season_number'))
                    key = f'episode:{tmdb}:{season}:{ep.get("number")}' if tmdb and season and ep.get('number') else ''
                else:
                    tmdb = _tmdb_of(row.get(kind) or row)
                    key = f'{kind}:{tmdb}' if tmdb else ''
                rating = row.get('rating')
                if key and rating:
                    view[key] = [int(float(rating) + 0.5), str(row.get('rated_at') or '')[:19]]
        return _complete(view, rows_read)

    def _ratings_simkl(self):
        state = self._simkl_state()
        if state is None or 'ratings' not in state:
            return None
        return {k: [int(v[0]), str(v[1] or '')[:19]] for k, v in state['ratings'].items()}

    def _ratings_wetrakr(self):
        ok, rows = self._wetrakr_client().get_list('/sync/ratings/all')
        if not ok:
            return None
        view, rows_read, ignored = {}, 0, 0
        for row in rows:
            rows_read += 1
            kind = row.get('type')
            try:
                rating = float(row.get('rating'))
            except (TypeError, ValueError):
                ignored += 1
                continue
            if kind in ('movie', 'show'):
                tmdb = _tmdb_of(row)
                key = f'{kind}:{tmdb}' if tmdb else ''
            elif kind == 'episode' and row.get('season_number'):
                tmdb = _tmdb_of({'ids': row.get('show_ids') or {}})
                key = f'episode:{tmdb}:{row["season_number"]}:{row.get("number")}' if tmdb and row.get('number') else ''
            else:
                ignored += 1
                continue
            value = int(rating + 0.5)
            if key and 1 <= value <= 10:               # WeTrakr's 0 has no equal elsewhere
                view[key] = [value, str(row.get('rated_at') or '')[:19]]
        return _complete(view, rows_read, ignored)

    # ── custom lists with the same name ────────────────────────────────────

    def _list_index_trakt(self):
        from tmdbhelper.lib.script.sync.dropped import trakt_get_pages
        rows = trakt_get_pages(self.trakt, 'users', 'me', 'lists')
        if rows is None:
            return None
        return [(row.get('name'), (row.get('ids') or {}).get('trakt'), f'{row.get("updated_at")}|{row.get("item_count")}') for row in rows]

    def _list_index_mdblist(self):
        rows = self._mdb_get('lists', 'user')
        if not isinstance(rows, list):
            return None
        return [(row.get('name'), row.get('id'), None) for row in rows if isinstance(row, dict) and not row.get('dynamic')]

    def _list_index_wetrakr(self):
        response = self._wetrakr_client().user_request('GET', '/sync/lists', params={'kind': 'static'})
        try:
            rows = response.json() if response.status_code == 200 else None
        except (ValueError, AttributeError):
            return None
        if not isinstance(rows, list):
            return None
        return [(row.get('name'), row.get('id') or (row.get('ids') or {}).get('wetrakr'),
                 f'{row["updated_at"]}|{row.get("item_count")}' if row.get('updated_at') else None)
                for row in rows if isinstance(row, dict) and row.get('kind') != 'dynamic' and not row.get('locked')]

    def _list_items_trakt(self, list_id):
        from tmdbhelper.lib.script.sync.dropped import trakt_get_pages
        rows = trakt_get_pages(self.trakt, 'users', 'me', 'lists', str(list_id), 'items', 'movie,show')
        if rows is None:
            return None
        view, ignored = {}, 0
        for row in rows:
            kind = row.get('type')
            tmdb = _tmdb_of(row.get(kind) or {}) if kind in ('movie', 'show') else 0
            if tmdb:
                view[f'{kind}:{tmdb}'] = [1, str(row.get('listed_at') or '')[:19]]
            else:
                ignored += 1
        return _complete(view, len(rows), ignored)

    def _list_items_mdblist(self, list_id):
        view, rows_read, offset = {}, 0, 0
        for _ in range(20):
            url = self.mdb.get_request_url('lists', list_id, 'items', offset=offset, limit=1000)
            response = self.mdb.get_api_request(url, headers=self.mdb.auth_headers)
            try:
                data = response.json()
                more = str(response.headers.get('X-Has-More') or '').lower() == 'true'
            except (ValueError, AttributeError):
                return None
            if not isinstance(data, dict):
                return None
            got = 0
            for bucket, kind in (('movies', 'movie'), ('shows', 'show')):
                for row in data.get(bucket) or []:
                    got += 1
                    tmdb = _tmdb_of(row) or int(row.get('id') or 0)
                    if tmdb:
                        view[f'{kind}:{tmdb}'] = [1, str(row.get('added_at') or '')[:19]]
            rows_read += got
            if not more:
                return _complete(view, rows_read)
            if not got:
                return None
            offset += got
        return None

    def _list_items_wetrakr(self, list_id):
        view, rows_read, ignored = {}, 0, 0
        for page in range(1, 6):
            response = self._wetrakr_client().user_request('GET', f'/sync/lists/{list_id}/items', params={'page': page, 'limit': 100})
            try:
                if response.status_code != 200:
                    return None
                rows = response.json()
                pages = int(response.headers.get('X-Pagination-Page-Count') or 0)
            except (ValueError, AttributeError, TypeError):
                return None
            if not isinstance(rows, list):
                return None
            for row in rows:
                rows_read += 1
                kind = row.get('type')
                if kind not in ('movie', 'show'):
                    ignored += 1
                    continue
                tmdb = _tmdb_of(row.get(kind) or row)
                if tmdb:
                    view[f'{kind}:{tmdb}'] = [1, str(row.get('added_at') or row.get('listed_at') or '')[:19]]
            if page >= pages:
                return _complete(view, rows_read, ignored) if pages or not rows else None
        return None

    def _list_pairs(self):
        """{name: {service: list id}} of lists whose name is on two or more services, each name once per service. None: not all read."""
        readers = {}
        if self._trakt_ok:
            readers['trakt'] = self._list_index_trakt
        if self._mdb_ok:
            readers['mdblist'] = self._list_index_mdblist
        if self._wetrakr_ok:
            readers['wetrakr'] = self._list_index_wetrakr
        if len(readers) < 2:
            return {}
        names, self._list_stamps_now = {}, {}
        for service, reader in readers.items():
            rows = reader()
            if rows is None:
                kodi_log(f'BridgeSync (lists): {_NAMES[service]} lists could not be read - nothing copied this run', 1)
                return None
            seen = {}
            for name, list_id, stamp in rows:
                if name and list_id:
                    self._list_stamps_now[(service, list_id)] = stamp
                    seen.setdefault(str(name).strip().casefold(), []).append(list_id)
            for name, ids in seen.items():
                if len(ids) == 1:                      # the same name twice on one service cannot be told apart
                    names.setdefault(name, {})[service] = ids[0]
        return dict(sorted((n, s) for n, s in names.items() if len(s) >= 2)[:20])

    def _sync_userlists(self):
        mode = self._extra_mode('cross_sync_userlists')
        state = self._extra_load()
        if state is None:
            return
        known = state.setdefault('lists', {})
        if not mode:
            for name in list(known):
                Merge(state, f'list:{name}', 0, 0).forget()
                del known[name]
            self._extra_save(state)
            return
        pairs = self._list_pairs()
        if pairs is None:
            return
        for name in list(known):
            if known[name] != pairs.get(name):         # renamed, deleted or made again: its items are not removals
                Merge(state, f'list:{name}', 0, 0).forget()
                del known[name]
        known.update(pairs)
        if not self._extra_save(state):
            return
        items = {'trakt': self._list_items_trakt, 'mdblist': self._list_items_mdblist, 'wetrakr': self._list_items_wetrakr}
        for name, ids in pairs.items():
            readers = {service: (lambda s=service, i=list_id: items[s](i)) for service, list_id in ids.items()}
            stamps = {service: self._list_stamps_now.get((service, list_id)) for service, list_id in ids.items()}
            self._extra_run(f'list:{name}', 'cross_sync_userlists', readers, (), lambda service, key, i=ids: {'list_id': i[service]}, stamps)

    # ── resume points into Trakt ───────────────────────────────────────────

    def _sync_resume_trakt(self):
        """A resume point made on MDBList, Simkl or WeTrakr after the first run goes to Trakt (POST /scrobble/pause), 5-75 % only."""
        mode = self._extra_mode('cross_sync_resume_trakt')
        state = self._extra_load()
        if state is None:
            return
        if not mode or not self._trakt_ok:
            if state.pop('resume', None) is not None:
                self._extra_save(state)
            return
        if not (self._trakt_refresh('movie', ('playback_progress',)) and self._trakt_refresh('show', ('playback_progress',))):
            return
        movie_rows, ep_rows = self._trakt_progress_rows()
        if getattr(self, '_trakt_progress_failed', False):
            return
        found = self._resume_points_elsewhere()
        if found is None:
            return
        saved = state.get('resume') or {}
        stale = not saved or time.time() - saved.get('last', 0) > _STALE_SECONDS
        seen = saved.get('seen') or {}
        echo = dict(saved.get('echo') or {})
        points = {k: p for k, p in found.items() if not stale and seen.get(k) != p['at']}
        record = {k: p['at'] for k, p in found.items()}
        if stale:
            kodi_log(f'BridgeSync (resume to Trakt): {len(found)} point(s) recorded, only later ones are sent', 1)
        have = {f'm:{int(r[0])}': (float(r[1]), str(r[2] or '')) for r in movie_rows}
        have.update({f'e:{int(r[0])}:{int(r[2])}:{int(r[3])}': (float(r[1]), str(r[4] or '')) for r in ep_rows})
        echo = {k: v for k, v in echo.items() if k in have or time.time() - v[1] < _STALE_SECONDS}   # also while Trakt holds it
        cleared = resume_cleared.load()
        due = {}
        for key, p in points.items():
            if not 5 <= p['progress'] <= 75 or resume_cleared.is_cleared(cleared, key, p['at']):
                continue
            theirs = have.get(key)
            if theirs and (theirs[1][:19] >= p['at'][:19] or abs(theirs[0] - p['progress']) <= 2):
                continue
            media, item = ('movie', f'{p["tmdb"]}') if p['season'] is None else ('episode', f'{p["tmdb"]}:{p["season"]}:{p["episode"]}')
            if self._watched_since(media, item, p['at']) or str(self._tstamps.get((media, item)) or '')[:19] >= p['at'][:19]:
                continue
            if p['source'] == 'simkl' and p['season'] is not None and not self._simkl_numbering_ok(p['tmdb'], p['season'], p['episode']):
                continue
            due[key] = p
        if due and mode == 1:
            kodi_log(f'BridgeSync (resume to Trakt, log only): On would send {len(due)} point(s) - {", ".join(sorted(due)[:10])}', 1)
        elif due and not saved.get('blocked'):
            if self._video_playing() or not self._trakt_idle():
                return                                 # nothing recorded: tried again next run
            sent = 0
            ordered = sorted(due.items(), key=lambda kv: kv[1]['at'], reverse=True)
            for key, p in ordered[:5]:
                if p['season'] is None:
                    body = {'movie': {'ids': {'tmdb': p['tmdb']}}, 'progress': p['progress']}
                else:
                    body = {'show': {'ids': {'tmdb': p['tmdb']}}, 'episode': {'season': p['season'], 'number': p['episode']},
                            'progress': p['progress']}
                response = self.trakt.post_response('scrobble', 'pause', postdata=body)
                try:
                    action = response.json().get('action')
                except (ValueError, AttributeError):
                    action = None
                if action == 'scrobble':
                    saved['blocked'] = True
                    kodi_log('BridgeSync (resume to Trakt): Trakt counted a resume point as a play - nothing more is sent', 2)
                    break
                if action != 'pause':
                    record.pop(key, None)              # tried again next run
                    continue
                sent += 1
                echo[key] = [p['progress'], time.time(), p['at']]
            if sent:
                kodi_log(f'BridgeSync →Trakt: {sent} resume point(s)', 1)
            for key, _point in ordered[5:]:
                record.pop(key, None)
        state['resume'] = {'seen': record, 'last': time.time(), 'blocked': saved.get('blocked', False), 'echo': echo}
        self._extra_save(state)

    def _resume_originals(self, movie_rows, ep_rows):
        """Trakt dates a point we sent it "now". For such a row the time of the real pause is put back, so it is not taken for a
        newer pause and sent over the other services' own points."""
        state = self._extra_load()
        echo = ((state or {}).get('resume') or {}).get('echo') or {}
        if not echo:
            return movie_rows, ep_rows

        def real(row, key, progress, at):
            booked = echo.get(key)
            try:
                if booked and abs(float(progress) - booked[0]) <= 2 and str(at)[:19] <= time.strftime(
                        '%Y-%m-%dT%H:%M:%S', time.gmtime(booked[1] + 1800)):
                    return tuple(row[:-1]) + (booked[2],)
            except (TypeError, ValueError):
                pass
            return row

        return ([real(r, f'm:{int(r[0])}', r[1], r[2]) for r in movie_rows],
                [real(r, f'e:{int(r[0])}:{int(r[2])}:{int(r[3])}', r[1], r[4]) for r in ep_rows])

    def _trakt_idle(self):
        response = self.trakt.get_response('users', 'me', 'watching')
        return getattr(response, 'status_code', None) == 204

    def _resume_points_elsewhere(self):
        """{key: newest point} from MDBList, Simkl (not anime) and WeTrakr, or None when one of them could not be read."""
        found = {}

        def add(source, tmdb, season, episode, progress, at):
            try:
                tmdb, progress = int(tmdb), round(float(progress), 2)
                season, episode = (None, None) if season is None else (int(season), int(episode))
            except (TypeError, ValueError):
                return
            if season == 0 or not isinstance(at, str) or len(at) < 19:
                return
            key = resume_cleared.point_key(tmdb, season, episode)
            if key and (key not in found or at[:19] > found[key]['at'][:19]):
                found[key] = {'tmdb': tmdb, 'season': season, 'episode': episode, 'progress': progress, 'at': at, 'source': source}

        if self._mdb_ok:
            data = getattr(self, '_mdb_playback_raw', None)
            if data is None:
                data = self._mdb_get('sync', 'playback')
            if not isinstance(data, list):
                return None
            for item in data:
                ep = item.get('episode') or {}
                media = item.get('show') if ep else item.get('movie')
                add('mdblist', _tmdb_of(media or {}) or None, ep.get('season') if ep else None, ep.get('number') if ep else None,
                    item.get('progress'), item.get('paused_at') or item.get('updated_at'))
        if self._simkl_ok:
            data = getattr(self, '_simkl_playback_raw', None)
            ok = data is not None
            if not ok:
                ok, data = self._simkl_get_ok('/sync/playback')
            state = self._simkl_state()
            if not ok or state is None or not (data is None or isinstance(data, list)):
                return None
            anime = set(state.get('anime') or ())
            for item in data or []:
                ep = item.get('episode') or {}
                media = item.get('show') if ep else item.get('movie')
                tmdb = _tmdb_of(media or {})
                if not tmdb or str(tmdb) in anime:
                    continue
                add('simkl', tmdb, ep.get('season') if ep else None, (ep.get('number') or ep.get('episode')) if ep else None,
                    item.get('progress'), item.get('paused_at'))
        if self._wetrakr_ok:
            for target in ('movies', 'episodes'):
                ok, rows = self._wetrakr_client().get_list(f'/sync/tracking/playing/{target}')
                if not ok:
                    return None
                for row in rows:
                    if row.get('status') != 'paused' or row.get('progress') is None:
                        continue
                    episode = target == 'episodes'
                    add('wetrakr', (row.get('show_ids' if episode else 'ids') or {}).get('tmdb'),
                        row.get('season_number') if episode else None, row.get('number') if episode else None,
                        row.get('progress'), row.get('tracked_at'))
        return found

    # ── dropped / on hold ──────────────────────────────────────────────────

    def _sync_status(self):
        readers = {}
        if self._trakt_ok:
            readers['trakt'] = self._status_trakt_view
        if self._mdb_ok:
            readers['mdblist'] = self._status_mdblist_view
        if self._simkl_ok:
            readers['simkl'] = self._status_simkl_view
        if self._wetrakr_ok:
            readers['wetrakr'] = self._status_wetrakr_view

        def context(service, key):
            kind, tmdb = key.split(':')[:2]
            if service == 'simkl':
                state = self._simkl or {}
                return {'has_episodes': any(k.startswith(f'{tmdb}:') for k in state.get('ep_real') or ()), 'pace': self._status_pace}
            if service == 'wetrakr':
                return {'on_watched': (self._wt_lists or {}).get('other', {}).get(key) == 'watched'}
            return {}

        self._extra_run('status', 'cross_sync_status', readers, ('drop', 'hold', 'hidden', 'track', 'status', 'removed'), context)

    def _status_pace(self):
        self._simkl_pace()
        self._simkl_last_write = time.monotonic()   # the clock _simkl_pace compares with; wall-clock time here made the next wait last years

    def _status_trakt_view(self):
        from tmdbhelper.lib.script.sync.dropped import trakt_get_pages
        rows = trakt_get_pages(self.trakt, 'users', 'hidden', 'dropped', type='show')
        if rows is None:
            return None
        view = {}
        for row in rows:
            tmdb = _tmdb_of(row.get('show') or {})
            if tmdb:
                view[f'show:{tmdb}'] = ['dropped', str(row.get('dropped_at') or row.get('hidden_at') or '')[:19]]
        return _complete(view, len(rows))

    def _status_mdblist_view(self):
        raw = self._mdb_get_paginated('sync', 'dropped')
        if raw is None:
            return None
        view, rows = {}, raw.get('shows') or []
        for row in rows:
            tmdb = _tmdb_of(row.get('show') or row) or int(row.get('id') or 0)
            if tmdb:
                view[f'show:{tmdb}'] = ['dropped', str(row.get('dropped_at') or '')[:19]]
        return _complete(view, len(rows))

    def _status_simkl_view(self):
        state = self._simkl_state()
        if state is None:
            return None
        anime = set(state.get('anime') or ())
        view = {}
        for bucket, kind in (('movies', 'movie'), ('shows', 'show')):
            for tmdb, entry in (state.get(bucket) or {}).items():
                status = 'dropped' if entry[0] in ('dropped', 'notinteresting') else ('hold' if entry[0] == 'hold' and kind == 'show' else None)
                if status and not (kind == 'show' and tmdb in anime):
                    view[f'{kind}:{tmdb}'] = [status, '']
        return view

    def _status_wetrakr_view(self):
        lists = self._wetrakr_tracking()
        if lists is None:
            return None
        return {key: [name, ''] for key, name in lists['other'].items() if name in ('dropped', 'hold') and not (name == 'hold' and key.startswith('movie:'))}

    # ── favorites ──────────────────────────────────────────────────────────

    def _sync_favorites(self):
        readers = {}
        if self._trakt_ok:
            readers['trakt'] = self._favorites_trakt
        if self._wetrakr_ok:
            readers['wetrakr'] = self._favorites_wetrakr
        self._extra_run('favorites', 'cross_sync_favorites', readers, ('favorit',))

    def _favorites_trakt(self):
        from tmdbhelper.lib.script.sync.dropped import trakt_get_pages
        view, rows_read = {}, 0
        for kind in ('movies', 'shows'):
            rows = trakt_get_pages(self.trakt, 'sync', 'favorites', kind)
            if rows is None:
                return None
            for row in rows:
                rows_read += 1
                tmdb = _tmdb_of(row.get(kind[:-1]) or {})
                if tmdb:
                    view[f'{kind[:-1]}:{tmdb}'] = [1, str(row.get('listed_at') or '')[:19]]
        return _complete(view, rows_read)

    def _favorites_wetrakr(self):
        view, rows_read = {}, 0
        for kind in ('movie', 'show'):
            ok, rows = self._wetrakr_client().get_list(f'/sync/favorites/{kind}s')
            if not ok:
                return None
            for row in rows:
                rows_read += 1
                tmdb = _tmdb_of(row)
                if tmdb:
                    view[f'{kind}:{tmdb}'] = [1, str(row.get('favorited_at') or '')[:19]]
        return _complete(view, rows_read)
