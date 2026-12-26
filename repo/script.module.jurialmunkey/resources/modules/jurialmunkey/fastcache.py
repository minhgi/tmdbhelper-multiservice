#!/usr/bin/python
# -*- coding: utf-8 -*-
""" FastCache: SimpleCache with a memory cache, saving in the background, a size limit that follows use and repair of damaged files.

Opt-in: an add-on subclasses FastCache and sets the class attributes it needs; SimpleCache itself is unchanged. Wrap a list build in
hold() to keep one connection per file, and call flush() when a run of the add-on ends. """
import atexit
import base64
import json
import marshal
import os
import sqlite3
import threading
import time
import zlib
from collections import Counter
from contextlib import closing, contextmanager
import xbmcgui
import jurialmunkey.scache
from jurialmunkey.locker import MutexPropLock
from jurialmunkey.tmdate import set_timestamp

OVERDUE_GRACE = 24 * jurialmunkey.scache.TIME_HOURS  # a cache this far past its interval is cleaned inline (the service is not doing it)
VACUUM_FREE_RATIO = 0.25  # compact the file only when more than this share of its pages is free

MEM_SLOTS = 512  # a new item simply takes the slot of an older one, so memory use has a fixed bound
MEM_MAX = 32000  # characters: larger items stay in the database only
MEM_LIFE = 1800  # seconds an item may be answered from memory
UNUSED_DAYS = 30
CLOCK_FLOOR = 1798070400  # 2026-12-24: an earlier clock is not set yet, so nothing is judged by age
SIZE_MIN = 20 * 1024 * 1024
SIZE_MAX = 200 * 1024 * 1024
MAX_HELD = 4  # held connections per interpreter (a Shield crashed on too many open files)
PENDING_MAX = 4 * 1024 * 1024
FLUSH_BUDGET = 3.0  # seconds, all of it, when a run ends
RAW_MAX = 16000  # characters: rows up to this go into memory as plain text (no unzip when read back)
KEYS_MAX = 20000
AHEAD_LIFE = 30  # seconds a row read ahead by preload() may answer

_lock = threading.Lock()  # guards the four names below; no Window call is made while it is held
_drain_lock = threading.RLock()
_pending = {}  # {db_file: {id: (expires, packed data, generation)}}
_touched = {}  # {db_file: {id: day}}
_caches = {}  # {db_file: cache object that can write it}
_saver = None
_wake = threading.Event()
_deadline = [0.0]  # monotonic time by which a flush must be done, 0 = none
_local = threading.local()
_held = 0


def _log(msg, level):
    (list(_caches.values()) or [FastCache])[0].kodi_log(msg, level)


