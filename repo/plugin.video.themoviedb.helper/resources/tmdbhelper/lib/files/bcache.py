import threading
from contextlib import contextmanager
from tmdbhelper.lib.addon.logger import kodi_traceback
from tmdbhelper.lib.addon.tmdate import set_timestamp
from tmdbhelper.lib.files.scache import SimpleCache
import jurialmunkey.bcache
from jurialmunkey.futils import get_filecache_name

use_simple_cache = jurialmunkey.bcache.use_simple_cache


class BasicCache(jurialmunkey.bcache.BasicCache):
    _queue_limit = 250
    _simplecache = SimpleCache

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._mode = threading.local()  # per thread: allow_old / keep_on_failure

    def preload(self, names):
        """ Read many items in one query before they are asked for. Returns the names that are stored nowhere. """
        try:
            keys = [get_filecache_name(name or '') for name in names]
            missing = set(self.ret_cache().preload(keys))
            return [name for name, key in zip(names, keys) if key in missing]
        except Exception as exc:  # a speed-up must never break a list
            kodi_traceback(exc, 'lib.addon.cache preload')
            return []

    def drop_preloaded(self):
        if self._cache:
            self._cache.drop_preloaded()

    @contextmanager
    def allow_old(self, seconds):
        """ Inside: an item that ran out less than `seconds` ago is returned too, and the yielded dict says so ('used') """
        state = {'max': seconds, 'used': False}
        self._mode.old = state
        try:
            yield state
        finally:
            self._mode.old = None

    def get_cache(self, cache_name, cache_only=False):
        result = super().get_cache(cache_name, cache_only=cache_only)
        state = getattr(self._mode, 'old', None)
        if result or cache_only or not state:
            return result
        try:
            result = self.ret_cache().get(get_filecache_name(cache_name or ''), cur_time=set_timestamp(0, True) - state['max'], fresh=True)
        except Exception as exc:
            kodi_traceback(exc, 'lib.addon.cache get_cache old')
            return
        if result:
            state['used'] = True
        return result

    @contextmanager
    def keep_on_failure(self):
        """ Inside: an empty result is not saved, so a failed request leaves the stored copy as it was """
        self._mode.keep = True
        try:
            yield
        finally:
            self._mode.keep = False

    def set_cache(self, my_object, cache_name, *args, **kwargs):
        if not my_object and getattr(self._mode, 'keep', False):
            return my_object
        return super().set_cache(my_object, cache_name, *args, **kwargs)

    def get_cache_fresh(self, cache_name):
        """ Read past the memory cache: for an item that is about to be changed and written back """
        try:
            return self.ret_cache().get(get_filecache_name(cache_name or ''), fresh=True)
        except Exception as exc:
            kodi_traceback(exc, 'lib.addon.cache get_cache_fresh')

    @staticmethod
    def kodi_traceback(exc, log_msg):
        kodi_traceback(exc, log_msg)


class BasicCacheService(BasicCache):
    _queue_limit = 20
