import time
import xbmc
from tmdbhelper.lib.addon.thread import SafeThread

MENU_POLL_TIME = 0.5  # seconds between looks at the page on screen
REDIRECT_TIME = 10  # seconds a redirect request stays valid, so it can never take over a later visit
PLUGIN_ROOT = 'plugin://plugin.video.themoviedb.helper/'
NO_REFRESH_MENUS = ('dir_search', 'dir_multisearch', 'dir_discover')  # prompt for input: never refreshed unasked


class MenuStaleMonitor(SafeThread):
    """Service thread (GitHub issue #13). Kodi may keep a menu page it was slow to build and show that saved
    copy again on Back without asking the add-on. Each menu page carries a stamp of the switches it was built under (addon/menustate.py); when the page
    on screen was built under other switches than the current ones (a service or main-menu row switched, a service signed in or out meanwhile), it is
    refreshed once. A page without a stamp (built before the update, or by another route) is left alone. This is its own thread, not part of the
    poller: the poller sits in a 30 s holding loop for a skin that does not use the service monitor. """

    def __init__(self, parent):
        SafeThread.__init__(self)
        self.exit = False
        self.monitor = parent.update_monitor
        self._last = None  # (path, stamp, current) already refreshed: asked at most once, so a page that keeps its stamp can never loop
        self._seen_path = None  # 7.5.151: the page whose WatchStamp was last looked at (a page is looked at once, when it arrives on screen)

    @property
    def _should_stop(self):
        return self.exit or self.monitor.abortRequested()

    def _redirect(self):
        """A page of a switched-off service asked to be replaced by the main menu (items/container.py): do it once that page is on screen and settled."""
        from jurialmunkey.window import get_property
        from tmdbhelper.lib.addon.menustate import MENU_REDIRECT_PROPERTY
        asked = get_property(MENU_REDIRECT_PROPERTY)
        if not asked:
            return
        when, _, path = asked.partition('|')
        if time.time() - float(when) > REDIRECT_TIME:
            get_property(MENU_REDIRECT_PROPERTY, clear_property=True)
            return
        if xbmc.getCondVisibility('Container.IsUpdating | Window.IsActive(busydialog) | Window.IsActive(busydialognocancel)'):
            return
        if not xbmc.getCondVisibility('Window.IsMedia') or xbmc.getInfoLabel('Container.FolderPath') != path:
            return
        get_property(MENU_REDIRECT_PROPERTY, clear_property=True)
        xbmc.executebuiltin(f'Container.Update({PLUGIN_ROOT},replace)')

    def _tick(self):
        from tmdbhelper.lib.addon.menustate import get_menu_state_key, MENU_STATE_PROPERTY
        if not xbmc.getCondVisibility('Window.IsMedia') or xbmc.getCondVisibility('Container.IsUpdating'):
            return
        path = xbmc.getInfoLabel('Container.FolderPath')
        if not path.startswith(PLUGIN_ROOT) or any(f'info={i}' in path for i in NO_REFRESH_MENUS):
            return
        stamp = xbmc.getInfoLabel(f'Container.Property({MENU_STATE_PROPERTY})')
        if not stamp:
            return
        current = get_menu_state_key()
        if stamp == current:
            return
        mark = (path, stamp, current)
        if mark == self._last:
            return
        if xbmc.getInfoLabel('Container.FolderPath') != path:  # the user moved on while this was checked
            return
        self._last = mark
        from tmdbhelper.lib.addon.logger import kodi_log
        kodi_log(f'MenuStaleMonitor: {path} was built under other menu switches than the current ones, refreshing it', 2)
        xbmc.executebuiltin('Container.Refresh')

    def _tick_watched(self):
        """ 7.5.151 (GitHub issues #15 / #22): a TV show / season list that Kodi kept for Back is refreshed once when the watch data changed
        after it was built. Looked at only when a page ARRIVES on screen: a page that stays (the Container.Refresh after a stop) is never refreshed twice. """
        if not xbmc.getCondVisibility('Window.IsMedia') or xbmc.getCondVisibility('Container.IsUpdating | Window.IsActive(busydialog) | Window.IsActive(busydialognocancel)'):
            return
        path = xbmc.getInfoLabel('Container.FolderPath')
        if path == self._seen_path:
            return
        self._seen_path = path  # set before the refresh: the refreshed page (same path) is not looked at again, so it can never loop
        if not path.startswith(PLUGIN_ROOT):
            return
        from tmdbhelper.lib.items.widget_cache import WATCH_STAMP_PROPERTY, watch_changed_since
        stamp = xbmc.getInfoLabel(f'Container.Property({WATCH_STAMP_PROPERTY})')
        if not stamp or not watch_changed_since(stamp):
            return
        from tmdbhelper.lib.addon.logger import kodi_log
        kodi_log(f'WatchStamp: {path} was built before the last watch data change, refreshing it', 2)
        xbmc.executebuiltin('Container.Refresh')

    def run(self):
        from tmdbhelper.lib.addon.logger import kodi_log
        while not self._should_stop:
            try:
                self._redirect()
                self._tick()
                self._tick_watched()
            except Exception as exc:
                kodi_log(f'MenuStaleMonitor error: {exc}', 1)
            self.monitor.waitForAbort(MENU_POLL_TIME)
