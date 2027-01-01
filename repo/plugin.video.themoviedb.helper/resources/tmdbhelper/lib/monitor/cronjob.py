from tmdbhelper.lib.addon.thread import SafeThread


BRIDGE_TICK = 5  # seconds between checks of the bridge triggers (monitor/bridge_trigger.py)
CRONJOB_POLL_TIME = 180  # Reduced from 600: LastInvalidated is now the primary widget-refresh signal; CronJob is just the safety net. Polling every 3 min costs ~zero (one cleared window property per poll when nothing changed).


class CronJobMonitor(SafeThread):

    _poll_time = CRONJOB_POLL_TIME

    def __init__(self, parent, update_hour=0):
        SafeThread.__init__(self)
        self.exit = False
        self.update_hour = update_hour
        self.update_monitor = parent.update_monitor
        self._bridge_held_since = 0.0  # when a due Cross-Service Sync run started waiting because Kodi was busy
        self._sc_thread = None  # the thread cleaning deferred cache databases (_do_cleanup_simplecache)

    @staticmethod
    def _run_steps(steps, when):
        """ Run each step on its own: a step that raises is logged and skipped, it must never end this thread
        (it holds the poll loop, so an uncaught error in one startup step used to stop every later job until Kodi restarted). """
        for step in steps:
            try:
                step()
            except Exception as exc:
                from tmdbhelper.lib.addon.logger import kodi_log
                kodi_log(f'CronJob {when}: {step.__name__} failed and was skipped: {exc!r}', 1)

    def _on_startup(self):
        self._run_steps((
            self._do_delete_old_databases,
            self._do_recache_kodidb,
            self._do_trakt_authorization,
            self._do_service_sign_in_notice,
            self._do_check_widget_freshness,
            self._do_bridge_sync_startup,
            self._do_anime_fribb_update,
        ), 'startup')

    def _on_poll(self):
        self._run_steps((
            self._do_api_limit_check,
            self._do_library_update_check,
            self._do_reset_trakt_lastactivities,
            self._do_check_widget_freshness,  # after the reset above: it reads Trakt's activities fresh and leaves them for the next sync
            self._do_trakt_token_refresh_check,
            self._do_trakt_refused_notice,
            self._do_wetrakr_renew_check,
            self._do_cleanup_widget_cache,   # Item 5: delete widget_cache/*.json older than 24h (not the saved season / episode / search lists: ep_*.json, se_*.json)
            self._do_cleanup_eplists,        # 7.5.153: once every 24 h, delete the saved season / episode lists whose life is over
            self._do_cleanup_image_cache,    # Item 4: prune blur_v2/crop_v2/desaturate_v2 dirs
            self._do_cleanup_simplecache,    # cache databases whose cleanup a list build left for the service (files/scache.py)
            self._do_bridge_sync,
            self._do_anime_fribb_update,
        ), 'poll')

    def _do_api_limit_check(self):
        """ After an announced request limit has reset, send one counted request so "working again" shows even if nothing else asks """
        from tmdbhelper.lib.addon import api_limit
        for service in api_limit.probes_due():
            self._api_limit_probe(service)
        try:    # changes saved while MDBList, Simkl or WeTrakr was paused go out as soon as that service answers again
            from tmdbhelper.lib.monitor.outbox_send import send_saved
            send_saved()
        except Exception as exc:
            from tmdbhelper.lib.addon.logger import kodi_log
            kodi_log(f'Outbox: sending saved changes failed - {type(exc).__name__}: {exc}', 1)

    def _api_limit_probe(self, service):
        from tmdbhelper.lib.addon.plugin import get_current_setting as get_setting
        if service == 'trakt':
            if get_setting('service_trakt') and self.trakt_api.authorization:
                self.trakt_api.get_simple_api_request('https://api.trakt.tv/sync/last_activities', headers=self.trakt_api.headers)
        elif service == 'mdblist':
            from tmdbhelper.lib.api.mdblist.api import MDbList
            mdblist = MDbList()
            if get_setting('service_mdblist') and mdblist.user_token.value:
                mdblist.get_simple_api_request(mdblist.get_request_url('lists', 'user'), headers=mdblist.auth_headers)
        elif service == 'simkl':
            from tmdbhelper.lib.api.simkl.api import SimklAPI
            simkl = SimklAPI()
            if get_setting('service_simkl') and simkl.user_token.value:
                simkl.get_simple_api_request(
                    f'{simkl.req_api_url}/sync/activities?client_id={simkl.client_id}', headers=simkl.auth_headers)
        elif service == 'wetrakr':
            from tmdbhelper.lib.api.wetrakr.api import WeTrakrAPI
            wetrakr = WeTrakrAPI()
            if wetrakr.is_authorized:
                wetrakr.user_request('GET', '/account/plan-usage')

    def _do_wetrakr_renew_check(self):
        """ Renew the WeTrakr sign-in a day before it expires, also when nothing uses WeTrakr in that last day """
        from tmdbhelper.lib.addon.plugin import get_current_setting as get_setting
        if not get_setting('service_wetrakr'):
            return
        from tmdbhelper.lib.api.wetrakr.api import WeTrakrAPI
        api = WeTrakrAPI()
        if api.is_authorized:
            api.renew_early()

    def _do_anime_fribb_update(self):
        """Keep the offline AniList to TMDb id index (api/anilist/fribb.py) fresh: built weekly, and only once the anime id
        table exists (the user has opened an anime list). Runs in its own thread, 30 s after it is started, so a 7.5 MB
        download never holds up this loop or the startup tasks; a list build only ever reads the index."""
        try:
            if getattr(self, '_fribb_thread', None) is not None and self._fribb_thread.is_alive():
                return
            from tmdbhelper.lib.api.anilist import fribb
            if not fribb.update_due():
                return
            monitor = self.update_monitor

            def _run():
                monitor.waitForAbort(30)
                if monitor.abortRequested():
                    return
                try:
                    fribb.update_db(abort=monitor.abortRequested)
                except Exception as exc:
                    from tmdbhelper.lib.addon.logger import kodi_log
                    kodi_log(f'Anime Fribb index: update error: {exc}', 2)

            self._fribb_thread = SafeThread(target=_run)
            self._fribb_thread.start()
        except Exception:
            pass

    def _do_cleanup_widget_cache(self):
        """Delete widget_cache/*.json files with mtime older than 24 hours. (Item 5)
        Abort-aware: yields between deletes if Kodi is shutting down.
        """
        import os
        import time
        try:
            import xbmcaddon
            import xbmcvfs
            profile = xbmcvfs.translatePath(xbmcaddon.Addon().getAddonInfo('profile'))
            cache_dir = os.path.join(profile, 'widget_cache')
            if not os.path.isdir(cache_dir):
                return
            max_age = 86400  # 24 hours
            now = time.time()
            removed = 0
            for fname in os.listdir(cache_dir):
                if self.update_monitor.abortRequested():
                    return
                if not fname.endswith(('.json', '.lst')) or fname.startswith(('ep_', 'se_')):  # ep_* season / episode lists, se_* search lists: their own life and cleanup (widget_cache.cleanup_eplists)
                    continue
                fpath = os.path.join(cache_dir, fname)
                try:
                    if now - os.path.getmtime(fpath) > (3 * max_age if fname.endswith('.lst') else max_age):  # a saved row: 3 days (public ones are shown that long)
                        xbmcvfs.delete(fpath)
                        removed += 1
                except OSError:
                    pass
            if removed:
                from tmdbhelper.lib.addon.logger import kodi_log
                kodi_log(f'CronJob: removed {removed} expired widget cache file(s)', 2)
        except Exception:
            pass

    def _do_cleanup_eplists(self):
        """Once every 24 hours: delete the saved season / episode lists that are past their life (an ended show 30 days, a show still airing until its
        next air date or 14 days, an older add-on version) and the saved search lists (30 days; a title not released yet: until its date, at most 14 days). The poll runs every few minutes; the due time is kept in a file, so it holds across restarts."""
        from tmdbhelper.lib.items.widget_cache import run_eplist_cleanup
        run_eplist_cleanup(abort=self.update_monitor.abortRequested)

    def _do_cleanup_simplecache(self):
        """Clean the cache databases a list build found due and left for us (files/scache.py). Runs on its own thread so the poll
        loop never waits for it; skips while Kodi is busy with a start-of-video / scrape hold, a busy dialog or a list that is
        still loading, and tries again at the next poll. Playing a video does not stop it: the cleanup is one DELETE."""
        if self._sc_thread is not None and self._sc_thread.is_alive():
            return
        import xbmc
        import xbmcgui
        from tmdbhelper.lib.files import scache
        scache.flush()  # the service's own "used today" notes
        if not xbmcgui.Window(10000).getProperty(scache.CLEANUP_REGISTRY):
            return

        def _busy():
            from tmdbhelper.lib.monitor import bridge_hold
            return bool(
                bridge_hold.hold_reason(start=False)
                or xbmc.getCondVisibility('Window.IsActive(busydialog) | Window.IsActive(busydialognocancel) | Container.IsUpdating'))

        def _run():
            try:
                scache.run_deferred_cleanups(abort=self.update_monitor.abortRequested, busy=_busy)
            except Exception as exc:
                from tmdbhelper.lib.addon.logger import kodi_log
                kodi_log(f'CronJob poll: deferred cache cleanup failed: {exc!r}', 1)

        self._sc_thread = SafeThread(target=_run)
        self._sc_thread.start()

    def _do_cleanup_image_cache(self):
        """Prune image cache dirs by mtime (>14 days) then hard-cap at 100MB oldest-first. (Item 4)
        Abort-aware: yields between deletes if Kodi is shutting down so cleanup can't
        delay shutdown beyond a single delete. (Audit fix v6.0.29 — Bug #5.)
        """
        import os
        import time
        _IMAGE_DIRS = ('blur_v2', 'crop_v2', 'desaturate_v2')
        _MAX_AGE = 14 * 86400       # 14 days
        _MAX_BYTES = 100 * 1024 * 1024  # 100 MB
        try:
            import xbmcaddon
            import xbmcvfs
            profile = xbmcvfs.translatePath(xbmcaddon.Addon().getAddonInfo('profile'))
            now = time.time()
            all_files = []
            for dirname in _IMAGE_DIRS:
                if self.update_monitor.abortRequested():
                    return
                dirpath = os.path.join(profile, dirname)
                if not os.path.isdir(dirpath):
                    continue
                for fname in os.listdir(dirpath):
                    if self.update_monitor.abortRequested():
                        return
                    fpath = os.path.join(dirpath, fname)
                    try:
                        st = os.stat(fpath)
                        if now - st.st_mtime > _MAX_AGE:
                            xbmcvfs.delete(fpath)
                        else:
                            all_files.append((st.st_mtime, st.st_size, fpath))
                    except OSError:
                        pass
            # Size cap: prune oldest files until under 100 MB
            all_files.sort(key=lambda x: x[0])
            total = sum(s for _, s, _ in all_files)
            for mtime, size, fpath in all_files:
                if self.update_monitor.abortRequested():
                    return
                if total <= _MAX_BYTES:
                    break
                try:
                    xbmcvfs.delete(fpath)
                    total -= size
                except Exception:
                    pass
        except Exception:
            pass

    @property
    def trakt_api(self):
        try:
            return self._trakt_api
        except AttributeError:
            from tmdbhelper.lib.api.trakt.api import TraktAPI
            self._trakt_api = TraktAPI()
            return self._trakt_api

    @staticmethod
    def _do_delete_old_databases():
        from tmdbhelper.lib.script.method.maintenance import clean_old_databases
        clean_old_databases()

    @staticmethod
    def _do_recache_kodidb():
        from tmdbhelper.lib.script.method.maintenance import recache_kodidb
        recache_kodidb(notification=False)

    def _do_trakt_authorization(self):
        from tmdbhelper.lib.addon.plugin import get_current_setting as get_setting
        if not get_setting('service_trakt'):
            return
        from jurialmunkey.parser import boolean
        from jurialmunkey.window import get_property
        self.trakt_api.authorize(confirmation=True)
        self.update_monitor.waitForAbort(1)
        if not boolean(get_property('TraktIsAuth')):
            return
        from tmdbhelper.lib.script.method.trakt import get_stats
        get_stats()

    def _do_trakt_refused_notice(self):
        """ A refused Trakt login is noted by whoever tried to renew it; the notice is shown from here (api/trakt/api.py) """
        from tmdbhelper.lib.addon.plugin import get_current_setting as get_setting
        if not get_setting('service_trakt'):
            return
        from tmdbhelper.lib.api.trakt.api import show_refused_login_notice
        show_refused_login_notice()

    def _trakt_confirmed(self):
        """ True when Trakt is on and its startup check (the step before the notice) has passed """
        from tmdbhelper.lib.addon.plugin import get_current_setting as get_setting
        if not get_setting('service_trakt'):
            return False
        from jurialmunkey.parser import boolean
        from jurialmunkey.window import get_property
        return bool(boolean(get_property('TraktIsAuth')) and self.trakt_api.authorization and not self.trakt_api.is_token_expired())

    def _do_service_sign_in_notice(self):
        """ One startup popup for every signed-in service. Trakt: only when its check above passed. The others: from the saved sign-in
        only, no API call """
        from tmdbhelper.lib.addon.plugin import get_current_setting as get_setting, fresh_settings, ADDONPATH
        try:
            trakt = self._trakt_confirmed()
        except Exception as exc:  # the other services are still named
            from tmdbhelper.lib.addon.logger import kodi_log
            kodi_log(f'Startup sign-in notice: Trakt state not read: {exc!r}', 1)
            trakt = False
        with fresh_settings():
            if not get_setting('startup_notifications'):
                return
            names = [name for name, switch, keys in (
                ('MDBList', 'service_mdblist', ('mdblist_token', 'mdblist_apikey')),
                ('Simkl', 'service_simkl', ('simkl_token',)),
                ('WeTrakr', 'service_wetrakr', ('wetrakr_token',)),
            ) if get_setting(switch) and any(get_setting(key, 'str') for key in keys)]
            if trakt:
                names.insert(0, 'Trakt')
        if not names:
            return
        from xbmcgui import Dialog
        from tmdbhelper.lib.addon.logger import kodi_log
        kodi_log(f'Startup sign-in notice: {", ".join(names)}', 1)
        text = names[0] if len(names) == 1 else f'{", ".join(names[:-1])} and {names[-1]}'
        Dialog().notification('TMDbHelper', f'{text} authorized', icon=f'{ADDONPATH}/icon.png')

    def _do_reset_trakt_lastactivities(self):
        from tmdbhelper.lib.addon.plugin import get_current_setting as get_setting
        if not get_setting('service_trakt'):
            return
        from jurialmunkey.window import get_property
        from tmdbhelper.lib.addon.consts import LASTACTIVITIES_DATA
        get_property(LASTACTIVITIES_DATA, clear_property=True)

    _widget_stamp_handled = ''  # the newest Trakt watched time this thread already asked the widgets to catch up with (once each: no rebuild loop)

    def _do_check_widget_freshness(self):
        """A viewing that Trakt holds but this add-on did not see leaves the cached widget rows with the old watched counts, so every
        badge reads too high and never reaches zero. Nothing but a play stop, a menu action or a settings change refreshed the caches,
        and a cache under 6 h old is served again at every start. Here Trakt's newest watched time (movies, episodes) is compared with
        (a) the watched data this add-on last synced and (b) the time each cached widget was built; either one behind asks for a
        soft refresh: the rows stay up and the widget warmer rebuilds them in the background, then the skins reload.
        Once per watched time: if the sync could not catch up, the check does not run the rebuild over and over."""
        from tmdbhelper.lib.addon.plugin import get_current_setting as get_setting
        if not get_setting('service_trakt') or not get_setting('trakt_watchedindicators'):
            return
        from jurialmunkey.parser import boolean
        from jurialmunkey.window import get_property
        if not boolean(get_property('TraktIsAuth')) or not self.trakt_api.authorization:
            return
        from datetime import datetime, timezone
        from tmdbhelper.lib.addon.logger import kodi_log
        from tmdbhelper.lib.api.trakt.sync.activity import SyncLastActivities
        from tmdbhelper.lib.api.trakt.sync.datasync import SyncData
        from tmdbhelper.lib.items.widget_cache import caches_older_than
        syncdata = SyncData(self.trakt_api)
        activities = SyncLastActivities(syncdata)
        stamps = [((activities.json.get(k) or {}).get('watched_at') or '') for k in ('episodes', 'movies')]
        newest = max(stamps)
        if not newest or newest == self._widget_stamp_handled:
            return
        sync_behind = any(
            s and activities.is_expired(syncdata.cache.get_activity(item_type, 'watched'), keys=(key, 'watched_at'))
            for s, item_type, key in ((stamps[0], 'show', 'episodes'), (stamps[1], 'movie', 'movies')))
        try:
            newest_time = datetime.strptime(newest[:19], '%Y-%m-%dT%H:%M:%S').replace(tzinfo=timezone.utc).timestamp()
        except ValueError:
            newest_time = 0
        from tmdbhelper.lib.items.widget_cache import own_viewing
        if newest_time and not sync_behind and own_viewing(newest_time):  # a sync that is behind is still asked to catch up
            self._widget_stamp_handled = newest  # this Kodi made that viewing: the rows holding the title were already ended
            return
        cache_behind = bool(newest_time) and caches_older_than(newest_time)
        if not sync_behind and not cache_behind:
            self._widget_stamp_handled = newest  # nothing is behind: nothing to ask for until Trakt reports a newer viewing
            return
        self._widget_stamp_handled = newest
        from tmdbhelper.lib.script.method.kodi_utils import reload_widgets
        kodi_log(f'CronJob: Trakt watched at {newest} is newer than the {"synced data" if sync_behind else "widget caches"}, widgets refreshing in the background', 2)
        reload_widgets(soft=True)

    def _do_trakt_token_refresh_check(self):
        """Periodically check if the Trakt token is expired or about to expire and refresh it.
        This ensures long-running Kodi sessions stay authorized with 24-hour tokens."""
        from tmdbhelper.lib.addon.plugin import get_current_setting as get_setting
        if not get_setting('service_trakt'):
            return
        try:
            if not self.trakt_api.authorization:
                return
            if not self.trakt_api.is_token_expired():
                return
            from tmdbhelper.lib.addon.logger import kodi_log
            kodi_log('CronJob: Trakt token expired or expiring soon, refreshing', 2)
            if self.trakt_api.refresh_token():
                kodi_log('CronJob: Trakt token refreshed successfully', 1)
            else:
                kodi_log('CronJob: Trakt token refresh failed', 1)
        except Exception:
            pass

    def _do_library_update(self):
        from tmdbhelper.lib.addon.plugin import executebuiltin
        from tmdbhelper.lib.addon.tmdate import get_datetime_now, get_timedelta
        executebuiltin('RunScript(plugin.video.themoviedb.helper,library_autoupdate)')
        executebuiltin(f'Skin.SetString(TMDbHelper.AutoUpdate.LastTime,{get_datetime_now().strftime("%Y-%m-%dT%H:%M:%S")})')
        self.library_update_next += get_timedelta(hours=24)  # Set next update for tomorrow

    def _do_library_update_check(self):
        from jurialmunkey.parser import try_int
        from tmdbhelper.lib.addon.tmdate import convert_timestamp, get_datetime_now, get_timedelta, get_datetime_today, get_datetime_time, get_datetime_combine
        from tmdbhelper.lib.addon.plugin import get_current_setting as get_setting, get_infolabel
        if not get_setting('library_autoupdate'):
            return
        self.library_update_next = get_datetime_combine(get_datetime_today(), get_datetime_time(try_int(self.update_hour)))
        self.library_update_last = get_infolabel('Skin.String(TMDbHelper.AutoUpdate.LastTime)')
        self.library_update_last = convert_timestamp(self.library_update_last) if self.library_update_last else None

        # If we've already updated the library today then set a new next update time for tomorrow
        if self.library_update_last and self.library_update_last > self.library_update_next:
            self.library_update_next += get_timedelta(hours=24)

        # If the next update timestamp has elapsed then we should update the library
        if get_datetime_now() > self.library_update_next:
            self._do_library_update()

    def _do_bridge_sync_startup(self):
        """Run bridge sync ~10s after startup in a background thread so Trakt auth
        and initial data sync can settle before we compare the services."""
        from tmdbhelper.lib.monitor.bridge_sync import bridge_enabled
        if not bridge_enabled(self.trakt_api):     # cross-sync on and at least two of Trakt / MDBList / Simkl take part
            return

        monitor = self.update_monitor

        def _run():
            from tmdbhelper.lib.monitor import bridge_hold
            monitor.waitForAbort(bridge_hold.STARTUP_SETTLE)
            if monitor.abortRequested():
                return
            waited = bridge_hold.wait_clear(bridge_hold.MAX_DELAY, abort=monitor.abortRequested)
            if monitor.abortRequested():
                return
            if waited:
                from tmdbhelper.lib.monitor.bridge_sync import run_due
                if not run_due():
                    return      # another trigger ran the sync while this one waited
                from tmdbhelper.lib.addon.logger import kodi_log
                kodi_log(f'BridgeSync startup: waited {waited:.0f}s - Kodi was busy', 1)
            try:
                from tmdbhelper.lib.monitor.bridge_sync import make_bridge
                make_bridge(self.trakt_api).run(force=True)
            except Exception as exc:
                from tmdbhelper.lib.addon.logger import kodi_log
                kodi_log(f'BridgeSync startup error: {exc}', 2)

        SafeThread(target=_run).start()

    def _do_bridge_sync(self):
        """Periodic bridge sync — honours the 15-minute interval gate in BridgeSync.run()."""
        from tmdbhelper.lib.monitor.bridge_sync import bridge_enabled, run_due
        if not bridge_enabled(self.trakt_api) or not run_due():
            self._bridge_held_since = 0.0
            return
        if self._bridge_run_waits():
            return
        try:
            from tmdbhelper.lib.monitor.bridge_sync import make_bridge
            make_bridge(self.trakt_api).run(force=False)
        except Exception as exc:
            from tmdbhelper.lib.addon.logger import kodi_log
            kodi_log(f'BridgeSync poll error: {exc}', 2)

    def _bridge_run_waits(self):
        """True while a due run should wait because Kodi is busy; the loop in run() asks again every few seconds."""
        import time
        from tmdbhelper.lib.addon.logger import kodi_log
        from tmdbhelper.lib.monitor import bridge_hold
        reason = bridge_hold.hold_reason()
        if reason:
            if not self._bridge_held_since:
                self._bridge_held_since = time.monotonic()
                kodi_log(f'BridgeSync: due, waiting - {reason}', 1)
                return True
            if time.monotonic() - self._bridge_held_since < bridge_hold.MAX_DELAY:
                return True
            kodi_log(f'BridgeSync: waited {bridge_hold.MAX_DELAY // 60} min, running anyway - {reason}', 1)
        elif self._bridge_held_since:
            kodi_log('BridgeSync: Kodi is free again, running', 1)
        self._bridge_held_since = 0.0
        return False

    def run(self):
        import time
        from tmdbhelper.lib.monitor.bridge_trigger import BridgeTrigger
        self._on_startup()
        trigger = BridgeTrigger(self.trakt_api, self.update_monitor)
        next_poll = time.monotonic() + self._poll_time

        while not self.update_monitor.abortRequested() and not self.exit:
            self.update_monitor.waitForAbort(BRIDGE_TICK)   # short steps: the bridge reacts to a mark within seconds
            if self.update_monitor.abortRequested() or self.exit:
                break
            trigger.tick()
            if self._bridge_held_since:
                self._run_steps((self._do_bridge_sync,), 'held')
            if time.monotonic() >= next_poll:
                self._on_poll()
                next_poll = time.monotonic() + self._poll_time
