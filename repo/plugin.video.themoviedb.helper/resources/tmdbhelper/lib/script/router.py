# Module: default
# Author: jurialmunkey
# License: GPL v.3 https://www.gnu.org/copyleft/gpl.html
import re
from jurialmunkey.window import get_property
from jurialmunkey.parser import reconfigure_legacy_params
from tmdbhelper.lib.addon.logger import kodi_log
from jurialmunkey.modimp import importmodule


REGEX_WINPROP_FINDALL = r'\$WINPROP\[(.*?)\]'  # $WINPROP[key] = Window(10000).getProperty(TMDbHelper.WinProp.{key})
REGEX_WINPROP_SUB = r'\$WINPROP\[{}\]'


def test_func():
    from tmdbhelper.lib.api.tmdb.api import TMDb
    tmdb_api = TMDb()

    # data = tmdb_api.get_request_sc('tv', '1399', 'season', '1', append_to_response=tmdb_api.append_to_response)
    # from tmdbhelper.lib.files.futils import dumps_to_file
    # dumps_to_file(data, 'log_data', 'sync_data_season.json', join_addon_data=True)
    # data = tmdb_api.get_request_sc('tv', '1399', 'season', '1', 'episode', '1', append_to_response=tmdb_api.append_to_response)
    # from tmdbhelper.lib.files.futils import dumps_to_file
    # dumps_to_file(data, 'log_data', 'sync_data_episode.json', join_addon_data=True)
    # return
    # from tmdbhelper.lib.addon.logger import CProfiler

    from tmdbhelper.lib.items.database.tmdbdata import ItemDetailsDataBaseCacheFactory
    sync = ItemDetailsDataBaseCacheFactory('episode')
    # sync.tmdb_id = 348
    sync.tmdb_id = 1399
    sync.season = 2
    sync.episode = 3
    sync.tmdb_api = tmdb_api
    sync.cache_refresh = 'force'
    sync.cache.del_database_init()

    # with CProfiler():
    with sync.cache.session() as sync.connection:
        data = sync.data

    import xbmcgui
    xbmcgui.Dialog().textviewer('TEST', f'{data}')


ADDON_ID = 'plugin.video.themoviedb.helper'


def _account_token(service):
    import xbmcaddon
    return xbmcaddon.Addon(ADDON_ID).getSettingString(f'{service}_token')  # a new Addon(): reads what the route just saved


def _settings_controls(setting_id):
    """
    Control ids of a setting's category button and row in the settings window: categories count up from -200, rows from -179.
    Hidden rows count too, and each new group takes two more ids (separator and heading).
    """
    import xbmcaddon
    import xml.etree.ElementTree as ET
    root = ET.parse(f"{xbmcaddon.Addon(ADDON_ID).getAddonInfo('path')}/resources/settings.xml").getroot()
    for index, category in enumerate(root.iter('category')):
        row = -179
        for number, group in enumerate(category.findall('group')):
            row += 2 if number else 0
            for setting in group.findall('setting'):
                if setting.get('id') == setting_id:
                    return index - 200, row
                row += 1


def _reopen_settings(setting_id):
    """ Open the settings again with the cursor on this setting """
    import xbmc
    if xbmc.Monitor().abortRequested():
        return
    controls = _settings_controls(setting_id)
    xbmc.executebuiltin(f'Addon.OpenSettings({ADDON_ID})')
    for control in controls or ():
        xbmc.executebuiltin(f'SetFocus({control})')


def _reopen_account_settings(route, token_before):
    """ After an account button of the settings: open them again on Account Info when signed in, else on Authorize """
    action, service = route.rsplit('_', 1)
    token = _account_token(service)
    if not token or (action == 'authenticate' and token == token_before):  # signed out, or the sign-in was cancelled
        action = 'authenticate'
    elif action == 'authenticate':
        action = 'account_info'
    _reopen_settings(f'{action}_{service}')


