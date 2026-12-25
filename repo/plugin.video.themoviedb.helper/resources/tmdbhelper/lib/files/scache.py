#!/usr/bin/python
# -*- coding: utf-8 -*-
""" TMDb Helper's cache: the jurialmunkey module's FastCache (memory cache, background saving, size limit, repair) with this
add-on's folder, file lists and the protection of hand-picked artwork. """
import jurialmunkey.fastcache
from jurialmunkey.fastcache import flush, hold, _unpack  # noqa: F401  flush and hold are used through this file
from tmdbhelper.lib.addon.logger import kodi_log
from tmdbhelper.lib.addon.plugin import get_setting
from tmdbhelper.lib.files.futils import FileUtils

CLEANUP_REGISTRY = 'TMDbHelper.SimpleCache.CleanupDue'  # Home window property: JSON {sc_name: [folder, filename]} of caches whose cleanup is due
USER_DATA = ('search_history.db', 'ItemBuilder.db')  # hold the user's own data (searches, hand-picked art): never saved late
TRIM_FILES = (  # only these may lose rows to the unused / size rules; everything in them can be downloaded again
    'TMDb.db', 'ItemBuilder.db', 'FanartTV.db', 'TVDb.db', 'OMDb.db', 'MDbList.v2.db', 'TraktAPI.db', 'TMDbID.db',
    'TMDbNextAired_v2.db', 'TMDbListAiringNext.db', 'TMDbMultiSearch.db', 'TMDbGenres.db', 'QuickService.db')


class SimpleCache(jurialmunkey.fastcache.FastCache):
    """ A due cache is not cleaned inside a list build (on the Shield that made one season list take 16.6 s): it is left for the
    service (run_deferred_cleanups, called from monitor/cronjob.py). """

    _basefolder = get_setting('cache_location', 'str') or ''
    _fileutils = FileUtils()  # Import to use plugin addon_data folder not the module one
    _mem_prefix = 'TMDbHelper.SCMem'
    _cleanup_registry = CLEANUP_REGISTRY
    _no_memory = ('search_history.db', 'QuickService.db')
    _at_once = USER_DATA
    _salvage_files = USER_DATA  # a damaged file of these keeps every row that can still be read
    _trim_files = TRIM_FILES
    _keep_expired = {'TMDb.db': 2 * 86400}  # public lists may be shown this long after their end while a new copy is fetched

    def _protect_row(self, blob):
        return self._filename == 'ItemBuilder.db' and self._hand_picked(blob)

    @staticmethod
    def _hand_picked(blob):
        try:
            value = _unpack(blob)
            if value is None:
                return True  # unreadable: keep it
            return bool(isinstance(value, dict) and any(((value.get('artwork') or {}).get('manual') or {}).values()))
        except Exception:
            return True  # cannot tell: keep it

    @staticmethod
    def kodi_log(msg, level=0):
        kodi_log(msg, level)


class _InlineCleanupCache(SimpleCache):
    _inline_cleanup = True  # used by the service: a due cache is cleaned in the constructor, on the service's own thread


def run_deferred_cleanups(abort=None, busy=None):
    jurialmunkey.fastcache.run_deferred_cleanups(_InlineCleanupCache, abort=abort, busy=busy)
