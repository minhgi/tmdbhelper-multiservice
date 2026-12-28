# Module: default
# Author: jurialmunkey
# License: GPL v.3 https://www.gnu.org/copyleft/gpl.html
from tmdbhelper.lib.addon.plugin import get_setting, fresh_settings


# Every switch of Settings > Other > Context menu. Read from a newly loaded settings object: with the interpreter reused the long-lived one
# keeps the value from before a save. Saved widgets and search lists hold the built menu, so these are also in their cache key and floor.
CONTEXT_MENU_SWITCHES = (
    'contextmenu_select_player', 'contextmenu_choose_default_player', 'contextmenu_related_lists', 'contextmenu_sync_trakt',
    'contextmenu_sync_mdblist', 'contextmenu_sync_simkl', 'contextmenu_sync_wetrakr', 'contextmenu_sync_tmdb',
    'contextmenu_manage_artwork', 'contextmenu_refresh_details', 'contextmenu_add_to_library', 'contextmenu_make_node',
    'contextmenu_show_genre', 'contextmenu_show_sort_by')


def menu_switch(setting, switches=None):
    """ switches: a list build's dict, filled with every switch on the first use so one settings object serves the whole list """
    switches = {} if switches is None else switches
    if setting not in switches:
        with fresh_settings():
            switches.update({i: get_setting(i) for i in CONTEXT_MENU_SWITCHES})
    return switches[setting]


def menu_switches_off():
    """ The switches that are off, for a cache key; empty while all are on, so those keys stay as they were """
    with fresh_settings():
        return ','.join(i[len('contextmenu_'):] for i in CONTEXT_MENU_SWITCHES if not get_setting(i))


CONTEXT_MENU_ITEMS = {
    # Browse Lists
    '$ADDON[plugin.video.themoviedb.helper 32235]': {
        'command': 'RunScript(plugin.video.themoviedb.helper,related_lists,{})',
        'setting': 'contextmenu_related_lists',
        'episode': {'tmdb_type': 'tv', 'tmdb_id': '{tmdb_id}', 'season': '{season}', 'episode': '{episode}'},
        'other': {'tmdb_type': '{tmdb_type}', 'tmdb_id': '{tmdb_id}'}
    },
    # Trakt Options
    '$ADDON[plugin.video.themoviedb.helper 32295]': {
        'command': 'RunScript(plugin.video.themoviedb.helper,sync_trakt,{})',
        'setting': 'contextmenu_sync_trakt',
        'service_gate': 'service_trakt',
        'season': {'tmdb_type': 'tv', 'tmdb_id': '{tmdb_id}', 'season': '{season}'},
        'episode': {'tmdb_type': 'tv', 'tmdb_id': '{tmdb_id}', 'season': '{season}', 'episode': '{episode}'},
        'other': {'tmdb_type': '{tmdb_type}', 'tmdb_id': '{tmdb_id}'}
    },
    # MDBList Options
    '$ADDON[plugin.video.themoviedb.helper 32546]': {
        'command': 'RunScript(plugin.video.themoviedb.helper,sync_mdblist,{})',
        'setting': 'contextmenu_sync_mdblist',
        'service_gate': 'service_mdblist',
        'season': {'tmdb_type': 'tv', 'tmdb_id': '{tmdb_id}', 'season': '{season}'},
        'episode': {'tmdb_type': 'tv', 'tmdb_id': '{tmdb_id}', 'season': '{season}', 'episode': '{episode}'},
        'other': {'tmdb_type': '{tmdb_type}', 'tmdb_id': '{tmdb_id}'}
    },
    # Simkl Options
    '$ADDON[plugin.video.themoviedb.helper 32557]': {
        'command': 'RunScript(plugin.video.themoviedb.helper,sync_simkl,{})',
        'setting': 'contextmenu_sync_simkl',
        'service_gate': 'service_simkl',
        'season': {'tmdb_type': 'tv', 'tmdb_id': '{tmdb_id}', 'season': '{season}'},
        'episode': {'tmdb_type': 'tv', 'tmdb_id': '{tmdb_id}', 'season': '{season}', 'episode': '{episode}'},
        'other': {'tmdb_type': '{tmdb_type}', 'tmdb_id': '{tmdb_id}'}
    },
    # WeTrakr Options
    '$ADDON[plugin.video.themoviedb.helper 32824]': {
        'command': 'RunScript(plugin.video.themoviedb.helper,sync_wetrakr,{})',
        'setting': 'contextmenu_sync_wetrakr',
        'service_gate': 'service_wetrakr',
        'season': {'tmdb_type': 'tv', 'tmdb_id': '{tmdb_id}', 'season': '{season}'},
        'episode': {'tmdb_type': 'tv', 'tmdb_id': '{tmdb_id}', 'season': '{season}', 'episode': '{episode}'},
        'other': {'tmdb_type': '{tmdb_type}', 'tmdb_id': '{tmdb_id}'}
    },
    # TMDb User Options
    '$ADDON[plugin.video.themoviedb.helper 32522]': {
        'command': 'RunScript(plugin.video.themoviedb.helper,sync_tmdb,{})',
        'setting': 'contextmenu_sync_tmdb',
        'episode': {'tmdb_type': '{tmdb_type}', 'tmdb_id': '{tmdb_id}', 'season': '{season}', 'episode': '{episode}'},
        'other': {'tmdb_type': '{tmdb_type}', 'tmdb_id': '{tmdb_id}'}
    },
    # Manage Artwork
    '$ADDON[plugin.video.themoviedb.helper 32222]': {
        'command': 'RunScript(plugin.video.themoviedb.helper,manage_artwork,{})',
        'setting': 'contextmenu_manage_artwork',
        'movie': {'tmdb_type': 'movie', 'tmdb_id': '{tmdb_id}'},
        'tvshow': {'tmdb_type': 'tv', 'tmdb_id': '{tmdb_id}'},
        'season': {'tmdb_type': 'tv', 'tmdb_id': '{tmdb_id}', 'season': '{season}'},
        'episode': {'tmdb_type': 'tv', 'tmdb_id': '{tmdb_id}', 'season': '{season}'},
        'set': {'tmdb_type': 'collection', 'tmdb_id': '{tmdb_id}'}
    },
    # Refresh Details
    '$ADDON[plugin.video.themoviedb.helper 32233]': {
        'command': 'RunScript(plugin.video.themoviedb.helper,refresh_details,{})',
        'setting': 'contextmenu_refresh_details',
        'episode': {'tmdb_type': 'tv', 'tmdb_id': '{tmdb_id}', 'season': '{season}', 'episode': '{episode}'},
        'season': {'tmdb_type': 'tv', 'tmdb_id': '{tmdb_id}', 'season': '{season}'},
        'other': {'tmdb_type': '{tmdb_type}', 'tmdb_id': '{tmdb_id}'}
    },
    # Add to Library
    '$LOCALIZE[20444]': {
        'command': 'RunScript(plugin.video.themoviedb.helper,add_to_library,{})',
        'setting': 'contextmenu_add_to_library',
        'movie': {'tmdb_type': '{tmdb_type}', 'tmdb_id': '{tmdb_id}'},
        'tvshow': {'tmdb_type': '{tmdb_type}', 'tmdb_id': '{tmdb_id}'},
        'season': {'tmdb_type': '{tmdb_type}', 'tmdb_id': '{tmdb_id}'},
        'episode': {'tmdb_type': '{tmdb_type}', 'tmdb_id': '{tmdb_id}'}
    }

}


