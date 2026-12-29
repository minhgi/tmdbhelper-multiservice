import os
import re
import threading
import time
from contextlib import contextmanager
import xbmc
import xbmcvfs
import jurialmunkey.plugin
import jurialmunkey.parser
from tmdbhelper.lib.addon.consts import LANGUAGES, IMAGEPATH_QUALITY_POSTER
""" Top level module only import constants """


KODIPLUGIN = jurialmunkey.plugin.KodiPlugin('plugin.video.themoviedb.helper')
ADDON = KODIPLUGIN._addon
ADDONPATH = KODIPLUGIN._addon_path
ADDONNAME = KODIPLUGIN._addon_name
ADDONDATA = 'special://profile/addon_data/plugin.video.themoviedb.helper/'
PLUGINPATH = u'plugin://plugin.video.themoviedb.helper/'

# Kodi reloads an add-on's settings whenever they are saved (a sign-in saves several tokens in a row). A read on a long-lived Addon
# object in that moment raises TypeError "Invalid setting type" or returns the default value (GitHub issue #19)
SETTING_TRIES = 6
SETTINGS_SOURCE = threading.local()
SETTINGS_FILE_TRIES = 10  # 0.1 s apart
_BROKEN_FILE = None  # the state of a settings file that stayed unreadable: not waited for again until it changes


def _retry_setting(func, *args):
    for attempt in range(SETTING_TRIES):
        try:
            return func(*args)
        except TypeError:
            if attempt == SETTING_TRIES - 1:
                raise
            xbmc.sleep(50)


def _settings_file_state():
    """ (stamp, whole): Kodi empties the settings file and writes it again on each save; whole = its closing tag is there """
    try:
        with open(xbmcvfs.translatePath(f'{ADDONDATA}settings.xml'), 'rb') as f:
            info = os.fstat(f.fileno())
            f.seek(max(0, info.st_size - 64))
            tail = f.read().rstrip()
    except FileNotFoundError:
        return None, True  # nothing saved yet: the defaults are right
    except OSError:
        return None, False
    return (info.st_mtime_ns, info.st_size), bool(tail.endswith(b'</settings>') or re.search(rb'<settings[^<>]*/>$', tail))


def _new_plugin():
    """ A newly loaded settings object, or None while the settings file stays broken. Kodi raises nothing when it reads the file in the middle of
    a save: every setting then has its default value. So the file must be whole before the load, and the same after it.
    time.sleep, not xbmc.sleep: a waiting Kodi call could run a queued settings callback in the middle of this read """
    global _BROKEN_FILE
    for attempt in range(SETTINGS_FILE_TRIES):
        before = _settings_file_state()
        plugin = _retry_setting(jurialmunkey.plugin.KodiPlugin, 'plugin.video.themoviedb.helper')
        _retry_setting(plugin.get_setting, 'service_trakt')  # Kodi reads the file at the first request, not when the object is made
        if before[1] and before == _settings_file_state():
            return plugin
        if before == _BROKEN_FILE:
            break
        if attempt < SETTINGS_FILE_TRIES - 1:
            time.sleep(0.1)
    if before != _BROKEN_FILE:
        _BROKEN_FILE = before
        xbmc.log('[plugin.video.themoviedb.helper]\nThe settings file could not be read whole, keeping the settings read before', xbmc.LOGINFO)
    return plugin if before[0] is None else None  # no access to the file at all: nothing can be checked, use it as before 7.5.234


@contextmanager
def fresh_settings():
    """ Settings read on this thread come from a newly loaded Addon object, which a save elsewhere does not reload under us.
    Gives False when the settings file stayed broken: the reads then come from the long-lived object """
    previous = getattr(SETTINGS_SOURCE, 'plugin', None)
    plugin = _new_plugin()
    SETTINGS_SOURCE.plugin = plugin or KODIPLUGIN
    try:
        yield plugin is not None
    finally:
        SETTINGS_SOURCE.plugin = previous


def get_setting(setting, mode='bool'):
    source = getattr(SETTINGS_SOURCE, 'plugin', None) or KODIPLUGIN
    return _retry_setting(source.get_setting, setting, mode)


