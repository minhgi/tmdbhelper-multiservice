import hashlib
import os
import threading
import time
import uuid
import xbmcvfs
from jurialmunkey.tmdate import get_timestamp, set_timestamp


_stale_guard = threading.Lock()


class _MutexLock():
    def __init__(self, lockfile, timeout=10, polling=0.02, kodi_log=None):
        """ ContextManager for mutex lock """
        self._timeout = timeout
        self._polling = polling
        self._lockfile = lockfile
        self._kodi_log = kodi_log
        self.lock_aquire()

    @property
    def monitor(self):
        try:
            return self._monitor
        except AttributeError:
            from xbmc import Monitor
            self._monitor = Monitor()
            return self._monitor

    @property
    def kodi_log(self):
        if self._kodi_log is None:
            from jurialmunkey.logger import Logger
            self._kodi_log = Logger('[script.module.jurialmunkey]\n').kodi_log
        return self._kodi_log

    @property
    def time_exp(self):
        try:
            return self._time_exp
        except AttributeError:
            self._time_exp = set_timestamp(self._timeout)
            return self._time_exp

    def lock_return(self):
        # Aquire lock if available
        if not self.lock_exists() and self.lock_create():
            return self._lockfile

        # Early exit: System abort
        if self.monitor.abortRequested():
            return -1

        # Early exit: Timed out while waiting
        if not get_timestamp(self.time_exp):
            self.kodi_log(f'{self._lockfile} Timeout!', 1)
            return -1

        return 1

    def lock_aquire(self):
        # Check if we can aquire lock and return to do function if we can
        self.lockstate = self.lock_return()
        if self.lockstate == self._lockfile:
            return

        # If we cant get lock then wait in loop until we can (or abort or timeout)
        delay = min(0.005, self._polling)
        while self.lockstate == 1:
            if self.monitor.waitForAbort(delay):
                self.lockstate = -1
                break
            delay = min(delay * 2, self._polling)
            self.lockstate = self.lock_return()

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_value, exc_traceback):
        self.lock_delete()


class MutexFileLock(_MutexLock):

    def lock_exists(self):
        with xbmcvfs.File(self._lockfile, 'r') as f:
            data = f.read()
        if data == '1':
            return self._lockfile

    def lock_create(self):
        with xbmcvfs.File(self._lockfile, 'w') as f:
            f.write('1')
        return self._lockfile

    def lock_delete(self):
        with xbmcvfs.File(self._lockfile, 'w') as f:
            f.write('0')


class MutexPropLock(_MutexLock):
    """ One holder at a time, across threads and add-on runs: the lock is a file in special://temp that only one caller can
    create. (Up to 1.0.2 it was a Home window property: checking it and setting it are two steps, and several got through.)
    The name is kept for the callers. The Kodi process id is part of the file name, so files left by an earlier Kodi never
    count; one older than STALE_AFTER (its owner was killed) is removed. """
    STALE_AFTER = 600

    @property
    def path(self):
        try:
            return self._path
        except AttributeError:
            folder = xbmcvfs.translatePath('special://temp/')
            name = hashlib.md5(self._lockfile.encode('utf-8', 'replace')).hexdigest()
            self._path = os.path.join(folder, f'jm_lock_{os.getpid()}_{name}')
            return self._path

    def lock_exists(self):
        return None  # lock_create both checks and takes: a separate check is what let several through

    def lock_create(self):
        token = uuid.uuid4().hex
        try:
            handle = os.open(self.path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
        except FileExistsError:
            self._remove_stale()
            return None
        except OSError as exc:
            folder = os.path.dirname(self.path)
            if isinstance(exc, PermissionError) and os.access(folder, os.W_OK):
                return None  # Windows: the last holder's file is still being removed
            self.kodi_log(f'{self._lockfile} lock file unavailable, carrying on without it: {exc!r}', 1)
            return self._lockfile  # a lock that cannot work must not stop the work
        try:
            os.write(handle, token.encode())
        except OSError:
            pass  # held all the same; lock_delete copes with an empty file
        finally:
            os.close(handle)
        self._token = token
        return self._lockfile

    def _remove_stale(self):
        with _stale_guard:
            try:
                if time.time() - os.stat(self.path).st_mtime > self.STALE_AFTER:
                    os.remove(self.path)
            except OSError:
                pass

    def lock_delete(self):
        token = getattr(self, '_token', None)
        if self.lockstate != self._lockfile or token is None:
            return  # timed out, or no file was made: nothing of ours to remove
        self._token = None
        for _ in range(100):  # Windows refuses to remove a file that a virus scanner has open for a moment
            try:
                with open(self.path, 'rb') as f:
                    if f.read() not in (token.encode(), b''):
                        return  # held past STALE_AFTER and taken over: not ours
                os.remove(self.path)
                return
            except FileNotFoundError:
                return
            except OSError:
                time.sleep(0.005)
        self.kodi_log(f'{self._lockfile} lock file could not be removed', 1)
