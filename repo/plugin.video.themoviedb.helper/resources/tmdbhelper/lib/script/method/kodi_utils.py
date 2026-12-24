# Module: default
# Author: jurialmunkey
# License: GPL v.3 https://www.gnu.org/copyleft/gpl.html


def _reload_bingie_hub_widgets(timestamp):
    """Cycle the reload= token in Titan Bingie Mod hub widget path skin strings.
    Changing Skin.String(key) causes CDirectoryProvider to re-evaluate <content>
    and re-fetch the widget when the hub window is next rendered — so the badge
    appears as soon as the user returns from the context menu, without navigating away."""
    import re
    import xbmc
    _HUB_NAMES = (
        'movies', 'tvshows', 'new', 'mycustom', 'mylist', 'mycustomlist',
        'pvr', 'categories', 'something', 'category2', 'myhub',
    )
    _SLOT_IDS = ('510', '520', '530', '540', '550', '560', '570', '580')
    for hub in _HUB_NAMES:
        for slot in _SLOT_IDS:
            key = f'bingiehub-{hub}-{slot}.path'
            current = xbmc.getInfoLabel(f'Skin.String({key})')
            if not current or 'plugin.video.themoviedb.helper' not in current:
                continue
            new_url = re.sub(r'&reload=[^&]*', '', current)
            xbmc.executebuiltin(f'Skin.SetString({key},{new_url}&reload={timestamp})')


def reload_widgets(soft=False, invalidate=True, bridge=True, keep_lists=False, shows=None, titles=None):
    """soft=True: a background sync changed data (the widget cache may be served stale while the service rebuilds it).
    invalidate=False: only nudge the skins to re-request (used by the widget warmer once its caches are fresh).
    bridge=False: this is not a change of the user's data, so Cross-Service Sync need not run (artwork choices).
    shows: a menu edit, the shows whose saved lists it can change (widget_cache.lists_scope); None = all.
    titles: the titles a change touched, for the home rows (widget_cache.title_scope); None = all rows."""
    """Set widget reload properties for both TMDbHelper and common skin property names.
    TMDbHelper uses TMDbHelper.Widgets.Reload (via jurialmunkey prefix).
    Many skins use their own property names (e.g. widgetreload-movies, widgetreload).
    Setting both ensures widgets actually re-fetch when Trakt data changes."""
    from tmdbhelper.lib.addon.tmdate import set_timestamp
    from jurialmunkey.window import get_property
    import xbmcgui
    import time
    if invalidate:  # first: on disk before any skin is told to ask again; it also holds for the saved rows after a restart
        try:
            from tmdbhelper.lib.items.widget_cache import note_row_change
            note_row_change(soft, titles)
        except Exception as exc:
            from tmdbhelper.lib.addon.logger import kodi_log
            kodi_log(f'WidgetCache: rows not told of the change: {exc}', 1)
    timestamp = f'{set_timestamp(0, True)}'
    get_property('Widgets.Reload', set_property=timestamp)
    home = xbmcgui.Window(10000)
    home.setProperty('widgetreload-movies', timestamp)
    home.setProperty('widgetreload-tvshows', timestamp)
    home.setProperty('widgetreload', timestamp)
    home.setProperty('widgetreload2', timestamp)
    # Invalidate widget directory cache so next request runs full pipeline
    if invalidate:
        home.setProperty('TMDbHelper.Widgets.LastInvalidated', str(time.time()))
        if not soft:
            home.setProperty('TMDbHelper.Widgets.HardInvalidated', str(time.time()))
        if not soft and not keep_lists:  # keep_lists: a stop or a settings change, the saved lists are handled by their own rules
            try:
                from tmdbhelper.lib.items.widget_cache import drop_eplists, persist_eplist_floor, persist_search_floor, note_search_change
                if shows is None:
                    home.setProperty('TMDbHelper.Widgets.ListsInvalidated', str(time.time()))
                    persist_eplist_floor()  # 7.5.153: saved episode lists from before this are not shown after a restart either
                    persist_search_floor()  # 7.5.154: may be another account or new artwork: saved searches go
                else:
                    drop_eplists(shows=shows)  # 7.5.168: an edit of one title: the other shows' lists stay
                    note_search_change()  # 7.5.170: saved searches stay and are refreshed
            except Exception:
                home.setProperty('TMDbHelper.Widgets.ListsInvalidated', str(time.time()))
    _reload_bingie_hub_widgets(timestamp)
    if invalidate and not soft and bridge:
        from tmdbhelper.lib.monitor.bridge_trigger import request_run
        request_run()   # a change was made in Kodi: Cross-Service Sync runs shortly (setting cross_sync_dynamic)


def container_refresh(shows=None, titles=None):
    from tmdbhelper.lib.addon.plugin import executebuiltin
    executebuiltin('Container.Refresh')
    reload_widgets(shows=shows, titles=titles)


def split_value(split_value, separator=None, **kwargs):
    """ Split string values and output to window properties """
    from jurialmunkey.window import get_property
    if not split_value:
        return
    v = f'{split_value}'
    s = separator or ' / '
    p = kwargs.get("property") or "TMDbHelper.Split"
    for x, i in enumerate(v.split(s)):
        get_property(f'{p}.{x}', set_property=i, prefix=-1)


def kodi_setting(kodi_setting, **kwargs):
    """ Get Kodi setting value and output to window property """
    from tmdbhelper.lib.api.kodi.rpc import get_jsonrpc
    from jurialmunkey.window import get_property
    method = "Settings.GetSettingValue"
    params = {"setting": kodi_setting}
    response = get_jsonrpc(method, params)
    get_property(
        name=kwargs.get('property') or 'KodiSetting',
        set_property=f'{response.get("result", {}).get("value", "")}')


def do_wikipedia_gui(wikipedia, tmdb_type=None, **kwargs):
    """ Reroutes to wikipedia script: Included for legacy purposes """
    from xbmc import executebuiltin
    from tmdbhelper.lib.addon.plugin import get_language
    language = get_language()[:2]
    cmd = f'script.wikipedia,wikipedia={wikipedia},xml_file=script-tmdbhelper-wikipedia.xml'
    if tmdb_type:
        cmd = f'{cmd},tmdb_type={tmdb_type}'
    if language:
        cmd = f'{cmd},language={language}'
    executebuiltin(f'RunScript({cmd})')