def get_current_setting(setting, mode='bool'):
    """ get_setting for code that decides account reads and writes in the background: a switch is read from a newly loaded object, so a save
    elsewhere cannot turn it back to its default for that one read. Text (tokens) keeps the long-lived object """
    if mode == 'str' or getattr(SETTINGS_SOURCE, 'plugin', None):
        return get_setting(setting, mode)
    return _retry_setting(lambda: (_new_plugin() or KODIPLUGIN).get_setting(setting, mode))


def set_setting(setting, data, mode='bool'):
    return _retry_setting(KODIPLUGIN.set_setting, setting, data, mode)

get_localized = KODIPLUGIN.get_localized

encode_url = jurialmunkey.parser.EncodeURL(u'plugin://plugin.video.themoviedb.helper/').encode_url

SHOW_CALENDAR_PROPERTY = 'TMDbHelper.ShowCalendarWindow'  # Home window property: the id of the TV calendar window while it is open
WARM_CALENDAR_PROPERTY = 'TMDbHelper.Widgets.WarmCalendar'  # Home window property: a menu that lists Your TV Calendar asks the service to warm its page


def executebuiltin(function, *args, **kwargs):
    """ xbmc.executebuiltin, except that a Container.Refresh is dropped while the TV calendar window is open: the list under that window can be the
    very path that opened it (a skin shortcut / favourite), and refreshing it opens a second calendar (or leaves Kodi waiting for a list that never comes) """
    if str(function).replace(' ', '').lower() == 'container.refresh':
        window_id = xbmc.getInfoLabel(f'Window(Home).Property({SHOW_CALENDAR_PROPERTY})')
        if window_id and xbmc.getCondVisibility(f'Window.IsActive({window_id})'):
            return
    return xbmc.executebuiltin(function, *args, **kwargs)


get_condvisibility = xbmc.getCondVisibility
get_infolabel = xbmc.getInfoLabel
get_skindir = xbmc.getSkinDir
format_name = jurialmunkey.plugin.format_name
format_folderpath = jurialmunkey.plugin.format_folderpath


def get_plugin_category(info_model, plural=''):
    plugin_category = info_model.get('plugin_category')
    if not plugin_category:
        return
    localized = get_localized(info_model['localized']) if 'localized' in info_model else ''
    return plugin_category.format(localized=localized, plural=plural)


def get_language():
    language = get_setting('language', 'int')
    if language:
        return LANGUAGES[language]
    return 'en-US'


def get_artwork_quality(kind=None):
    """Image quality level (0 original ... 3 low), read live and never at import: a long-running process (the service) must follow a change (GitHub issue #9).
    kind=None is the Image quality setting; kind='poster' / 'fanart' is that type's own setting, which falls back to the default one when it is on Default (-1)
    or out of range. The one place that decides, so the image paths and the cached artwork can never disagree."""
    levels = len(IMAGEPATH_QUALITY_POSTER)
    quality = get_setting('artwork_quality', 'int')
    quality = quality if 0 <= quality < levels else 0
    if kind:
        override = get_setting(f'artwork_quality_{kind}', 'int')
        if 0 <= override < levels:
            return override
    return quality


def get_artwork_quality_key():
    """What the saved artwork depends on: the default level alone (an int, exactly what 7.0.86 used) while the poster and fanart overrides add nothing,
    else 'default.poster.fanart'. So nobody who does not use the overrides has a list or widget cache rebuilt for them."""
    default, poster, fanart = get_artwork_quality(), get_artwork_quality('poster'), get_artwork_quality('fanart')
    if poster == default and fanart == default:
        return default
    return f'{default}.{poster}.{fanart}'


def fanarttv_art_enabled():
    """True if any fanart.tv lookup option is on (list/library, widget or service). Read live, never cached: a long-running service must follow a settings change.
    When none is on, TMDb artwork is all that is shown (GitHub issue #9)."""
    return bool(get_setting('fanarttv_lookup') or get_setting('widget_fanarttv_lookup') or get_setting('service_fanarttv_lookup'))


def get_mpaa_prefix():
    prefix = get_setting('mpaa_prefix', 'str')
    if prefix:
        return f'{prefix} '
    return ''


def get_flatseasons_info_param():
    return 'flatseasons' if get_setting('flatten_seasons') else 'seasons'


