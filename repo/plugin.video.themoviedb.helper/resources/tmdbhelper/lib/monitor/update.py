import xbmc

# Settings that change the artwork or labels a built widget holds (GitHub issue #9). Widget caches are keyed by them
# (items/widget_cache.py), but a skin only asks for its widgets again when told to, so a change has to nudge the skins.
# The service switches and the watched / resume indicator switches of the three watch services (GitHub issue #13 item 5)
# are NOT in the cache key: a widget built before a service was switched kept its marks (and the skin its rows) until
# Rebuild Database, and a restart served the same cache again (it is reused for 6 h). Listing them here makes a change
# invalidate the widget caches once, so the next build follows the new setting.
from tmdbhelper.lib.items.context import CONTEXT_MENU_SWITCHES

WIDGET_SETTINGS = (
    'fanarttv_enfallback', 'fanarttv_secondpref', 'fanarttv_lookup', 'widget_fanarttv_lookup', 'widgets_nextpage',
    'service_fanarttv_lookup', 'tvdb_artwork', 'force_english_plot_fallback',
    'service_trakt', 'service_mdblist', 'service_simkl',
    'trakt_watchedindicators', 'mdblist_watchedindicators', 'simkl_watchedindicators',
    'trakt_playprogress', 'mdblist_playprogress', 'simkl_playprogress',
    'service_wetrakr', 'wetrakr_watchedindicators', 'wetrakr_playprogress') + CONTEXT_MENU_SWITCHES  # saved widgets and search lists hold the built context menu


PLUGIN_ROOT = 'plugin://plugin.video.themoviedb.helper/'
NO_REFRESH_MENUS = ('dir_search', 'dir_multisearch', 'dir_discover')  # routed outside ListBaseDir (addon/consts.py ROUTE_NOID)


def get_widget_settings_state():
    from tmdbhelper.lib.addon.plugin import get_setting, get_language, get_artwork_quality_key, get_mpaa_prefix
    # the artwork quality is not a bool (0-3, plus the poster/fanart overrides): its own element, because bool() would not tell 1, 2 and 3 apart.
    # The default level alone (an int) while the overrides add nothing, else 'default.poster.fanart': what the widget caches are keyed by
    return (get_language(),) + tuple(bool(get_setting(i)) for i in WIDGET_SETTINGS) + (get_artwork_quality_key(), get_mpaa_prefix())  # the MPAA prefix is text too (GitHub #19)


