#!/usr/bin/python
# -*- coding: utf-8 -*-
import json
import time
import xbmcgui
import jurialmunkey.scache
from jurialmunkey.locker import MutexPropLock
from jurialmunkey.tmdate import set_timestamp
from tmdbhelper.lib.addon.logger import kodi_log
from tmdbhelper.lib.addon.plugin import get_setting
from tmdbhelper.lib.files.futils import FileUtils

CLEANUP_REGISTRY = 'TMDbHelper.SimpleCache.CleanupDue'  # Home window property: JSON {sc_name: [folder, filename]} of caches whose cleanup is due
OVERDUE_GRACE = 24 * jurialmunkey.scache.TIME_HOURS  # a cache this far past its interval is cleaned inline (the service is not doing it)
VACUUM_FREE_RATIO = 0.25  # compact the file only when more than this share of its pages is free


def _read_registry():
    try:
        data = json.loads(xbmcgui.Window(10000).getProperty(CLEANUP_REGISTRY) or '{}')
    except ValueError:
        return {}
    return data if isinstance(data, dict) else {}


def _write_registry(data):
    window = xbmcgui.Window(10000)
    if data:
        window.setProperty(CLEANUP_REGISTRY, json.dumps(data, separators=(',', ':')))
    else:
        window.clearProperty(CLEANUP_REGISTRY)


class SimpleCache(jurialmunkey.scache.SimpleCache):
    """ The shared module cleans a due cache INSIDE the constructor, i.e. inside whichever list build touches the cache first
    (on the Shield the first season list after a long video took 16.6 s, 11.5 s of it cache cleanup). Here a due cache is only
    written to a list (CLEANUP_REGISTRY); the service cleans it later when Kodi is idle (run_deferred_cleanups, called from
    monitor/cronjob.py). A cache more than OVERDUE_GRACE past due is still cleaned inline, so a missing service cannot let it grow. """

    _basefolder = get_setting('cache_location', 'str') or ''
    _fileutils = FileUtils()  # Import to use plugin addon_data folder not the module one
    _inline_cleanup = False

    def __init__(self, folder=None, filename=None):
        self._folder = folder or jurialmunkey.scache.DATABASE_NAME  # set first: the parent constructor calls check_cleanup()
        self._filename = filename or 'defaultcache.db'
        super().__init__(folder, filename)

    @staticmethod
    def kodi_log(msg, level=0):
        kodi_log(msg, level)

    def _last_cleanup(self):
        try:
            return int(self.get_window_property(f'{self._sc_name}.clean.lastexecuted') or 0)
        except ValueError:
            return 0

    def check_cleanup(self):
        if not self.get_window_property(f'{self._sc_name}.clean.lastexecuted'):
            return self._init_database()  # as the shared module: create the table, first cleanup due in 10 minutes
        due = self._last_cleanup() + self._auto_clean_interval
        cur_time = set_timestamp(0, True)
        if due >= cur_time:
            return
        if self._inline_cleanup or due + OVERDUE_GRACE < cur_time:
            return self._do_cleanup()
        self._register_due()

    def _register_due(self):
        registry = _read_registry()
        if self._sc_name in registry:
            return
        registry[self._sc_name] = [self._folder, self._filename]
        _write_registry(registry)
        self.kodi_log(f'CACHE: cleanup due, left for the service: {self._filename}', 2)

    def _do_cleanup(self, force=False):
        """ Same protocol as the shared module (lockfile, cleanbusy, lastexecuted) with a cheaper body: one DELETE, no per-row
        window calls (the memory cache is not used), VACUUM only when much of the file is free. cleanbusy is always cleared. """
        if self.exit_requested() or self.get_window_property(f'{self._sc_name}.cleanbusy'):
            return
        started = time.monotonic()
        self.kodi_log(f'CACHE: Running cleanup...\n{self._sc_name}', 1)
        self.set_window_property(f'{self._sc_name}.cleanbusy', 'busy')
        deleted, vacuumed = None, False
        try:
            with MutexPropLock(f'{self._db_file}.lockfile', kodi_log=self.kodi_log), self.session():
                cur_time = set_timestamp(0, True)
                if force:
                    deleted = self.execute_sql('DELETE FROM simplecache')
                else:
                    deleted = self.execute_sql('DELETE FROM simplecache WHERE expires < ?', (cur_time,))
                if deleted is not None:  # None = the DELETE failed (already logged): leave lastexecuted, it is retried
                    pages = self.fetch_one('PRAGMA page_count')
                    free = self.fetch_one('PRAGMA freelist_count')
                    if pages and free and pages[0] and free[0] / pages[0] > VACUUM_FREE_RATIO and not self.exit_requested():
                        self.vacuum()
                        vacuumed = True
                    self.set_window_property(f'{self._sc_name}.clean.lastexecuted', str(cur_time))
        except Exception as exc:
            self.kodi_log(f'CACHE: Cleanup failed - {exc!r}\n{self._sc_name}', 2)
        finally:
            self.del_window_property(f'{self._sc_name}.cleanbusy')  # the shared module left this set after an early return
        self.kodi_log(
            f'CACHE: Cleanup complete...\n{self._sc_name}\n'
            f'deleted={deleted} vacuum={vacuumed} took={int((time.monotonic() - started) * 1000)}ms', 1)


class _InlineCleanupCache(SimpleCache):
    _inline_cleanup = True  # used by the service: a due cache is cleaned in the constructor, on the service's own thread


def run_deferred_cleanups(abort=None, busy=None):
    """ Clean the caches listed in CLEANUP_REGISTRY, one at a time. Stops (keeping the rest listed) when abort() or busy() is true.
    An entry stays listed only while another thread is cleaning that cache; a failed attempt is listed again by the next list build. """
    for sc_name, spec in list(_read_registry().items()):
        if abort and abort():
            return
        if busy and busy():
            return
        try:
            folder, filename = spec
            cache = _InlineCleanupCache(folder=folder, filename=filename)
            if cache._last_cleanup() + cache._auto_clean_interval < set_timestamp(0, True) and cache.get_window_property(f'{cache._sc_name}.cleanbusy'):
                continue
        except Exception as exc:
            kodi_log(f'CACHE: deferred cleanup of {sc_name} failed - {exc!r}', 2)
        registry = _read_registry()
        if registry.pop(sc_name, None) is not None:
            _write_registry(registry)
