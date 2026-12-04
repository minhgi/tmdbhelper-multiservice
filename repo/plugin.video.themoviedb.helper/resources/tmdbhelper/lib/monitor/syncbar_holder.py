import time
from xbmcgui import DialogProgressBG
from tmdbhelper.lib.addon import syncbar
from tmdbhelper.lib.addon.dialog import DialogProgressSyncBG
from tmdbhelper.lib.addon.logger import kodi_log
from tmdbhelper.lib.addon.thread import SafeThread


class SimklBarHolder(SafeThread):
    """Service thread (7.5.119): keeps a Simkl sync bar on screen long enough for Kodi to draw it among other services' bars.
    See addon/syncbar.py. A Simkl sync with no other bar around it gets no held bar. """

    def __init__(self, parent):
        SafeThread.__init__(self)
        self.exit = False
        self.monitor = parent.update_monitor
        self._bar = None
        self._shown = None

    @property
    def _should_stop(self):
        return self.exit or self.monitor.abortRequested()

    def _close(self):
        if self._bar is None:
            return
        try:
            self._bar.close()
        except RuntimeError:
            pass
        self._bar = None
        self._shown = None

    def _drop(self, record):
        self._close()
        if syncbar.read_simkl() == record:  # a newer sync noted meanwhile is kept
            syncbar.clear_simkl()

    def _tick(self):
        record = syncbar.read_simkl()
        if record is None:
            return self._close()
        start, end, heading = record
        now = time.time()
        if not end and now - start > syncbar.SIMKL_MAX:
            return self._drop(record)
        if self._bar is None:
            if not end:  # the sync's own bar is still up: no second one beside it
                return
            if now > end + syncbar.LINGER:
                return self._drop(record)
            if syncbar.other_until() < start - syncbar.NEAR:  # no other bar (yet)
                if now > end + syncbar.NEAR:
                    self._drop(record)
                return
        if end and now >= max(start + syncbar.LINGER, end + syncbar.AFTER_END):
            return self._drop(record)
        if not DialogProgressSyncBG().dialog_progress_bg_enabled:  # setting switched off, or a video is playing
            return self._drop(record)
        if self._bar is None:
            self._bar = DialogProgressBG()
            self._bar.create(heading)
        shown = (heading, 'Done' if end else 'Refreshing Data')
        if shown != self._shown:
            self._bar.update(100 if end else 20, heading=shown[0], message=shown[1])
            self._shown = shown

    def run(self):
        while not self._should_stop and not self.monitor.waitForAbort(0.25):
            try:
                self._tick()
            except Exception as exc:
                kodi_log(f'SimklBarHolder error: {type(exc).__name__}: {exc}', 1)
        self._close()
