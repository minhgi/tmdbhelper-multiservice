import time
from tmdbhelper.lib.addon.thread import SafeThread

WARMER_POLL_TIME = 15  # seconds between checks
WARMER_START_DELAY = 60  # let Kodi, the skin and the first syncs settle (this pass is also the startup preload)
WARMER_QUIET_TIME = 45  # seconds after the last invalidation before rebuilding: the skin re-requests its widgets first
WARMER_MAX_ATTEMPTS = 2  # per widget per cycle: building can itself trigger a sync that invalidates the caches again
WARMER_BACKOFF_FAILED = 1800  # seconds a widget is left alone after a build that raised or came back empty
WARMER_BACKOFF_BUSY = 600  # ... after the caches kept being invalidated while it was building
WARMER_PAUSE = 2  # seconds between two builds
WARMER_SETTINGS_QUIET = 10  # seconds after the last settings write before lists are looked for
WARMER_ASK_DELAY = 15  # seconds after start before the watch services are asked
WARMER_LOST_RETRY = 15  # seconds before a list that could not be saved is built again
WARMER_LOST_TRIES = 3  # builds of one list in WARMER_LOST_WINDOW
WARMER_LOST_WINDOW = 600
WARMER_MOVED_QUIET = 20  # seconds after the services' answer or a sync before the saved lists' marks are compared
WARMER_SEED_IDLE = 30  # seconds without input before the lists of pages the user has not opened yet are built
WARM_NEXT_PROPERTY = 'TMDbHelper.Widgets.WarmNext'
WARM_NEXT_MEMORY = 200
WARM_NEXT_AGAIN = 6 * 3600  # seconds before the next page of a TMDb list is warmed again; account lists only once
WARM_CALENDAR_EVERY = 1800  # seconds between two warm-ups of Your TV Calendar (its TMDb / Trakt data stays cached for 6 hours)