CONVERSION_TABLE = {
    'media': {
        'movie': {'tmdb': 'movie', 'trakt': 'movie', 'ftv': 'movies'},
        'tvshow': {'tmdb': 'tv', 'trakt': 'show', 'ftv': 'tv'},
        'season': {'tmdb': 'season', 'trakt': 'season', 'ftv': 'tv'},
        'episode': {'tmdb': 'episode', 'trakt': 'episode', 'ftv': 'tv'},
        'actor': {'tmdb': 'person'},
        'director': {'tmdb': 'person'},
        'set': {'tmdb': 'collection'}
    },
    'trakt': {
        'movie': {'tmdb': 'movie'},
        'show': {'tmdb': 'tv'},
        'season': {'tmdb': 'season'},
        'episode': {'tmdb': 'episode'},
        'person': {'tmdb': 'person'}
    },
    'tmdb': {
        'movie': {'plural': lambda: get_localized(342), 'container': 'movies', 'trakt': 'movie', 'dbtype': 'movie'},
        'tv': {'plural': lambda: get_localized(20343), 'container': 'tvshows', 'trakt': 'show', 'dbtype': 'tvshow'},
        'person': {'plural': lambda: get_localized(32172), 'container': 'actors', 'dbtype': 'video'},  # Actors needs video type for info dialog
        'collection': {'plural': lambda: get_localized(32187), 'container': 'sets', 'dbtype': 'set'},
        'review': {'plural': lambda: get_localized(32188)},
        'keyword': {'plural': lambda: get_localized(21861), 'dbtype': 'keyword'},
        'network': {'plural': lambda: get_localized(32189), 'container': 'studios', 'dbtype': 'studio'},
        'studio': {'plural': lambda: get_localized(32190), 'container': 'studios', 'dbtype': 'studio'},
        'company': {'plural': lambda: get_localized(32360), 'container': 'studios', 'dbtype': 'studio'},
        'image': {'plural': lambda: get_localized(32191), 'container': 'images'},
        'genre': {'plural': lambda: get_localized(135), 'container': 'genres', 'dbtype': 'genre'},
        'season': {'plural': lambda: get_localized(33054), 'container': 'seasons', 'trakt': 'season', 'dbtype': 'season'},
        'episode': {'plural': lambda: get_localized(20360), 'container': 'episodes', 'trakt': 'episode', 'dbtype': 'episode'},
        'video': {'plural': lambda: get_localized(10025), 'container': 'videos', 'dbtype': 'video'}
    }
}


def _convert_types(base, key, output):
    try:
        info = CONVERSION_TABLE[base][key][output] or ''
    except KeyError:
        return ''
    return info() if callable(info) else info


def convert_media_type(media_type, output='tmdb', parent_type=False, strip_plural=False):
    if strip_plural:  # Strip trailing "s" from container_content to convert to media_type
        media_type = re.sub('s$', '', media_type)
    if parent_type and media_type in ['season', 'episode']:
        media_type = 'tvshow'
    return _convert_types('media', media_type, output)


def convert_trakt_type(trakt_type, output='tmdb'):
    return _convert_types('trakt', trakt_type, output)


def convert_type(tmdb_type, output, season=None, episode=None, items=None):
    if output == 'library':
        if tmdb_type == 'image':
            return 'pictures'
        return 'video'
    if tmdb_type == 'both':
        if output == 'plural':
            return get_localized(32365)
        if output == 'trakt':
            return 'both'
        if not items:
            return ''
        dbtypes = {}
        for i in items:
            try:
                dbtype = i['infolabels']['mediatype']
            except KeyError:
                continue
            if not dbtype:
                continue
            dbtypes[dbtype] = dbtypes.get(dbtype, 0) + 1
        try:
            dbtype = max(dbtypes, key=dbtypes.get)
        except ValueError:
            return ''
        tmdb_type = convert_media_type(dbtype)
    if tmdb_type == 'tv' and season is not None:
        tmdb_type = 'episode' if episode is not None else 'season'
    return _convert_types('tmdb', tmdb_type, output)


class GlobalSettingsDict(dict):

    def __init__(self):
        self.route = {}

    def __missing__(self, key):
        if key in self.route:
            func = self.route[key][0]
            args = self.route[key][1] or tuple()
        else:
            func = get_setting
            args = (key, )
        self[key] = func(*args)
        return self[key]