def add_sort_menu(li, command, genre_command=''):
    """ 'Genre' and 'Sort by', in that order, just below the watch service entries (Trakt Options and so on), or at the end
    when none is shown. Each has its own switch """
    from tmdbhelper.lib.items.listsort import MEDIATYPES, STRING_MENU
    mediatype = li.infolabels.get('mediatype')
    if mediatype not in MEDIATYPES:
        return
    entries = []
    if genre_command and mediatype in ('movie', 'tvshow') and menu_switch('contextmenu_show_genre', li.menu_switches):
        entries.append(('$LOCALIZE[515]', genre_command))
    if command and menu_switch('contextmenu_show_sort_by', li.menu_switches):
        entries.append((f'$ADDON[plugin.video.themoviedb.helper {STRING_MENU}]', command))
    after = [n for n, (_, i) in enumerate(li.context_menu) if ',sync_' in i]
    x = after[-1] + 1 if after else len(li.context_menu)
    li.context_menu[x:x] = entries


class ContextMenu():
    """ Builds a context menu for a listitem based upon a definition of formattable keys
    If context params have format key in self.info but it is empty then item isn't built
    Context menu builds only for specified mediatypes (use other for all others)
    """

    def __init__(self, listitem):
        self._li = listitem
        self.info = {
            'ftv_id': self._li.ftv_id,
            'tmdb_id': self._li.tmdb_id,
            'tmdb_type': self._li.tmdb_type,
            'trakt_type': self._li.trakt_type,
            'season': self._li.season,
            'episode': self._li.episode,
        }
        self.mediatype = self._li.infolabels.get('mediatype')
        switches = getattr(listitem, 'menu_switches', None)  # a calendar's show header has none
        self.switches = {} if switches is None else switches

    def get(self, context=None):
        context = context or CONTEXT_MENU_ITEMS
        return [(name, str(item)) for name, item in (
            (name, self._build_item(mediatypes)) for name, mediatypes in context.items()) if item]

    def _build_item(self, mediatypes):
        params_def = mediatypes.get(self.mediatype, mediatypes.get('other'))
        router_def = mediatypes.get('command')
        if not params_def or not router_def:
            return

        if not menu_switch(mediatypes['setting'], self.switches):
            return
        if mediatypes.get('service_gate') and not get_setting(mediatypes['service_gate']):
            return

        item = {}
        for k, v in params_def.items():
            try:  # Need to try accept in case hard-coded int/bool etc.
                value = v.format(**self.info)
            except AttributeError:
                value = v
            if value in ['None', '', None]:
                return  # Don't create a context item if we don't have a formatter value
            item[k] = value

        router_str = ','.join([f'{k}={v}' for k, v in item.items()])
        return router_def.format(router_str)