class WidgetWarmer(SafeThread):
    """Service thread. Rebuilds, in the background, the widget lists the user opened lately so that opening one is a
    cache hit, and fetches the next page of the list being read. All of it runs here, never inside a plugin call
    (plugin calls are short-lived interpreters), and pauses while a video plays or Kodi shuts down."""

    def __init__(self, parent):
        SafeThread.__init__(self)
        self.exit = False
        self.monitor = parent.update_monitor
        self._attempts = {}
        self._backoff = {}
        self._built = 0
        self._seeding = False
        self._seed_attempts = {}
        self._warmed_next = {}  # {paramstring: time}
        self._calendar_warmed = 0
        self._search_attempts = {}
        self._recent_text = None
        self._lost = {}  # {key of a saved list to build again: not before this time}
        self._lost_tries = {}  # {key: times of the last builds}
        self._lost_refused = {}  # {key: builds in a row that could not be saved}
        self._lost_stamp = None
        self._lost_since = 0.0
        self._moved_seen = None
        self._moved_at = 0.0
        self._wanted = {}  # 7.5.185: {key: (paramstring, last used, seasons_total, not before, tries)} of lists to build ahead of time
        self._look = False
        self._day = None
        self._settings_mtime = None
        self._changed_at = 0.0
        self._identity = None

    @property
    def _should_stop(self):
        return self.exit or self.monitor.abortRequested()

    def _paused(self):
        from tmdbhelper.lib.addon.plugin import get_setting
        from xbmc import Player
        if not get_setting('widget_prewarm'):
            return True
        return Player().isPlayingVideo()

    @staticmethod
    def _build(paramstring, row=False, marks_reset=True):
        """The same build a plugin call does for this paramstring, without a Kodi directory (handle -1).
        row=True: a plain list the skin shows as a row, built as a single page whatever window is open now."""
        from tmdbhelper.lib.items.router import Router
        from tmdbhelper.lib.items.routes import get_container
        router = Router(-1, paramstring)
        container = get_container(router.params.get('info'))(-1, router.paramstring, **router.params)
        container.row_build = True if row else None
        container.get_tmdb_id()
        items = container.get_directory(items_only=True)
        try:  # a background build is a list build too: clear Kodi's own resume points the services do not hold (7.0.110)
            from tmdbhelper.lib.items import kodi_marks
            marks = kodi_marks.stale_marks(items) if items and marks_reset else []  # 7.5.185: not for a list nobody opened
            if marks:
                kodi_marks.reset_marks(marks, kodi_marks.BEFORE_LIST + kodi_marks.AFTER_LIST)
        except Exception:
            pass
        return items, container

    def _warm_next(self):
        import xbmcgui
        home = xbmcgui.Window(10000)
        paramstring = home.getProperty(WARM_NEXT_PROPERTY)
        if not paramstring:
            return
        home.clearProperty(WARM_NEXT_PROPERTY)
        warmed = self._warmed_next.get(paramstring)
        if warmed and (self._is_account_list(paramstring) or time.time() - warmed < WARM_NEXT_AGAIN):
            return
        self._warmed_next.pop(paramstring, None)
        self._warmed_next[paramstring] = time.time()
        while len(self._warmed_next) > WARM_NEXT_MEMORY:
            del self._warmed_next[next(iter(self._warmed_next))]
        self._build(paramstring)  # fills the item caches; the page itself is built again when the user opens it

    @staticmethod
    def _is_account_list(paramstring):
        from urllib.parse import parse_qsl
        from tmdbhelper.lib.items.container import ACCOUNT_LIST_PREFIXES
        return str(dict(parse_qsl(paramstring)).get('info')).startswith(ACCOUNT_LIST_PREFIXES)

    def _rebuild_lost(self):
        """7.5.184: one saved season / episode list that a stop, a mark or a sync ended is built again, so opening it is instant. Every second."""
        import xbmcgui
        from tmdbhelper.lib.items.widget_cache import SHOW_DROPPED, eplist_enabled, lost_eplists, rebuild_lost_list, rebuild_wait
        stamp = xbmcgui.Window(10000).getProperty(SHOW_DROPPED)
        if stamp == self._lost_stamp and not self._lost:
            return
        if self._paused() or not eplist_enabled() or rebuild_wait():
            return
        now = time.time()
        if stamp != self._lost_stamp:
            self._lost_stamp = stamp  # first: an error here is not repeated every second
            found = lost_eplists(self._lost_since)
            self._lost_since = now - 1
            for k in found:
                self._lost_refused.pop(k, None)
            self._lost = {**{k: 0 for k in found}, **{k: v for k, v in self._lost.items() if k not in found}}  # the newest drop first
        key = next((k for k, after in self._lost.items() if after <= now), None)
        if not key or rebuild_wait(key):
            return
        tries = [t for t in self._lost_tries.get(key, ()) if now - t < WARMER_LOST_WINDOW]
        if len(tries) >= WARMER_LOST_TRIES:
            self._lost[key] = tries[0] + WARMER_LOST_WINDOW  # it keeps being dropped: leave it for a while
            return
        self._lost_tries[key] = tries + [now]
        self._lost.pop(key)  # an error must not bring it back at once
        if rebuild_lost_list(key) != 'retry':
            self._lost_refused.pop(key, None)
            return
        refused = self._lost_refused.get(key, 0) + 1
        if refused < WARMER_LOST_TRIES:
            self._lost_refused[key] = refused
            self._lost[key] = time.time() + WARMER_LOST_RETRY
        else:  # it cannot be saved: left until a new drop or new marks queue it again
            self._lost_refused.pop(key, None)

    def _look_for_moved(self):
        """After the services answered something new, or a sync ran: which saved lists show other marks now?"""
        from tmdbhelper.lib.items.widget_cache import activity_fps, eplist_enabled, get_last_invalidated, moved_eplists
        state = (activity_fps(), get_last_invalidated())
        if state != self._moved_seen:
            self._moved_seen, self._moved_at = state, time.time()
        elif self._moved_at and time.time() - self._moved_at >= WARMER_MOVED_QUIET and eplist_enabled():
            self._moved_at = 0.0
            for key in moved_eplists(lambda: self._should_stop or self._paused()):
                self._lost_refused.pop(key, None)
                self._lost.setdefault(key, 0)

    def _wait(self, seconds):
        """ Wait in 1 s steps. A next page asked for meanwhile is warmed at once, unless it comes from an account service
        (those stay on the normal check, so nothing is asked of them more often). """
        import xbmcgui
        ends = time.time() + seconds
        while not self._should_stop and time.time() < ends:
            if self.monitor.waitForAbort(1):
                return
            try:
                self._rebuild_lost()
            except Exception as exc:  # the failed list is already taken out of the queue; the others go on
                from tmdbhelper.lib.addon.logger import kodi_log
                kodi_log(f'WidgetWarmer: list rebuild failed: {exc}', 1)
            try:
                self._rebuild_wanted()
            except Exception as exc:
                from tmdbhelper.lib.addon.logger import kodi_log
                kodi_log(f'WidgetWarmer: list not built ahead of time: {exc}', 1)
            paramstring = xbmcgui.Window(10000).getProperty(WARM_NEXT_PROPERTY)
            if paramstring and not self._is_account_list(paramstring) and not self._paused():
                try:
                    self._warm_next()
                except Exception as exc:
                    from tmdbhelper.lib.addon.logger import kodi_log
                    kodi_log(f'WidgetWarmer error: {exc}', 1)

    def _warm_calendar(self):
        """Your TV Calendar is built from the TMDb / Trakt caches, which are empty after 6 hours without use (about 6 s to open against 3 s
        when they are filled). A menu that lists it sets WARM_CALENDAR_PROPERTY; its pages are built here, with the same call the window makes
        (nothing is shown, no resume points are touched), at most once per WARM_CALENDAR_EVERY. The window clears the request when it opens."""
        import time
        import xbmcgui
        from tmdbhelper.lib.addon.plugin import WARM_CALENDAR_PROPERTY
        home = xbmcgui.Window(10000)
        if not home.getProperty(WARM_CALENDAR_PROPERTY):
            return
        home.clearProperty(WARM_CALENDAR_PROPERTY)
        if time.time() - self._calendar_warmed < WARM_CALENDAR_EVERY:
            return
        self._calendar_warmed = time.time()
        from tmdbhelper.lib.items.router import Router
        from tmdbhelper.lib.window.showcalendar import calendar_path, calendar_windows, MAX_PAGES
        from tmdbhelper.lib.addon.logger import kodi_log
        started = time.time()
        pages = 0
        for start, days in calendar_windows():  # the page is built from several windows of days (7.0.127)
            for page in range(1, MAX_PAGES + 1):
                if self._should_stop or self._paused():
                    return
                pages += 1
                items = Router(-1, calendar_path(None, page, start, days)).get_directory(items_only=True) or []
                if not any(i and i.next_page for i in items):
                    break
        kodi_log(f'WidgetWarmer: Your TV Calendar warmed ({pages} page(s), {time.time() - started:.1f} s)', 2)

    def _bump_skins(self):
        from tmdbhelper.lib.script.method.kodi_utils import reload_widgets
        reload_widgets(invalidate=False)  # skins re-request their widgets; LastInvalidated stays, so no loop

    def _warm_widgets(self):
        import time
        from tmdbhelper.lib.items.widget_cache import (
            read_index, reconcile_index, needs_warm, save_cache, forget, get_last_invalidated, rowcache_enabled, INDEX_MAX_AGE)
        from tmdbhelper.lib.addon.logger import kodi_log
        last = get_last_invalidated()
        if last and time.time() - last < WARMER_QUIET_TIME:
            return True  # busy: nothing else is built meanwhile
        now = time.time()
        rows_on = rowcache_enabled()
        due = [
            (key, entry) for key, entry in (reconcile_index(read_index()) or {}).items()
            if (rows_on or not entry.get('row'))
            and now - entry.get('used', 0) < INDEX_MAX_AGE
            and self._attempts.get(key, 0) < WARMER_MAX_ATTEMPTS
            and self._backoff.get(key, 0) < now
            and needs_warm(key, entry)]
        if not due:
            if self._built:  # this cycle is complete: tell the skins once
                self._bump_skins()
            self._built = 0
            self._attempts = {}
            return False
        from tmdbhelper.lib.items.widget_cache import row_is_personal
        key, entry = max(due, key=lambda i: (row_is_personal(i[1].get('ps') or ''), i[1].get('used', 0)))  # 7.5.185: personal rows first
        self._attempts[key] = self._attempts.get(key, 0) + 1
        paramstring = entry.get('ps')
        if not paramstring:
            return True
        row = bool(entry.get('row'))
        try:
            items, container = self._build(paramstring, row)
        except Exception as exc:
            self._backoff[key] = now + WARMER_BACKOFF_FAILED
            kodi_log(f'WidgetWarmer: build failed for {key}: {exc}', 1)
            return True
        if get_last_invalidated() != last or self._should_stop:
            if self._attempts[key] >= WARMER_MAX_ATTEMPTS:
                self._backoff[key] = now + WARMER_BACKOFF_BUSY  # invalidated while building twice: leave it for a while
            return True  # the data changed while building: this result may be older than the change
        if not items or (row and (container.container_update or container.container_refresh)):
            self._backoff[key] = now + WARMER_BACKOFF_FAILED
            forget(key)  # empty now: do not keep serving the old items
            return True
        save_cache(paramstring, items, container.plugin_category, container.container_content, touch=False, row=row, **container._row_info())
        self._built += 1
        kodi_log(f'WidgetWarmer: rebuilt {key}', 2)
        return True

    def _seed_widgets(self):
        """Build, one per call and only while the user is idle, the lists of the skin's pages that have no cache yet
        (never opened, or older than the startup limit), so the first visit to a page is instant. No skin nudge
        afterwards: a page that is not on screen loads from the cache when it is opened."""
        import time
        from tmdbhelper.lib.addon.plugin import get_condvisibility
        from tmdbhelper.lib.addon.logger import kodi_log
        from tmdbhelper.lib.items.widget_cache import (
            seed_enabled, seed_entries, seed_needs_warm, save_cache, get_last_invalidated, rowcache_enabled, _get_cache_key)
        self._seeding = False  # True only right after a seed was built: the next one follows soon, otherwise the normal poll time
        if not seed_enabled() or not get_condvisibility(f'System.IdleTime({WARMER_SEED_IDLE})'):
            return
        last = get_last_invalidated()
        now = time.time()
        rows_on = rowcache_enabled()
        for paramstring, row in seed_entries():
            if row and not rows_on:
                continue  # rows are not served with the setting off
            key = _get_cache_key(paramstring, row)
            if self._seed_attempts.get(key, 0) >= WARMER_MAX_ATTEMPTS or self._backoff.get(key, 0) > now:
                continue
            if not seed_needs_warm(paramstring, row):
                continue
            self._seed_attempts[key] = self._seed_attempts.get(key, 0) + 1
            try:
                items, container = self._build(paramstring, row)
            except Exception as exc:
                self._backoff[key] = now + WARMER_BACKOFF_FAILED
                kodi_log(f'WidgetWarmer: seed build failed for {key}: {exc}', 1)
                return
            if get_last_invalidated() != last or self._should_stop:
                return  # the data changed while building: try again later
            if not items or (row and (container.container_update or container.container_refresh)):
                self._backoff[key] = now + WARMER_BACKOFF_FAILED
                return
            save_cache(paramstring, items, container.plugin_category, container.container_content, touch=False, row=row, **container._row_info())
            kodi_log(f'WidgetWarmer: seeded {key}', 2)
            self._seeding = True
            return
        self._seed_attempts = {}  # nothing left to build

    @staticmethod
    def _identity_now():
        """What decides which saved copies are used: the settings part of their names, and the sign-ins."""
        from tmdbhelper.lib.items.widget_cache import eplist_salt, signed_in
        return eplist_salt(), signed_in()

    def _watch_settings(self):
        """7.5.185: note the three moments lists are looked for: this Kodi start, a new day, and changed settings or sign-ins.
        Every second; it reads a file time unless something was written."""
        import os
        import xbmc
        import xbmcvfs
        from tmdbhelper.lib.items.widget_cache import _eplist_day
        try:
            mtime = os.path.getmtime(xbmcvfs.translatePath('special://profile/addon_data/plugin.video.themoviedb.helper/settings.xml'))
        except OSError:
            mtime = 0
        if self._identity is None:
            self._settings_mtime, self._identity, self._day, self._look = mtime, self._identity_now(), _eplist_day(), True
            return
        if mtime != self._settings_mtime:
            self._settings_mtime, self._changed_at = mtime, time.time()
        if self._changed_at and time.time() - self._changed_at >= WARMER_SETTINGS_QUIET and not xbmc.getCondVisibility('Window.IsVisible(addonsettings)'):
            changed_at, self._changed_at = self._changed_at, 0.0
            salt, signed = self._identity_now()
            old_salt, old_signed = self._identity
            signed = old_signed if signed is None else signed
            if (salt, signed) != (old_salt, old_signed):  # not for a renewed token, or a switch put back
                self._identity, self._look, self._wanted = (salt, signed), True, {}
                if signed != old_signed:
                    self._rows_after_sign_in(changed_at)
        day = _eplist_day()
        if day != self._day:
            self._day, self._look = day, True

    def _rows_after_sign_in(self, changed_at):
        """A sign-in (and WeTrakr's sign-out) tells nobody: the home rows are asked for again, unless that already happened."""
        from tmdbhelper.lib.items.widget_cache import _row_floors
        if _row_floors().get('hard', 0) >= changed_at - 30:
            return
        from tmdbhelper.lib.script.method.kodi_utils import reload_widgets
        reload_widgets(bridge=False, keep_lists=True)

    @staticmethod
    def _ask_services(paramstring):
        """Ask the watch services what a build of this list would ask them, so a saved list can be compared without waiting."""
        from tmdbhelper.lib.items.router import Router
        from tmdbhelper.lib.items.routes import get_container
        from tmdbhelper.lib.items.widget_cache import activity_uses, _note_no_answer
        router = Router(-1, paramstring)
        container = get_container(router.params.get('info'))(-1, router.paramstring, **router.params)
        container._eplist_presync()
        _note_no_answer(activity_uses(router.params.get('info')))

    def _ask_if_needed(self, recent):
        """Ask once if a recent list was built with a service that has no current answer here. True when asked."""
        from tmdbhelper.lib.items.widget_cache import activities_need_refresh
        needed = [(used, ps, head) for used, ps, head in recent.values() if activities_need_refresh(head)]
        if not needed:
            return False
        self._ask_services(max(needed, key=lambda i: (i[2].get('info') == 'episodes', i[0]))[1])
        return True

    def _rebuild_wanted(self):
        """7.5.185: build the recent lists that have no usable copy, one per second at most."""
        import xbmc
        from tmdbhelper.lib.addon.logger import kodi_log
        from tmdbhelper.lib.items.widget_cache import eplist_enabled, rebuild_wait, rebuild_wanted, recent_requests, wanted_eplists
        self._watch_settings()
        if not (self._look or self._wanted):
            return
        if self._paused() or not eplist_enabled() or rebuild_wait() or xbmc.getCondVisibility('Window.IsVisible(addonsettings)'):
            return
        now = time.time()
        if self._look:
            self._look = False  # first: an error here is not repeated every second
            recent = recent_requests()
            self._ask_if_needed(recent)
            found = wanted_eplists(lambda: self._should_stop or self._paused(), recent)
            self._wanted = {k: (ps, used, total, 0, 0) for k, (ps, used, total) in found.items()}
            if found:
                kodi_log(f'EpList: {len(found)} recent list(s) to build ahead of time', 2)
            return
        key = next((k for k, v in self._wanted.items() if v[3] <= now), None)
        if not key or rebuild_wait(key):
            return
        paramstring, used, total, _, tries = self._wanted.pop(key)  # first: an error must not bring it back at once
        if rebuild_wanted(key, paramstring, used, total) == 'retry' and tries + 1 < WARMER_LOST_TRIES:
            self._wanted[key] = (paramstring, used, total, time.time() + WARMER_LOST_RETRY, tries + 1)

    def _startup_ask(self):
        """7.5.185: ask the watch services shortly after start, so the first season or episode list does not wait for them."""
        from jurialmunkey.window import get_property
        from tmdbhelper.lib.addon.logger import kodi_log
        from tmdbhelper.lib.addon.plugin import get_setting
        from tmdbhelper.lib.items.widget_cache import eplist_enabled, recent_requests, signed_in
        if self.monitor.waitForAbort(WARMER_ASK_DELAY):
            return
        if get_setting('service_trakt') and (signed_in() or [False])[0]:
            for _ in range(30):  # the start-up job signs in to Trakt first: do not renew the token beside it
                if get_property('TraktIsAuth'):
                    break
                if self.monitor.waitForAbort(1):
                    return
            if not get_property('TraktIsAuth'):
                return  # still signing in: the first list asks, as before
        if self._should_stop or self._paused() or not eplist_enabled():
            return
        started = time.time()
        if self._ask_if_needed(recent_requests()):
            kodi_log(f'EpList: services asked at startup ({time.time() - started:.2f} s)', 2)

    def _tick(self):
        try:
            from tmdbhelper.lib.items.widget_cache import publish_skin_rows
            publish_skin_rows()  # cheap: only rewritten when the skin's settings changed
        except Exception as exc:
            from tmdbhelper.lib.addon.logger import kodi_log
            kodi_log(f'WidgetWarmer: skin rows not published: {exc}', 1)
        try:
            from tmdbhelper.lib.items.widget_cache import persist_recent_searches
            self._recent_text = persist_recent_searches(self._recent_text)  # small write, only when changed; runs even while paused
        except Exception as exc:
            from tmdbhelper.lib.addon.logger import kodi_log
            kodi_log(f'WidgetWarmer: recent searches not persisted: {exc}', 1)
        if self._paused():
            self._seeding = False
            return
        try:
            self._look_for_moved()
        except Exception as exc:
            from tmdbhelper.lib.addon.logger import kodi_log
            kodi_log(f'WidgetWarmer: saved lists not compared: {exc}', 1)
        self._warm_next()
        if self._should_stop:
            return
        self._warm_calendar()
        if self._should_stop:
            return
        if self._warm_widgets():
            self._seeding = False
        elif not self._should_stop:
            if self._warm_search():
                self._seeding = True
            else:
                self._seed_widgets()

    def _warm_search(self):
        """Rebuild one recent search whose cache needs warming, while idle and well clear of active typing.
        Returns True if it built (or tried to build) one this tick, else False."""
        try:
            from tmdbhelper.lib.items.widget_cache import (
                search_prewarm_enabled, recent_searches, search_needs_warm, search_key, save_search_cache,
                get_last_invalidated, SEARCH_LATEST, SEARCH_PREWARM_AFTER_TYPING)
            if not search_prewarm_enabled():
                return False
            from tmdbhelper.lib.addon.plugin import get_condvisibility
            if not get_condvisibility(f'System.IdleTime({WARMER_SEED_IDLE})'):
                return False
            import time
            import xbmcgui
            prop = xbmcgui.Window(10000).getProperty(SEARCH_LATEST)
            if prop:
                try:
                    age = time.time() - float(prop.split('|', 1)[0])
                except ValueError:
                    age = float('inf')  # malformed value: never block prewarm or crash the tick
                if age < SEARCH_PREWARM_AFTER_TYPING:
                    return False
            last = get_last_invalidated()
            if last and time.time() - last < WARMER_QUIET_TIME:
                return False
            for _type, e in recent_searches():
                ps = e.get('ps', '')
                key = search_key(ps)
                if self._search_attempts.get(key, 0) >= WARMER_MAX_ATTEMPTS or self._backoff.get(key, 0) > time.time():
                    continue
                if not search_needs_warm(ps):
                    continue
                self._search_attempts[key] = self._search_attempts.get(key, 0) + 1
                built = time.time()
                try:
                    items, container = self._build(ps)
                except Exception as exc:
                    from tmdbhelper.lib.addon.logger import kodi_log
                    kodi_log(f'WidgetWarmer: search warm failed for {key}: {exc}', 1)
                    self._backoff[key] = time.time() + WARMER_BACKOFF_FAILED
                    return True
                if get_last_invalidated() != last or self._should_stop:
                    return True  # not saved: something changed mid-build
                if not items:
                    self._backoff[key] = time.time() + WARMER_BACKOFF_FAILED
                    return True
                save_search_cache(ps, items, built, container, origin='prewarm')
                from tmdbhelper.lib.addon.logger import kodi_log
                kodi_log(f'WidgetWarmer: prewarmed search {key} ({time.time() - built:.1f} s)', 2)
                return True
            self._search_attempts = {}
            return False
        except Exception as exc:
            from tmdbhelper.lib.addon.logger import kodi_log
            kodi_log(f'WidgetWarmer: search warm error: {exc}', 1)
            return False

    def run(self):
        from tmdbhelper.lib.addon.logger import kodi_log
        from tmdbhelper.lib.items.widget_cache import cleanup_tmp
        cleanup_tmp()
        try:
            from tmdbhelper.lib.items.widget_cache import publish_skin_rows, read_skin_rows
            if not read_skin_rows():
                publish_skin_rows()  # first run: the plugin calls need it to know which lists are skin rows (later runs reuse the file)
        except Exception as exc:
            kodi_log(f'WidgetWarmer error: {exc}', 1)
        try:
            from tmdbhelper.lib.items.widget_cache import preload_recent_searches
            self._recent_text = preload_recent_searches()
        except Exception as exc:
            kodi_log(f'WidgetWarmer error: {exc}', 1)
        started = time.time()
        try:
            self._startup_ask()
        except Exception as exc:
            kodi_log(f'WidgetWarmer: services not asked at startup: {exc}', 1)
        self.monitor.waitForAbort(max(1, WARMER_START_DELAY - (time.time() - started)))
        while not self._should_stop:
            try:
                self._tick()
            except Exception as exc:
                kodi_log(f'WidgetWarmer error: {exc}', 1)
            self._wait(WARMER_PAUSE if (self._built or self._seeding) and not self._should_stop else WARMER_POLL_TIME)
        try:
            from tmdbhelper.lib.items.widget_cache import persist_recent_searches
            persist_recent_searches(self._recent_text)  # a search settled since the last tick must not be lost on Quit
        except Exception:
            pass