class UpdateMonitor(xbmc.Monitor):
    """
    Monitors updating Kodi library
    """

    def __init__(self):
        super().__init__()
        self._widget_settings_state = self._trakt_on = self._menu_state = None
        try:
            from tmdbhelper.lib.addon.plugin import fresh_settings
            with fresh_settings():  # the baseline must not be taken from a settings file that is being written
                try:
                    self._widget_settings_state = get_widget_settings_state()
                except Exception:
                    self._widget_settings_state = None
                try:
                    from tmdbhelper.lib.addon.plugin import get_setting
                    self._trakt_on = bool(get_setting('service_trakt'))
                except Exception:
                    self._trakt_on = None
                try:
                    self._menu_state = self._get_menu_state()
                except Exception:
                    self._menu_state = None
        except Exception as exc:
            from tmdbhelper.lib.addon.logger import kodi_log
            kodi_log(f'UpdateMonitor: settings could not be read at start: {exc}', 1)

    @staticmethod
    def _get_menu_state():
        from tmdbhelper.lib.addon.menustate import get_menu_state_key  # the menu switches and whether each service is signed in (addon/menustate.py)
        return get_menu_state_key()

    def _refresh_menu_if_shown(self):
        """A menu row was switched on or off while one of the add-on's menus is on screen (GitHub issue #13): the list stayed as
        it was built (the Settings row opens the dialog over it), so the new switch showed only after leaving the page. Refresh it."""
        try:
            state = self._get_menu_state()
            if state == self._menu_state:
                return
            self._menu_state = state
            path = xbmc.getInfoLabel('Container.FolderPath')
            if not path.startswith(PLUGIN_ROOT):
                return
            rest = path[len(PLUGIN_ROOT):]
            if 'info=' in rest and 'info=dir_' not in rest:
                return  # a list, not a menu (widgets are handled by reload_widgets)
            if any(f'info={i}' in rest for i in NO_REFRESH_MENUS):
                return  # the search / discover pages are not built from these switches and are not run again unasked
            from tmdbhelper.lib.addon.logger import kodi_log
            kodi_log(f'UpdateMonitor: menu switches changed while {path} is shown, refreshing it', 2)
            xbmc.executebuiltin('Container.Refresh')
        except Exception as exc:
            from tmdbhelper.lib.addon.logger import kodi_log
            kodi_log(f'UpdateMonitor: menu refresh failed: {exc}', 1)

    @staticmethod
    def run_library_tagger():
        from tmdbhelper.lib.addon.thread import SafeThread
        from tmdbhelper.lib.update.tagger import LibraryTagger
        SafeThread(target=LibraryTagger).start()

    @staticmethod
    def _drop_episode_lists():
        from tmdbhelper.lib.items.widget_cache import drop_eplists, stop_window_open
        drop_eplists(keep_seasons=stop_window_open())  # a note of Kodi's own database during a stop must not end the Back hit of the season list

    @staticmethod
    def _not_a_library_item(data):
        from json import loads as json_loads
        try:
            info = json_loads(data)
            number = (info.get('item') or info).get('id')
            return isinstance(number, int) and number < 1
        except Exception:
            return False

    @staticmethod
    def _is_movie_note(data):
        """A library note about a movie, music video or movie set: no season, episode or search list shows anything of it."""
        from json import loads as json_loads
        try:
            info = json_loads(data)
            return (info.get('item') or info).get('type') in ('movie', 'musicvideo', 'set')
        except Exception:
            return False

    player_monitor = None  # set by the service: takes Seren's scrobble results for the one scrobble notice

    def onNotification(self, sender, method, data):
        if method == 'Player.OnStop' and self.player_monitor:  # onPlayBackEnded comes only after the next playlist item was resolved
            self.player_monitor._rate('stopped', '"end":true' in data.replace(' ', ''))
        if method == 'Other.scrobble_result' and sender == 'plugin.video.seren':
            if self.player_monitor:
                from json import loads as json_loads
                try:
                    self.player_monitor.notice_from_player(json_loads(data))
                except ValueError:
                    pass
            return
        # 7.5.163: a scan or clean starting / finishing changes nothing by itself (every added or removed item has its own OnUpdate / OnRemove), and
        # skins and widget add-ons run an empty scan just to refresh widgets: that threw every saved list away
        if method in ('VideoLibrary.OnScanStarted', 'VideoLibrary.OnScanFinished', 'VideoLibrary.OnCleanStarted', 'VideoLibrary.OnCleanFinished'):
            return
        if method == 'VideoLibrary.OnUpdate' and self._not_a_library_item(data):
            return  # 7.5.165: id -1, an add-on video Kodi noted: not in the library, and Kodi draws its own mark when a list is shown
        if method in ('VideoLibrary.OnUpdate', 'VideoLibrary.OnRemove') and self._is_movie_note(data):
            return  # 7.5.175: a movie added, changed or removed in the library threw every saved episode list away
        if method.startswith('VideoLibrary.'):  # a watched mark or resume point changed in Kodi's own database
            self._drop_episode_lists()

    def onScanFinished(self, library):
        if library == 'video':
            self.run_library_tagger()

    def _authorize_trakt(self):
        """What the startup job (monitor/cronjob.py _do_trakt_authorization) does, for a Trakt switch turned on while Kodi runs."""
        from jurialmunkey.parser import boolean
        from jurialmunkey.window import get_property
        from tmdbhelper.lib.api.trakt.api import TraktAPI
        TraktAPI().authorize(confirmation=True)
        self.waitForAbort(1)
        if not boolean(get_property('TraktIsAuth')):
            return
        from tmdbhelper.lib.script.method.trakt import get_stats
        get_stats()

    def _check_trakt_switch(self):
        """The Trakt switch was turned on or off while Kodi was running (GitHub issue #13 item 5).
        On: the authorization that sets TraktIsAuth only ran at startup and only with the switch on, so Trakt scrobbling and
        syncing stayed idle until Kodi was restarted; run it now, once per switch-on, off the monitor thread.
        Off: the Trakt scrobbler checks TraktIsAuth and trakt_scrobbling but not the switch, so Trakt kept receiving plays
        until a restart; clear the property so it stops at once."""
        try:
            from tmdbhelper.lib.addon.plugin import get_setting
            on = bool(get_setting('service_trakt'))
            was, self._trakt_on = self._trakt_on, on
            if on and was is False:
                from tmdbhelper.lib.addon.logger import kodi_log
                from tmdbhelper.lib.addon.thread import SafeThread
                kodi_log('UpdateMonitor: Trakt switched on, authorizing it now (no restart needed)', 2)
                SafeThread(target=self._authorize_trakt).start()
            elif was and not on:
                from jurialmunkey.window import get_property
                from tmdbhelper.lib.addon.logger import kodi_log
                get_property('TraktIsAuth', clear_property=True)
                kodi_log('UpdateMonitor: Trakt switched off, scrobbling and syncing to Trakt stop now (no restart needed)', 2)
        except Exception as exc:
            from tmdbhelper.lib.addon.logger import kodi_log
            kodi_log(f'UpdateMonitor: Trakt switch check failed: {exc}', 1)

    def onSettingsChanged(self):
        """Language, artwork or watch-service setting changed: make the skins ask for their widgets again.
        Compared with the last state because the add-on also writes its own settings (tokens, flags) and each write comes here."""
        from tmdbhelper.lib.addon.plugin import fresh_settings
        with fresh_settings() as whole:  # the service's own Addon object is being reloaded while settings are saved (GitHub issue #19)
            if whole:  # else the file is still being written: the save that finishes it sends the next notice
                self._react_to_settings()

    def _react_to_settings(self):
        self._check_trakt_switch()
        self._refresh_menu_if_shown()
        try:
            state = get_widget_settings_state()
            if state == self._widget_settings_state:
                return
            old, self._widget_settings_state = self._widget_settings_state, state
            from tmdbhelper.lib.addon.logger import kodi_log
            kodi_log(f'UpdateMonitor: widget settings changed {old} -> {state}, reloading widgets', 2)  # logged so a hook that never fires is visible
            from tmdbhelper.lib.script.method.kodi_utils import reload_widgets
            reload_widgets(bridge=False, keep_lists=True)  # hard for widgets, no Cross-Service Sync; saved lists are named by the settings (7.5.165)
        except Exception as exc:
            from tmdbhelper.lib.addon.logger import kodi_log
            kodi_log(f'UpdateMonitor: settings change check failed: {exc}', 1)
