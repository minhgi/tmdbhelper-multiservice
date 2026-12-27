from tmdbhelper.lib.addon.plugin import get_setting
from jurialmunkey.window import get_property, wait_for_property
from tmdbhelper.lib.monitor.listitemtools import ListItemMonitorFunctions
from tmdbhelper.lib.monitor.cronjob import CronJobMonitor
from tmdbhelper.lib.monitor.widget_warmer import WidgetWarmer
from tmdbhelper.lib.monitor.player import PlayerMonitor
from tmdbhelper.lib.monitor.update import UpdateMonitor
from tmdbhelper.lib.monitor.imgmon import ImagesMonitor
from tmdbhelper.lib.monitor.menurefresh import MenuStaleMonitor
from tmdbhelper.lib.monitor.poller import Poller, POLL_MIN_INCREMENT, POLL_MID_INCREMENT
from tmdbhelper.lib.addon.thread import SafeThread, preload_requests
from threading import Lock


class ServiceMonitor(Poller):
    def __init__(self):
        self.exit = False
        self.listitem = None

    def run(self):
        from tmdbhelper.lib.script.method.maintenance import sync_reuselanguageinvoker
        sync_reuselanguageinvoker()

        self.mutex_lock = Lock()

        preload_requests()  # before the threads below start: their first requests must not import it at the same moment
        from tmdbhelper.lib.files.scache import preload_at_start  # here, not in the thread: two threads importing at once can deadlock

        self.update_monitor = UpdateMonitor()
        self.player_monitor = PlayerMonitor()
        self.update_monitor.player_monitor = self.player_monitor

        self.cron_job = CronJobMonitor(self, update_hour=get_setting('library_autoupdate_hour', 'int'))
        self.cron_job.setName('Cron Thread')
        self.cron_job.start()

        self.widget_warmer = WidgetWarmer(self)
        self.widget_warmer.setName('Widget Warmer Thread')
        self.widget_warmer.start()

        self.images_monitor = ImagesMonitor(self)
        self.images_monitor.setName('Image Thread')
        self.images_monitor.start()

        self.menu_monitor = MenuStaleMonitor(self)
        self.menu_monitor.setName('Menu Thread')
        self.menu_monitor.start()
        if not get_property('CachePreloaded'):  # not again when only this service restarts
            get_property('CachePreloaded', 'True')
            SafeThread(target=preload_at_start, args=(self.update_monitor,)).start()

        self.listitem_funcs = ListItemMonitorFunctions(self)

        get_property('ServiceStarted', 'True')
        get_property('SyncServices', 'True')  # Tells skins the sync_services script action exists

        self.poller()

    def _on_listitem(self):
        self.listitem_funcs.on_listitem()
        self._on_idle(POLL_MIN_INCREMENT)

    def _on_scroll(self):
        self.listitem_funcs.on_scroll()
        self._on_idle(POLL_MIN_INCREMENT)

    def _on_player(self):
        if self.player_monitor.isPlayingVideo():
            self.player_monitor.update_time()
            self.player_monitor.update_artwork()

    def _on_player_elsewhere(self):
        """ 7.5.26: a video plays while another window is on top (a video started from a calendar window plays behind it): measure the playing
        time anyway. Without it the scrobblers never learn how far the video got, and every pause / stop post is skipped as "no playing time
        measured yet", so no service records progress or a resume point. """
        self._playing_elsewhere = bool(self.player_monitor.isPlayingVideo())
        if self._playing_elsewhere:
            self.player_monitor.update_time()

    def _on_context(self):
        self.listitem_funcs.on_context_listitem()
        self._on_idle(POLL_MID_INCREMENT)

    def _on_clear(self):
        """
        IF we've got properties to clear lets clear them and then jump back in the loop
        Otherwise we should sit for a second so we aren't constantly polling
        """
        if self.listitem_funcs.properties or self.listitem_funcs.index_properties:
            return self.listitem_funcs.clear_properties()
        self._on_idle(POLL_MID_INCREMENT)

    def _on_exit(self):
        self.player_monitor._rate('close')
        self.cron_job.exit = True
        self.widget_warmer.exit = True
        self.images_monitor.exit = True
        self.menu_monitor.exit = True
        if not self.update_monitor.abortRequested():
            get_property('ServiceStarted', clear_property=True)
            get_property('SyncServices', clear_property=True)
            get_property('ServiceStop', clear_property=True)


def restart_service_monitor():
    if get_property('ServiceStarted') == 'True':
        wait_for_property('ServiceStop', value='True', set_property=True)  # Stop service
    wait_for_property('ServiceStop', value=None)  # Wait until Service clears property
    SafeThread(target=ServiceMonitor().run).start()
