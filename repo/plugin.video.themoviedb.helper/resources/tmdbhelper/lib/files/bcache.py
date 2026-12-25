from tmdbhelper.lib.addon.logger import kodi_traceback
from tmdbhelper.lib.files.scache import SimpleCache
import jurialmunkey.bcache
from jurialmunkey.futils import get_filecache_name

use_simple_cache = jurialmunkey.bcache.use_simple_cache


class BasicCache(jurialmunkey.bcache.BasicCache):
    _queue_limit = 250
    _simplecache = SimpleCache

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