class Script(object):
    def __init__(self, *args):
        self.params = {}
        for arg in args:
            if '=' in arg:
                key, value = arg.split('=', 1)
                for i in re.findall(REGEX_WINPROP_FINDALL, value):
                    value = re.sub(
                        REGEX_WINPROP_SUB.format(i),
                        re.escape(get_property(f'WinProp.{i}')),
                        value)
                    value = re.sub(r'\\(.)', r'\1', value)  # Unescape
                self.params[key] = value.strip('\'').strip('"') if value else None
            else:
                self.params[arg] = True
        self.params = reconfigure_legacy_params(**self.params)
        if self.params.get('season'):
            from tmdbhelper.lib.api.tmdb.season_layout import remap_params
            remap_params(self.params, keep_layout_season=True)  # layout season/episode numbers from a skin -> real TMDb numbers

    routing_table = {
        'test_func':
            lambda **kwargs: test_func(),

        # Node Maker
        'make_node':
            lambda **kwargs: importmodule('tmdbhelper.lib.script.method.make_node', 'make_node')(**kwargs),

        # Kodi Utils
        'split_value':
            lambda **kwargs: importmodule('tmdbhelper.lib.script.method.kodi_utils', 'split_value')(**kwargs),
        'kodi_setting':
            lambda **kwargs: importmodule('tmdbhelper.lib.script.method.kodi_utils', 'kodi_setting')(**kwargs),

        # ItemBuilder Details
        'manage_artwork':
            lambda **kwargs: importmodule('tmdbhelper.lib.script.method.itembuilder', 'manage_artwork')(**kwargs),
        'select_artwork':
            lambda **kwargs: importmodule('tmdbhelper.lib.script.method.itembuilder', 'select_artwork')(**kwargs),
        'refresh_details':
            lambda **kwargs: importmodule('tmdbhelper.lib.script.method.itembuilder', 'refresh_details')(**kwargs),

        # Context Menu
        'related_lists':
            lambda **kwargs: importmodule('tmdbhelper.lib.script.method.context_menu', 'related_lists')(**kwargs),

        # TMDb Utils
        'sync_tmdb':
            lambda **kwargs: importmodule('tmdbhelper.lib.script.method.tmdb', 'sync_tmdb')(**kwargs),

        # Trakt Utils
        'like_list':
            lambda **kwargs: importmodule('tmdbhelper.lib.script.method.trakt', 'like_list')(**kwargs),
        'delete_list':
            lambda **kwargs: importmodule('tmdbhelper.lib.script.method.trakt', 'delete_list')(**kwargs),
        'rename_list':
            lambda **kwargs: importmodule('tmdbhelper.lib.script.method.trakt', 'rename_list')(**kwargs),
        'sync_trakt':
            lambda **kwargs: importmodule('tmdbhelper.lib.script.method.trakt', 'sync_trakt')(**kwargs),
        'genre_current_list':
            lambda **kwargs: importmodule('tmdbhelper.lib.items.listgenre', 'genre_current_list')(**kwargs),
        'genre_widget_row':
            lambda **kwargs: importmodule('tmdbhelper.lib.items.listgenre', 'genre_widget_row')(**kwargs),
        'sort_current_list':
            lambda **kwargs: importmodule('tmdbhelper.lib.items.listsort', 'sort_current_list')(**kwargs),
        'sort_widget_row':
            lambda **kwargs: importmodule('tmdbhelper.lib.items.listsort', 'sort_widget_row')(**kwargs),
        'sort_list':
            lambda **kwargs: importmodule('tmdbhelper.lib.script.method.trakt', 'sort_list')(**kwargs),
        'refresh_trakt_sync':
            lambda **kwargs: importmodule('tmdbhelper.lib.script.method.trakt', 'refresh_trakt_sync')(**kwargs),
        'get_trakt_stats':
            lambda **kwargs: importmodule('tmdbhelper.lib.script.method.trakt', 'get_stats')(**kwargs),
        'authenticate_trakt':
            lambda **kwargs: importmodule('tmdbhelper.lib.api.trakt.api', 'TraktAPI')(force=True),
        'revoke_trakt':
            lambda **kwargs: importmodule('tmdbhelper.lib.api.trakt.api', 'TraktAPI')().logout(),
        'account_info_trakt':
            lambda **kwargs: importmodule('tmdbhelper.lib.script.method.account_info', 'trakt_account_info')(**kwargs),

        # MDBList Utils
        'sync_mdblist':
            lambda **kwargs: importmodule('tmdbhelper.lib.script.method.mdblist', 'sync_mdblist')(**kwargs),
        'authenticate_mdblist':
            lambda **kwargs: importmodule('tmdbhelper.lib.api.mdblist.api', 'MDbList')().login(),
        'revoke_mdblist':
            lambda **kwargs: importmodule('tmdbhelper.lib.api.mdblist.api', 'MDbList')().logout(),
        'account_info_mdblist':
            lambda **kwargs: importmodule('tmdbhelper.lib.script.method.account_info', 'mdblist_account_info')(**kwargs),

        # Simkl Utils
        'sync_simkl':
            lambda **kwargs: importmodule('tmdbhelper.lib.script.method.simkl', 'sync_simkl')(**kwargs),
        'authenticate_simkl':
            lambda **kwargs: importmodule('tmdbhelper.lib.api.simkl.api', 'SimklAPI')().login(),
        'revoke_simkl':
            lambda **kwargs: importmodule('tmdbhelper.lib.api.simkl.api', 'SimklAPI')().logout(),
        'account_info_simkl':
            lambda **kwargs: importmodule('tmdbhelper.lib.script.method.account_info', 'simkl_account_info')(**kwargs),

        # Sync menu of whichever services are signed in (skin buttons)
        'sync_services':
            lambda **kwargs: importmodule('tmdbhelper.lib.script.method.sync_services', 'sync_services')(**kwargs),

        # WeTrakr Utils
        'sync_wetrakr':
            lambda **kwargs: importmodule('tmdbhelper.lib.script.method.wetrakr', 'sync_wetrakr')(**kwargs),
        'authenticate_wetrakr':
            lambda **kwargs: importmodule('tmdbhelper.lib.api.wetrakr.api', 'WeTrakrAPI')().login(),
        'revoke_wetrakr':
            lambda **kwargs: importmodule('tmdbhelper.lib.api.wetrakr.api', 'WeTrakrAPI')().logout(),
        'account_info_wetrakr':
            lambda **kwargs: importmodule('tmdbhelper.lib.script.method.account_info', 'wetrakr_account_info')(**kwargs),

        # Image Functions
        'blur_image':
            lambda **kwargs: importmodule('tmdbhelper.lib.script.method.image_functions', 'blur_image')(**kwargs),
        'image_colors':
            lambda **kwargs: importmodule('tmdbhelper.lib.script.method.image_functions', 'image_colors')(**kwargs),

        # User Configuration
        'provider_allowlist':
            lambda **kwargs: importmodule('tmdbhelper.lib.script.method.settings', 'configure_provider_allowlist')(),

        # Player Configuration
        'play':
            lambda **kwargs: importmodule('tmdbhelper.lib.script.method.players', 'play_external')(**kwargs),
        'play_using':
            lambda **kwargs: importmodule('tmdbhelper.lib.script.method.players', 'play_using')(**kwargs),
        'update_players':
            lambda **kwargs: importmodule('tmdbhelper.lib.script.method.players', 'update_players')(),
        'install_players':
            lambda **kwargs: importmodule('tmdbhelper.lib.script.method.players', 'install_players')(),
        'set_defaultplayer':
            lambda **kwargs: importmodule('tmdbhelper.lib.script.method.players', 'set_defaultplayer')(**kwargs),
        'set_chosenplayer':
            lambda **kwargs: importmodule('tmdbhelper.lib.script.method.players', 'set_chosenplayer')(**kwargs),
        'configure_players':
            lambda **kwargs: importmodule('tmdbhelper.lib.player.configure', 'configure_players')(**kwargs),

        # Library Integration
        'add_to_library':
            lambda **kwargs: importmodule('tmdbhelper.lib.script.method.library', 'add_to_library')(**kwargs),
        'user_list':
            lambda **kwargs: importmodule('tmdbhelper.lib.script.method.library', 'add_user_list')(**kwargs),
        'library_autoupdate':
            lambda **kwargs: importmodule('tmdbhelper.lib.script.method.library', 'run_autoupdate')(**kwargs),
        'monitor_userlist':
            lambda **kwargs: importmodule('tmdbhelper.lib.update.userlist', 'monitor_userlist')(),

        # Window Management
        'add_path':
            lambda **kwargs: importmodule('tmdbhelper.lib.window.manager', 'WindowManager')(**kwargs).router(),
        'add_query':
            lambda **kwargs: importmodule('tmdbhelper.lib.window.manager', 'WindowManager')(**kwargs).router(),
        'close_dialog':
            lambda **kwargs: importmodule('tmdbhelper.lib.window.manager', 'WindowManager')(**kwargs).router(),
        'reset_path':
            lambda **kwargs: importmodule('tmdbhelper.lib.window.manager', 'WindowManager')(**kwargs).router(),
        'call_id':
            lambda **kwargs: importmodule('tmdbhelper.lib.window.manager', 'WindowManager')(**kwargs).router(),
        'call_path':
            lambda **kwargs: importmodule('tmdbhelper.lib.window.manager', 'WindowManager')(**kwargs).router(),
        'call_update':
            lambda **kwargs: importmodule('tmdbhelper.lib.window.manager', 'WindowManager')(**kwargs).router(),
        'recommendations':
            lambda **kwargs: importmodule('tmdbhelper.lib.window.recommendations', 'WindowRecommendationsManager')(**kwargs).router(),
        'wikipedia':
            lambda **kwargs: importmodule('tmdbhelper.lib.script.method.kodi_utils', 'do_wikipedia_gui')(**kwargs),

        # Maintenance and Logging
        'log_request':
            lambda **kwargs: importmodule('tmdbhelper.lib.script.method.logging', 'log_request')(**kwargs),
        'log_sync':
            lambda **kwargs: importmodule('tmdbhelper.lib.script.method.logging', 'log_sync')(**kwargs),
        'delete_cache':
            lambda **kwargs: importmodule('tmdbhelper.lib.script.method.maintenance', 'delete_cache')(**kwargs),
        'recache_kodidb':
            lambda **kwargs: importmodule('tmdbhelper.lib.script.method.maintenance', 'recache_kodidb')(),
        'toggle_reuselanguageinvoker':
            lambda **kwargs: importmodule('tmdbhelper.lib.script.method.maintenance', 'toggle_reuselanguageinvoker')(),
        'build_awards':
            lambda **kwargs: importmodule('tmdbhelper.lib.script.method.build_awards', 'build_awards')(**kwargs),
        'restart_service':
            lambda **kwargs: importmodule('tmdbhelper.lib.monitor.service', 'restart_service_monitor')(),

        # Settings Backup / Restore (Item 9)
        'backup_settings':
            lambda **kwargs: importmodule('tmdbhelper.lib.script.method.backup_restore', 'backup_settings')(),
        'restore_settings':
            lambda **kwargs: importmodule('tmdbhelper.lib.script.method.backup_restore', 'restore_settings')(),
    }

    def router(self):
        if not self.params:
            return
        routes_available = set(self.routing_table.keys())
        params_given = set(self.params.keys())
        route_taken = set.intersection(routes_available, params_given).pop()
        kodi_log(['lib.script.router - route_taken\t', route_taken], 0)
        if not self.params.get('from_settings'):  # only the settings buttons pass it: the context menu, skins and wizards do not open the settings
            return self.routing_table[route_taken](**self.params)
        if route_taken == 'toggle_reuselanguageinvoker':  # the one button here whose setting id is not its route
            self.routing_table[route_taken](**self.params)
            return _reopen_settings('reuselanguageinvoker_toggle')
        token_before = _account_token(route_taken.rsplit('_', 1)[1])
        self.routing_table[route_taken](**self.params)
        _reopen_account_settings(route_taken, token_before)
