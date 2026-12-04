""" One entry point for skin buttons: offer the sync menus of the services that are switched on and signed in. """
from tmdbhelper.lib.addon.logger import kodi_log
from jurialmunkey.modimp import importmodule
from tmdbhelper.lib.addon.plugin import get_setting


def _trakt_signed_in():
    # The stored login only: creating TraktAPI() can remove a saved login (_retire_old_login) and may ask to sign in
    from tmdbhelper.lib.api.api_keys.trakt import USER_TOKEN
    return bool(USER_TOKEN.value)


def _mdblist_signed_in():
    from tmdbhelper.lib.api.mdblist.api import MDbList
    api = MDbList()
    return bool(api.user_token.value or api.api_key)


def _simkl_signed_in():
    # The stored login only: creating SimklAPI() can erase an old-style saved login
    from tmdbhelper.lib.api.api_keys.simkl import USER_TOKEN
    return bool(USER_TOKEN.value)


def _wetrakr_signed_in():
    from tmdbhelper.lib.api.wetrakr.api import WeTrakrAPI
    return bool(WeTrakrAPI().is_authorized)


# (menu name, service switch, signed-in check, method module and function, its watchlist entry)
SERVICES = (
    ('Trakt', 'service_trakt', _trakt_signed_in, 'trakt', 'sync_trakt', 'watchlist'),
    ('MDBList', 'service_mdblist', _mdblist_signed_in, 'mdblist', 'sync_mdblist', 'mdblist_watchlist'),
    ('Simkl', 'service_simkl', _simkl_signed_in, 'simkl', 'sync_simkl', 'simkl_plantowatch'),
    ('WeTrakr', 'service_wetrakr', _wetrakr_signed_in, 'wetrakr', 'sync_wetrakr', 'wetrakr_watchlist'),
)


def _is_available(setting, signed_in):
    try:
        return bool(get_setting(setting) and signed_in())
    except Exception as exc:
        kodi_log(f'sync_services: {setting} check failed: {exc}', 1)
        return False


def sync_services(sync_type=None, **kwargs):
    """ sync_type='watchlist' goes to the chosen service's watchlist toggle; without it the service's full menu opens """
    available = [i for i in SERVICES if _is_available(i[1], i[2])]
    kodi_log(f'sync_services: {sync_type or "menu"}: {", ".join(i[0] for i in available) or "none signed in"}', 1)

    if not available:
        available = [SERVICES[0]]  # What the skin button did before: the Trakt menu (which asks to sign in)
        x = 0
    elif len(available) == 1:
        x = 0
    else:
        from xbmcgui import Dialog
        x = Dialog().contextmenu([i[0] for i in available])
        if x == -1:
            return

    _, _, _, module, function, watchlist = available[x]
    method = importmodule(f'tmdbhelper.lib.script.method.{module}', function)
    method(sync_type=watchlist if sync_type == 'watchlist' else None, **kwargs)
