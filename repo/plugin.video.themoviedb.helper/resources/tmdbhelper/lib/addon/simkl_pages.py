"""Simkl lists keep the answer to a list read for 10 minutes, so page 2 onwards does not ask Simkl again (it has a daily limit).

Page 1 always asks. A change this add-on sends to Simkl throws the saved answers away (note_change). A change made on simkl.com,
on another device or by the other add-on can be missing from page 2 onwards until the 10 minutes are over. Only the list views use
the saved answers: anything that writes from what it read asks Simkl. The same file is used by TMDb Helper and Seren.
"""
import hashlib
import json
import os
import threading
import time

WINDOW = 600
MARK = 'changed'


def who(token):
    """Which sign-in a saved answer belongs to; '' (nothing is saved or used) without a token. The token itself is never kept."""
    return hashlib.sha256(str(token).encode()).hexdigest()[:16] if token else ''


def _path(folder, key):
    return os.path.join(folder, hashlib.sha1(key.encode()).hexdigest()[:16] + '.json')


def _write(path, body):
    temp = f'{path}.{os.getpid()}.{threading.get_ident()}.tmp'
    with open(temp, 'wb') as f:
        f.write(body)
    for attempt in range(10):
        try:
            return os.replace(temp, path)
        except PermissionError:  # Windows: another process is reading it
            if attempt == 9:
                os.remove(temp)
                raise
            time.sleep(0.05)


def _changed_at(folder):
    try:
        with open(os.path.join(folder, MARK), 'rb') as f:
            return float(f.read())
    except FileNotFoundError:
        return 0.0


def _load(folder, login, key):
    """(found, answer, age in seconds). A saved empty list is an answer too, so found says whether there is one."""
    try:
        with open(_path(folder, key), 'rb') as f:
            head = json.loads(f.readline())
            body = f.read()
        age = time.time() - head['t']
        if head['who'] == login and head['key'] == key and 0 <= age < WINDOW and head['t'] > _changed_at(folder):
            return True, json.loads(body), age
    except Exception:
        pass
    return False, None, 0


def _save(folder, login, key, started, body):
    os.makedirs(folder, exist_ok=True)
    head = json.dumps({'t': started, 'who': login, 'key': key}).encode()
    _write(_path(folder, key), head + b'\n' + body)
    for name in os.listdir(folder):  # nothing stays around once it is too old to be used
        if name.endswith(('.json', '.tmp')):
            try:
                if time.time() - os.path.getmtime(os.path.join(folder, name)) > WINDOW:
                    os.remove(os.path.join(folder, name))
            except OSError:
                pass


def read(folder, login, key, page, fetch, log=None):
    """The parsed answer to one list read, or None. fetch() asks Simkl: the body of an HTTP 200 answer, None when the read failed."""
    try:
        page = int(page or 1)
    except (TypeError, ValueError):
        page = 1
    if page > 1 and login:
        found, data, age = _load(folder, login, key)
        if found:
            if log:
                log(f'Simkl list: page {page} from the saved answer ({int(age)} s old) {key}')
            return data
    started = time.time()  # of the request: a change sent while it was on its way makes the answer old
    body = fetch()
    if body is None:
        return None
    try:
        data = json.loads(body)
    except ValueError:
        return None
    if login:
        try:
            _save(folder, login, key, started, body)
        except Exception as exc:
            if log:
                log(f'Simkl list: the answer could not be kept - {type(exc).__name__}')
    return data


def note_change(folder):
    """A change was sent to Simkl: nothing read before now may be used again. Never raises."""
    try:
        os.makedirs(folder, exist_ok=True)
        _write(os.path.join(folder, MARK), repr(time.time()).encode())
    except Exception:
        pass
    try:
        for name in os.listdir(folder):
            if name.endswith('.json'):
                try:
                    os.remove(os.path.join(folder, name))
                except OSError:
                    pass
    except OSError:
        pass
