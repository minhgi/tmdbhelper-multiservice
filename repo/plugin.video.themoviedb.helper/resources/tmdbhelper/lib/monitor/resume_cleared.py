"""Resume points the user cleared, so that no copy still held by another service is sent back to where it was cleared.

Kept 30 days in addon_data. The menu process writes the file, the bridge (service) reads it. A pause made after the clear is
newer than the entry and is copied as usual.
"""
import json
import os
from datetime import datetime, timedelta, timezone
from tmdbhelper.lib.addon.logger import kodi_log

_FILE = 'bridge_resume_cleared.json'
_ADDONDATA = 'special://profile/addon_data/plugin.video.themoviedb.helper/'
_KEEP_DAYS = 30
_FORMAT = '%Y-%m-%dT%H:%M:%S'


def _path():
    import xbmcvfs
    return xbmcvfs.translatePath(_ADDONDATA + _FILE)


def point_key(tmdb_id, season=None, episode=None):
    try:
        if season is None or episode is None or season == '' or episode == '':
            return f'm:{int(tmdb_id)}'
        return f'e:{int(tmdb_id)}:{int(season)}:{int(episode)}'
    except (TypeError, ValueError):
        return ''


def load():
    """{key: UTC time it was cleared}; empty when there is no file or it cannot be read."""
    try:
        with open(_path(), 'r', encoding='utf-8') as f:
            data = json.load(f)
        return {k: v for k, v in data.items() if isinstance(v, str)}
    except (OSError, ValueError, AttributeError):
        return {}


def note(tmdb_type, tmdb_id, season=None, episode=None):
    """Record that this movie / episode's resume point was cleared just now. Never raises: the clear itself has been done."""
    try:
        if tmdb_type == 'movie':
            season = episode = None
        elif season is None or episode is None:
            return
        key = point_key(tmdb_id, season, episode)
        if not key:
            return
        now = datetime.now(timezone.utc)
        oldest = (now - timedelta(days=_KEEP_DAYS)).strftime(_FORMAT)
        data = {k: v for k, v in load().items() if v >= oldest}
        data[key] = now.strftime(_FORMAT)
        path = _path()
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path + '.tmp', 'w', encoding='utf-8') as f:
            json.dump(data, f)
        os.replace(path + '.tmp', path)
    except Exception as exc:
        kodi_log(f'BridgeSync: cleared resume point not recorded - {type(exc).__name__}', 1)


def is_cleared(cleared, key, paused_at):
    """True when a point saved at paused_at is one the user cleared (saved at or before the clear)."""
    at = cleared.get(key)
    return bool(at) and str(paused_at or '')[:19] <= at[:19]


def note_other_addon(tmdb_type, tmdb_id, season=None, episode=None):
    """The same record for plugin.video.seren's bridge, so it does not post a removed point back. Only when its folder
    exists. Never raises."""
    try:
        import xbmcvfs
        path = xbmcvfs.translatePath('special://profile/addon_data/plugin.video.seren/' + _FILE)
        if tmdb_type == 'movie':
            season = episode = None
        elif season is None or episode is None:
            return
        key = point_key(tmdb_id, season, episode)
        if not key or not os.path.isdir(os.path.dirname(path)):
            return
        try:
            with open(path, 'r', encoding='utf-8') as f:
                data = {k: v for k, v in json.load(f).items() if isinstance(v, str)}
        except FileNotFoundError:
            data = {}
        data[key] = datetime.now(timezone.utc).strftime(_FORMAT)
        with open(path + '.tmp', 'w', encoding='utf-8') as f:
            json.dump(data, f)
        os.replace(path + '.tmp', path)
    except Exception:
        pass