def _today():
    return int(time.time() // 86400)


class _IntKeys(dict):
    """ '12' -> 12, any other key as it is (what jurialmunkey.futils.json_loads does), worked out once per key text """

    def __missing__(self, key):
        try:
            value = int(key)
        except ValueError:
            value = key
        if len(self) < KEYS_MAX:
            self[key] = value
        return value


_int_keys = _IntKeys()


def _pairs(pairs):
    return {_int_keys[key]: value for key, value in pairs}


_decoder = json.JSONDecoder(object_pairs_hook=_pairs)


def _decode(text):  # None when it is not JSON
    try:
        return _decoder.decode(text)
    except json.JSONDecodeError:
        return


def _text(blob):
    return str(zlib.decompress(blob), 'utf-8')


def _unpack(blob):
    return _decode(_text(blob))


def _same_body(head, body, blob):
    """ Does a memory slot hold what was just written? """
    if len(head) > 4:
        return body == _text(blob)
    return body == base64.b64encode(blob).decode('ascii')


def _time_left(default=1.0):
    if not _deadline[0]:
        return default
    return max(0.05, min(default, _deadline[0] - time.monotonic()))


@contextmanager
def hold():
    """ While this is open, the current thread keeps one connection per cache file instead of one per statement; all are closed
    on the way out. Used around a list build, never in the service's long-lived threads. """
    global _held
    depth = getattr(_local, 'depth', 0)
    if not depth:
        _local.held = []
    _local.depth = depth + 1
    try:
        yield
    finally:
        _local.depth = depth
        if not depth:
            for db_file in _local.held:
                connection = jurialmunkey.scache.SimpleCache._thread_connections.connections.pop(db_file, None)
                with _lock:
                    _held -= 1
                if connection is not None:
                    connection.close()
            _local.held = []


def _start_saver():
    global _saver
    with _lock:
        if _saver is not None:
            return True
        _saver = threading.Thread(target=_save_loop, name='jurialmunkey-cache-save')  # not a daemon: the run waits for it
        try:
            _saver.start()
        except RuntimeError:
            _saver = None
            return False
    return True


def _save_loop():
    global _saver
    try:
        while True:
            _wake.wait(0.05)  # a moment to gather the rows of one list into one transaction
            _drain()
            with _lock:
                if not any(_pending.values()):
                    _saver = None
                    return
    except Exception as exc:
        _log(f'CACHE: background save failed - {exc!r}', 2)
        with _lock:
            _saver = None


def _drain():
    """ Write everything pending. A row leaves the list only after its write finished (or was given up, and logged). """
    if not _drain_lock.acquire(timeout=_time_left(FLUSH_BUDGET)):
        return
    try:
        with _lock:
            batch = [(db_file, dict(rows)) for db_file, rows in _pending.items() if rows]
        for db_file, rows in batch:
            try:
                _caches[db_file]._write_rows(rows)
            except Exception as exc:
                _caches[db_file].kodi_log(f'CACHE: {len(rows)} row(s) not saved - {exc!r}\n{db_file}', 1)
            with _lock:
                current = _pending.get(db_file, {})
                for key, row in rows.items():
                    if current.get(key) is row:
                        del current[key]
    finally:
        _drain_lock.release()


def flush(budget=FLUSH_BUDGET):
    """ Called when a run of the add-on ends: save what is pending and note which items were used, within one time budget. """
    with _lock:
        if _saver is None and not any(_pending.values()) and not any(_touched.values()):
            return
    _deadline[0] = time.monotonic() + budget
    try:
        _wake.set()
        saver = _saver
        if saver is not None and saver is not threading.current_thread():
            saver.join(_time_left(budget))
        _drain()
        with _lock:
            touched = [(db_file, _touched.pop(db_file)) for db_file in list(_touched)]
        for db_file, rows in touched:
            _caches[db_file]._write_touched(rows)
    except Exception as exc:
        _log(f'CACHE: flush failed - {exc!r}', 1)
    finally:
        _wake.clear()
        _deadline[0] = 0.0


atexit.register(flush)


def _read_registry(name):
    try:
        data = json.loads(xbmcgui.Window(10000).getProperty(name) or '{}')
    except ValueError:
        return {}
    return data if isinstance(data, dict) else {}


def _write_registry(name, data):
    window = xbmcgui.Window(10000)
    if data:
        window.setProperty(name, json.dumps(data, separators=(',', ':')))
    else:
        window.clearProperty(name)


class FastCache(jurialmunkey.scache.SimpleCache):
    """ SimpleCache cleans a due cache INSIDE the constructor, i.e. inside whichever list build touches the cache first
    (on the Shield the first season list after a long video took 16.6 s, 11.5 s of it cache cleanup). Here a due cache is only
    written to a list (_cleanup_registry); the add-on's service cleans it later when Kodi is idle (run_deferred_cleanups). A cache more than OVERDUE_GRACE past due is still cleaned inline, so a missing service cannot let it grow. """

    _mem_prefix = 'jurialmunkey.FastCache'  # start of the Home window property names of the memory cache
    _cleanup_registry = None  # Home window property listing due caches for a service to clean; None = clean at once
    _no_memory = ()  # file names that are never answered from memory
    _at_once = ()  # file names holding the user's own data: saved at once, never in the background
    _salvage_files = ()  # file names whose readable rows are kept when the file is damaged
    _trim_files = ()  # file names that may lose rows to the unused / size rules
    _inline_cleanup = False  # True in the class a service uses
    _keep_expired = {}  # {file name: seconds a row stays after its end, for a caller that shows old data while it fetches new}

    def _protect_row(self, blob):
        """ True = the unused and size rules never remove this row """
        return False

    def __init__(self, folder=None, filename=None):
        self._folder = folder or jurialmunkey.scache.DATABASE_NAME  # set first: the parent constructor calls check_cleanup()
        self._filename = filename or 'defaultcache.db'
        self._memory = self._filename not in self._no_memory
        self._ahead = {}  # {id: entry} read ahead by preload(); belongs to this object, never shared
        super().__init__(folder, filename)

    # ---- one connection held during a list build, and damage repair ----

    def connect(self, timeout=None):
        """ As SimpleCache, but a connection that fails while it is being set up is closed (it kept a damaged file open) """
        connection = sqlite3.connect(self._db_file, timeout=timeout or self._db_timeout, isolation_level=None)
        try:
            if self._row_factory:
                connection.row_factory = sqlite3.Row
            return self._set_pragmas(connection)
        except BaseException:
            connection.close()
            raise

    @contextmanager
    def session(self, read_only=False):
        global _held
        connections = self._connections
        if getattr(_local, 'depth', 0) and connections.get(self._db_file) is None:
            with _lock:
                free = _held < MAX_HELD
                if free:
                    _held += 1
            if free:
                try:
                    connections[self._db_file] = self.connect(timeout=self._db_timeout)
                except Exception:
                    with _lock:
                        _held -= 1
                    raise
                _local.held.append(self._db_file)
        with super().session(read_only=read_only) as connection:
            yield connection

    def _drop_held(self):
        global _held
        if self._db_file in getattr(_local, 'held', []):
            _local.held.remove(self._db_file)
            connection = self._connections.pop(self._db_file, None)
            with _lock:
                _held -= 1
            if connection is not None:
                connection.close()

    def _get_result(self, query, data, get_result, read_only=False, retry=True):
        try:
            with self.session(read_only=read_only) as connection, closing(connection.cursor()) as cursor:
                if not data:
                    cursor.execute(query)
                elif isinstance(data, list):
                    cursor.executemany(query, data)
                else:
                    cursor.execute(query, data)
                return get_result(cursor)
        except Exception as exc:
            if retry and self._recover(exc):
                return self._get_result(query, data, get_result, read_only=read_only, retry=False)
            self.kodi_log(f'CACHE: database ERROR! -- {exc}\n{self._sc_name} -- read_only: {read_only}', 2)

    @staticmethod
    def _is_damage(exc):
        code = getattr(exc, 'sqlite_errorcode', None)
        if code is not None:
            return code & 0xff in (11, 26)  # corrupt, not a database
        return type(exc) is sqlite3.DatabaseError  # locked, disk and cannot-open errors are its subclasses

    def _recover(self, exc):
        """ True when the statement is worth one more try """
        try:
            if 'no such table: simplecache' in str(exc):
                self._init_database()
                return True
            if not isinstance(exc, sqlite3.DatabaseError) or not self._is_damage(exc):
                return False
            return self._repair(exc)
        except Exception as error:
            self.kodi_log(f'CACHE: repair failed - {error!r}\n{self._sc_name}', 2)
            return False

    def _repair(self, reason):
        last = self.get_window_property(f'{self._sc_name}.repair')
        if last and time.time() - float(last) < 600:
            return False
        if self._db_file in self._connections and self._db_file not in getattr(_local, 'held', []):
            return False  # inside another block's connection: leave it to the next statement outside
        self._drop_held()
        with MutexPropLock(f'{self._db_file}.lockfile', kodi_log=self.kodi_log):
            try:
                with closing(sqlite3.connect(self._db_file, timeout=1.0)) as connection:
                    if connection.execute('PRAGMA quick_check(1)').fetchone()[0] == 'ok':
                        return True  # another run has already put it right
            except sqlite3.DatabaseError as exc:
                if not self._is_damage(exc):
                    return False
            self.set_window_property(f'{self._sc_name}.repair', str(time.time()))
            self.kodi_log(f'CACHE: damaged database, rebuilding - {reason}\n{self._db_file}', 1)
            aside = f'{self._db_file}.damaged'
            try:
                os.replace(self._db_file, aside)
                for suffix in ('-wal', '-shm'):
                    if os.path.exists(f'{self._db_file}{suffix}'):
                        os.replace(f'{self._db_file}{suffix}', f'{aside}{suffix}')
            except OSError as exc:
                self.kodi_log(f'CACHE: damaged database is in use, left as it is - {exc!r}', 1)
                return False
            self._create_database()
            if self._filename in self._salvage_files:
                self._salvage(aside)
            else:
                for suffix in ('', '-wal', '-shm'):
                    if os.path.exists(f'{aside}{suffix}'):
                        os.remove(f'{aside}{suffix}')
        return True

    def _salvage(self, aside):
        kept = 0
        try:
            with closing(sqlite3.connect(aside, timeout=1.0)) as old, closing(self.connect(timeout=5.0)) as new:
                try:
                    last = old.execute('SELECT max(rowid) FROM simplecache').fetchone()[0] or 0
                except sqlite3.DatabaseError:
                    last = 100000
                for rowid in range(1, min(last, 2000000) + 1):
                    try:
                        row = old.execute('SELECT id, expires, data, checksum FROM simplecache WHERE rowid=?', (rowid,)).fetchone()
                    except sqlite3.DatabaseError:
                        continue
                    if row:
                        new.execute('INSERT OR REPLACE INTO simplecache(id, expires, data, checksum) VALUES (?, ?, ?, ?)', row)
                        kept += 1
        except sqlite3.DatabaseError as exc:
            self.kodi_log(f'CACHE: nothing more can be read from the damaged file - {exc}', 1)
        self.kodi_log(f'CACHE: {kept} row(s) kept from the damaged file, which is left at {aside}', 1)

    # ---- memory ----

    def _slot(self, endpoint):
        return f'{self._mem_prefix}.%d' % (zlib.crc32(f'{self._db_file}|{endpoint}'.encode('utf-8')) % MEM_SLOTS)

    def _generation(self):
        return self.get_window_property(f'{self._mem_prefix}.Gen.{self._sc_name}')

    def _new_generation(self):
        self.set_window_property(f'{self._mem_prefix}.Gen.{self._sc_name}', f'{time.time()}.{os.getpid()}')

    def _slot_parts(self, raw, endpoint):
        """ (header, base64 data) when the slot's value is this item, else None """
        try:
            head, body = raw.split('\n', 1)
            head = json.loads(head)
            if head[0] == self._sc_name and head[1] == endpoint:
                return head, body
        except (ValueError, IndexError, TypeError):
            pass

    def _mem_read(self, endpoint, cur_time):
        parts = self._slot_parts(self.get_window_property(self._slot(endpoint)), endpoint)
        if not parts:
            return
        head, body = parts
        if head[3] <= time.time() or head[2] <= cur_time:
            return
        try:
            return _decode(body) if len(head) > 4 else _unpack(base64.b64decode(body))
        except Exception:
            return

    def _mem_put(self, endpoint, expires, blob, text=None):
        if not self._memory:
            return
        slot = self._slot(endpoint)
        head = [self._sc_name, endpoint, expires, int(min(time.time() + MEM_LIFE, max(expires, 0)))]
        if text is not None and len(text) <= RAW_MAX:
            value = f'{json.dumps(head + [1])}\n{text}'  # a fifth field: the body is the text itself
        else:
            value = f'{json.dumps(head)}\n{base64.b64encode(blob).decode("ascii")}'
        if len(value) <= MEM_MAX:
            return self.set_window_property(slot, value)
        if self._slot_parts(self.get_window_property(slot), endpoint):
            self.del_window_property(slot)  # else the old value would live on

    def _mem_clear(self, prefix=''):
        for number in range(MEM_SLOTS):
            raw = self.get_window_property(f'{self._mem_prefix}.{number}')
            if not raw:
                continue
            try:
                head = json.loads(raw.split('\n', 1)[0])
                if head[0] == self._sc_name and str(head[1]).startswith(prefix):
                    self.del_window_property(f'{self._mem_prefix}.{number}')
            except (ValueError, IndexError, TypeError):
                self.del_window_property(f'{self._mem_prefix}.{number}')

    # ---- reading and writing ----

    def get(self, endpoint, cur_time=None, fresh=False):
        """ fresh: skip the memory cache and anything read ahead (for an item that is about to be changed and written back) """
        cur_time = cur_time or set_timestamp(0, True)
        with _lock:
            row = _pending.get(self._db_file, {}).get(endpoint)
        if row:
            try:
                return _unpack(row[1]) if row[0] > cur_time else None
            except Exception:
                return None
        if not fresh:
            entry = self._ahead.get(endpoint)
            if entry is not None:
                found, result = self._ahead_read(endpoint, entry, cur_time)
                if found:
                    return result
        if self._memory and not fresh:
            result = self._mem_read(endpoint, cur_time)
            if result is not None:
                return result
        before = (self.get_window_property(self._slot(endpoint)), self._generation()) if self._memory else None
        cache_data = self.fetch_one('SELECT expires, data, checksum FROM simplecache WHERE id = ? LIMIT 1', (endpoint,), read_only=True)
        if not cache_data:
            return
        try:
            expires = int(cache_data[0])
        except (TypeError, ValueError):
            return
        if expires <= cur_time:
            return
        try:
            text = _text(cache_data[1])
            result = _decode(text)
        except Exception as error:
            self.kodi_log(f'CACHE: unreadable row: {error}\n{self._sc_name} - {endpoint}', 1)
            return
        if before and expires > time.time():  # an old row read on purpose does not take a memory slot
            if before == (self.get_window_property(self._slot(endpoint)), self._generation()):
                self._mem_put(endpoint, expires, cache_data[1], text)  # not if somebody wrote while we were reading
        self._note_used(endpoint, cache_data[2])
        return result

    def _note_used(self, endpoint, stored_day):
        day = _today()
        if day - (stored_day or 0) >= 3 and self._filename in self._trim_files:
            with _lock:
                _caches[self._db_file] = self
                rows = _touched.setdefault(self._db_file, {})
                if len(rows) < 500:
                    rows[endpoint] = day

    # ---- reading ahead: several items in one query, for one list build ----

    def preload(self, endpoints):
        """ Read many items at once; get() on this object then answers from them for AHEAD_LIFE seconds. An id listed twice is
        kept unpacked for the second read. Returns the ids that are stored nowhere. """
        counts = Counter(endpoints)
        generation = self._generation()
        with _lock:
            waiting = set(_pending.get(self._db_file, {}))
        wanted = [k for k in counts if k not in waiting and k not in self._ahead]
        now = time.monotonic()
        rest = []
        for key in wanted:
            parts = self._slot_parts(self.get_window_property(self._slot(key)), key) if self._memory else None
            if parts and parts[0][3] > time.time() and parts[0][2] > set_timestamp(0, True):
                head, body = parts
                self._ahead[key] = [head[2], 'text' if len(head) > 4 else 'packed', body, counts[key], generation, now]
            else:
                rest.append(key)
        missing = []
        for start in range(0, len(rest), 400):
            chunk = rest[start:start + 400]
            before = {k: self.get_window_property(self._slot(k)) for k in chunk} if self._memory else {}
            marks = ','.join('?' * len(chunk))
            rows = self.fetch_all(f'SELECT id, expires, data, checksum FROM simplecache WHERE id IN ({marks})', tuple(chunk), read_only=True)
            if rows is None:
                continue  # error: these are read one by one as before
            found = set()
            for key, expires, blob, day in rows:
                found.add(key)
                try:
                    expires = int(expires)
                except (TypeError, ValueError):
                    continue
                self._ahead[key] = [expires, 'blob', blob, counts[key], generation, now]
                if expires <= set_timestamp(0, True):
                    continue
                if self._memory and expires > time.time() and before[key] == self.get_window_property(self._slot(key)) and self._generation() == generation:
                    self._mem_put(key, expires, blob)
                self._note_used(key, day)
            for key in chunk:
                if key not in found:
                    missing.append(key)
                    self._ahead[key] = [0, 'absent', None, counts[key], generation, now]  # known absent: no query for it
        if self._generation() != generation:
            self._ahead.clear()
            return []
        return missing

    def _ahead_read(self, endpoint, entry, cur_time):
        """ (True, result) when the entry read ahead may answer, else (False, None) and it is dropped """
        expires, form, body, count, generation, made = entry
        try:
            if time.monotonic() - made > AHEAD_LIFE or generation != self._generation():
                raise ValueError('old')
            if form == 'absent' or expires <= cur_time:
                return True, None
            if form == 'unpacked':
                return True, marshal.loads(body)  # always a new object: a caller cannot change the stored one
            result = _decode(body) if form == 'text' else _unpack(base64.b64decode(body) if form == 'packed' else body)
            if count > 1:
                self._ahead[endpoint] = [expires, 'unpacked', marshal.dumps(result), count, generation, made]
            return True, result
        except Exception:
            self._ahead.pop(endpoint, None)
            return False, None

    def drop_preloaded(self):
        self._ahead.clear()

    # ---- filling memory after Kodi starts ----

    def _slot_free(self, endpoint):
        raw = self.get_window_property(self._slot(endpoint))
        if not raw:
            return True
        try:
            return json.loads(raw.split('\n', 1)[0])[3] <= time.time()
        except (ValueError, IndexError, TypeError):
            return True

    def preload_recent(self, limit, max_chars, pause=None):
        """ For a service, once after Kodi starts: put the items used last into free memory slots. Only reads the file.
        pause() is called before each group of rows; True = stop. Returns (items, characters). """
        if not self._memory or time.time() < CLOCK_FLOOR or not os.path.exists(self._db_file):
            return 0, 0
        items = chars = 0
        try:
            with self.session(read_only=True):
                ids = [row[0] for row in self.fetch_all(
                    'SELECT id FROM simplecache WHERE expires > ? AND length(data) <= ? ORDER BY checksum DESC, rowid DESC LIMIT ?',
                    (int(time.time()), MEM_MAX * 3 // 4 - 500, limit), read_only=True) or []]
                for start in range(0, len(ids), 20):
                    if pause and pause():
                        break
                    generation = self._generation()
                    keys = [key for key in ids[start:start + 20] if self._slot_free(key)]
                    if not keys:
                        continue
                    marks = ','.join('?' * len(keys))
                    rows = {row[0]: row[1:] for row in self.fetch_all(
                        f'SELECT id, expires, data FROM simplecache WHERE id IN ({marks})', tuple(keys), read_only=True) or []}
                    for key in keys:
                        expires, blob = rows.get(key, (0, None))
                        if not isinstance(blob, bytes) or not self._slot_free(key):
                            continue  # gone, or somebody saved or read an item there meanwhile
                        size = len(blob) * 4 // 3
                        if chars + size > max_chars or generation != self._generation():
                            return items, chars
                        self._mem_put(key, int(expires), blob)
                        items += 1
                        chars += size
        except sqlite3.Error as exc:  # a damaged or busy file: the next real use deals with it
            _log(f'CACHE: {self._filename}: not preloaded - {exc!r}', 1)
        return items, chars

    def set(self, endpoint, data, cache_days=30):
        """ set data in cache: memory at once, the database in the background (at once for user data and deletes) """
        self._ahead.pop(endpoint, None)
        expires = set_timestamp(cache_days * jurialmunkey.scache.TIME_DAYS, True)
        try:  # turned into bytes now: the caller may change the object afterwards
            text = json.dumps(data, separators=(',', ':'))
            blob = zlib.compress(text.encode('utf-8'))
        except zlib.error as error:
            self.kodi_log(f'CACHE: zlib.compress error: {error}\n{self._sc_name} - {endpoint}', 1)
            return
        if self._filename in self._at_once or cache_days <= 0 or not data:
            with _drain_lock:
                with _lock:
                    _pending.get(self._db_file, {}).pop(endpoint, None)
                done = self.execute_sql(
                    'INSERT OR REPLACE INTO simplecache(id, expires, data, checksum) VALUES (?, ?, ?, ?)',
                    (endpoint, expires, blob, _today()))
                if done is None:  # not saved: memory must not show it as saved
                    self.del_window_property(self._slot(endpoint))
                else:
                    self._mem_put(endpoint, expires, blob, text)
            return
        self._mem_put(endpoint, expires, blob, text)
        generation = self._generation()
        with _lock:
            _caches[self._db_file] = self
            _pending.setdefault(self._db_file, {})[endpoint] = (expires, blob, generation)
            waiting = sum(len(r[1]) for rows in _pending.values() for r in rows.values())
        if not _start_saver() or waiting > PENDING_MAX:
            _drain()

    def _write_rows(self, rows):
        generation = self._generation()
        values = [(key, r[0], r[1], _today()) for key, r in rows.items() if r[2] == generation]  # not what was cleared meanwhile
        if not values:
            return
        for attempt in (1, 2):
            try:
                with self.session() as connection:
                    connection.execute('PRAGMA busy_timeout=%d' % (_time_left() * 1000))
                    connection.execute('BEGIN IMMEDIATE')
                    try:
                        connection.executemany(
                            'INSERT OR REPLACE INTO simplecache(id, expires, data, checksum) VALUES (?, ?, ?, ?)', values)
                        connection.execute('COMMIT')
                    except BaseException:
                        connection.execute('ROLLBACK')
                        raise
                break
            except sqlite3.DatabaseError as exc:
                if attempt == 2 or not (self._recover(exc) or isinstance(exc, sqlite3.OperationalError)):
                    raise
        if not self._memory:
            return
        for key, _, blob, _ in values:  # another run may have put the previous value back in memory meanwhile
            parts = self._slot_parts(self.get_window_property(self._slot(key)), key)
            if parts and not _same_body(*parts, blob):
                self.del_window_property(self._slot(key))

    def _write_touched(self, rows):
        try:
            with self.session() as connection:
                connection.execute('PRAGMA busy_timeout=250')
                connection.executemany(
                    'UPDATE simplecache SET checksum=? WHERE id=? AND (checksum IS NULL OR checksum<?)',
                    [(day, key, day) for key, day in rows.items()])
        except sqlite3.Error:
            pass  # only the day an item was last used: the next read notes it again

    # ---- clearing ----

    def _forget(self, prefix=''):
        for key in [k for k in list(self._ahead) if k.startswith(prefix)]:
            self._ahead.pop(key, None)
        with _lock:
            for store in (_pending, _touched):
                rows = store.get(self._db_file, {})
                for key in [k for k in rows if k.startswith(prefix)]:
                    del rows[key]

    def _do_delete(self):
        self._new_generation()
        self._forget()
        with _drain_lock:
            super()._do_delete()
            self._new_generation()
            self._mem_clear()

    def delete_prefix(self, prefix):
        """ Delete the items whose id starts with prefix, from memory too. Rows deleted, or None after an error. """
        self._new_generation()
        self._forget(prefix)
        with _drain_lock:
            done = self.execute_sql('DELETE FROM simplecache WHERE substr(id, 1, ?) = ?', (len(prefix), prefix))
            self._new_generation()
            self._mem_clear(prefix)
        return done

    # ---- size: grows with use, shrinks on its own ----

    def _ceiling(self, own):
        import shutil  # only here: it loads bz2, lzma and zstd, about half of this file's import time
        try:
            free = shutil.disk_usage(os.path.dirname(self._db_file)).free
        except OSError:
            return 50 * 1024 * 1024
        return max(SIZE_MIN, min(SIZE_MAX, (free + own) // 100))

    def _remove_rows(self, where, args=(), need=None):
        """ Delete the matching rows, least recently used first, until `need` bytes are gone (None = all of them) """
        with self.session() as connection:
            ids = [r[0] for r in connection.execute(f'SELECT id FROM simplecache WHERE {where} ORDER BY checksum, expires', args)]
            removed = freed = 0
            for start in range(0, len(ids), 100):
                if self.exit_requested() or (need is not None and freed >= need):
                    break
                connection.execute('BEGIN IMMEDIATE')
                try:
                    for key in ids[start:start + 100]:
                        if need is not None and freed >= need:
                            break
                        row = connection.execute(f'SELECT data FROM simplecache WHERE id=? AND ({where})', (key, *args)).fetchone()
                        if not row or self._protect_row(row[0]):
                            continue
                        connection.execute('DELETE FROM simplecache WHERE id=?', (key,))
                        removed += 1
                        freed += len(row[0] or b'') + 100
                    connection.execute('COMMIT')
                except BaseException:
                    connection.execute('ROLLBACK')
                    raise
        return removed

    def _trim(self):
        """ Items not used for UNUSED_DAYS go; then, if the cache files together are over the ceiling, the least recently used.
        The column `checksum` (never used before) holds the day an item was last saved or read. """
        if time.time() < CLOCK_FLOOR:
            return 0
        today = _today()
        removed = 0
        with self.session() as connection:
            last = connection.execute('PRAGMA user_version').fetchone()[0]
            if last != today:  # once a day
                if not last:  # first time (an upgrade): every item starts fresh
                    connection.execute('UPDATE simplecache SET checksum=?', (today,))
                else:
                    connection.execute('UPDATE simplecache SET checksum=? WHERE checksum IS NULL OR checksum<=0 OR checksum>?', (today, today))
                    if today - last > 7:  # the device was off: that time does not count
                        connection.execute('UPDATE simplecache SET checksum=MIN(?, checksum+?)', (today, today - last - 1))
                connection.execute('PRAGMA user_version=%d' % today)
                if last and 0 < today - last <= 7:
                    removed += self._remove_rows('checksum < ?', (today - UNUSED_DAYS,))
            folder = os.path.dirname(self._db_file)
            total = sum(os.path.getsize(os.path.join(folder, n)) for n in self._trim_files if os.path.exists(os.path.join(folder, n)))
            page = connection.execute('PRAGMA page_size').fetchone()[0]
            own = page * (connection.execute('PRAGMA page_count').fetchone()[0] - connection.execute('PRAGMA freelist_count').fetchone()[0])
            ceiling = self._ceiling(total)
            if total > ceiling and own > 0:
                need = own - int(0.8 * ceiling * own / total)
                if need > 0:
                    removed += self._remove_rows('1', (), need)
        return removed

    def _last_cleanup(self):
        try:
            return int(self.get_window_property(f'{self._sc_name}.clean.lastexecuted') or 0)
        except ValueError:
            return 0

    def check_cleanup(self):
        if not self.get_window_property(f'{self._sc_name}.clean.lastexecuted'):
            return self._init_database()  # as SimpleCache: create the table, first cleanup due in 10 minutes
        due = self._last_cleanup() + self._auto_clean_interval
        cur_time = set_timestamp(0, True)
        if due >= cur_time:
            return
        if self._inline_cleanup or not self._cleanup_registry or due + OVERDUE_GRACE < cur_time:
            return self._do_cleanup()
        self._register_due()

    def _register_due(self):
        registry = _read_registry(self._cleanup_registry)
        if self._sc_name in registry:
            return
        registry[self._sc_name] = [self._folder, self._filename]
        _write_registry(self._cleanup_registry, registry)
        self.kodi_log(f'CACHE: cleanup due, left for the service: {self._filename}', 2)

    def _drop_old_index(self):
        """ Files made before 1.0.2 have a second index on id, next to the one SQLite keeps for UNIQUE; it is only extra work """
        names = [row[0] for row in self.fetch_all("SELECT name FROM sqlite_master WHERE type='index' AND tbl_name='simplecache'") or []]
        if 'idx' in names and 'sqlite_autoindex_simplecache_1' in names:
            self.execute_sql('DROP INDEX IF EXISTS idx')

    def _do_cleanup(self, force=False):
        """ Same protocol as SimpleCache (lockfile, cleanbusy, lastexecuted) with a cheaper body: one DELETE, no per-row
        window calls (the memory cache is not used), VACUUM only when much of the file is free. cleanbusy is always cleared. """
        if self.exit_requested() or self.get_window_property(f'{self._sc_name}.cleanbusy'):
            return
        started = time.monotonic()
        self.kodi_log(f'CACHE: Running cleanup...\n{self._sc_name}', 1)
        self.set_window_property(f'{self._sc_name}.cleanbusy', 'busy')
        deleted, vacuumed, trimmed = None, False, 0
        try:
            with MutexPropLock(f'{self._db_file}.lockfile', kodi_log=self.kodi_log), self.session():
                cur_time = set_timestamp(0, True)
                if force:
                    self._new_generation()
                    self._forget()
                    deleted = self.execute_sql('DELETE FROM simplecache')
                    self._mem_clear()
                else:
                    deleted = self.execute_sql('DELETE FROM simplecache WHERE expires < ?', (cur_time - self._keep_expired.get(self._filename, 0),))
                if deleted is not None:  # None = the DELETE failed (already logged): leave lastexecuted, it is retried
                    self._drop_old_index()
                    if (self._inline_cleanup or not self._cleanup_registry) and not force and self._filename in self._trim_files:  # the service, when there is one
                        try:
                            trimmed = self._trim()
                        except Exception as exc:
                            self.kodi_log(f'CACHE: size cleanup failed - {exc!r}\n{self._sc_name}', 1)
                    pages = self.fetch_one('PRAGMA page_count')
                    free = self.fetch_one('PRAGMA freelist_count')
                    if pages and free and pages[0] and (trimmed or free[0] / pages[0] > VACUUM_FREE_RATIO) and not self.exit_requested():
                        self.vacuum()
                        vacuumed = True
                    self.set_window_property(f'{self._sc_name}.clean.lastexecuted', str(cur_time))
        except Exception as exc:
            self.kodi_log(f'CACHE: Cleanup failed - {exc!r}\n{self._sc_name}', 2)
        finally:
            self.del_window_property(f'{self._sc_name}.cleanbusy')  # SimpleCache left this set after an early return
        self.kodi_log(
            f'CACHE: Cleanup complete...\n{self._sc_name}\n'
            f'deleted={deleted} trimmed={trimmed} vacuum={vacuumed} took={int((time.monotonic() - started) * 1000)}ms', 1)


def run_deferred_cleanups(cache_class, abort=None, busy=None):
    """ For a service: clean the caches listed in cache_class._cleanup_registry, one at a time, with cache_class (set
    _inline_cleanup on it). Stops (keeping the rest listed) when abort() or busy() is true.
    An entry stays listed only while another thread is cleaning that cache; a failed attempt is listed again by the next list build. """
    name = cache_class._cleanup_registry
    if not name:
        return
    for sc_name, spec in list(_read_registry(name).items()):
        if abort and abort():
            return
        if busy and busy():
            return
        try:
            folder, filename = spec
            cache = cache_class(folder=folder, filename=filename)
            if cache._last_cleanup() + cache._auto_clean_interval < set_timestamp(0, True) and cache.get_window_property(f'{cache._sc_name}.cleanbusy'):
                continue
        except Exception as exc:
            cache_class.kodi_log(f'CACHE: deferred cleanup of {sc_name} failed - {exc!r}', 2)
        registry = _read_registry(name)
        if registry.pop(sc_name, None) is not None:
            _write_registry(name, registry)
