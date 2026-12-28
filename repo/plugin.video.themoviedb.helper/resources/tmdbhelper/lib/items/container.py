from tmdbhelper.lib.files.ftools import cached_property
from jurialmunkey.parser import try_int, boolean
from tmdbhelper.lib.addon.consts import NO_UNAIRED_LABEL, NO_UNAIRED_CHECK, REMOVE_EPISODE_COUNT
from tmdbhelper.lib.addon.plugin import get_setting, executebuiltin, get_localized, get_condvisibility
from tmdbhelper.lib.items.context import menu_switch
from tmdbhelper.lib.api.contains import CommonContainerAPIs
from tmdbhelper.lib.addon.logger import TimerList, kodi_log
from tmdbhelper.lib.items.season_layout_display import SeasonLayoutDisplay

# Menus that are deliberately blank for now: the container is finished with no items so Kodi opens an empty list
BLANK_MENUS = ('dir_mdblist_progress', 'trakt_history_stats')

# Lists where "nothing found" is a normal answer (an episode TMDb has no crew credits for): the container is finished with
# no items, so Kodi opens an empty list instead of logging "GetDirectory - Error getting" and the user gets no "empty" popup.
# Kept apart from BLANK_MENUS, which also keeps these lists out of the widget / skin row cache (widget_cache.cacheable_info).
EMPTY_FINISHED = ('crew',)

# In Progress lists whose shows open the seasons list, and the service whose watched data decides what that list hides
# Lists of your own that Hide watched items also applies to while browsing them (7.5.59; widgets always did): the Trakt and MDBList lists you made, the
# MDBList Watchlist and Collection, Simkl and WeTrakr Plan to Watch. The Trakt Watchlist and Collection, history and every Watched / Completed / Dropped list
# keep showing watched titles (as in Seren).
HIDE_IN_LISTS = ('trakt_userlist', 'mdblist_userlist', 'mdblist_watchlist', 'mdblist_collection', 'simkl_plantowatch', 'wetrakr_plantowatch')

HIDE_SOURCES = {'trakt_inprogress': 'trakt', 'mdblist_upnext': 'mdblist', 'simkl_upnext': 'simkl', 'wetrakr_upnext': 'wetrakr'}

# Lists that always leave out an episode with a future air date, whatever "Hide unaired episodes" says: Trakt's Next Up names the show's
# next episode even when it airs later (A Tale of the Secret Saint E8 on 11/21 while E7 was the last aired), which is nothing to watch
# yet; MDBList and Simkl Next Up already skip such an episode. Only an episode that HAS a future date is left out, never one without a date.
HIDE_UNAIRED_ALWAYS = ('trakt_nextepisodes',)

# Rows that ask for typing or act (an empty result there is a cancelled prompt or an action, not an empty list)
EMPTY_NO_NOTICE = (
    'dir_calendar_window', 'dir_calendar_shows_window', 'dir_custom_node', 'dir_discover', 'dir_multisearch', 'dir_search', 'dir_settings', 'dir_tools_action',
    'mdblist_searchlists', 'mdblist_userlists', 'random_genres', 'random_keyword', 'trakt_searchlists', 'trakt_userlists')

# The lists a title can be taken off: only these stay open with a "Nothing here yet" row when empty (7.5.111). Others still go back, so a
# cancelled keyboard or picker (search, discover, Asian search, ...) never leaves the user on an empty page.
ACCOUNT_LIST_PREFIXES = ('trakt_', 'mdblist_', 'simkl_', 'wetrakr_', 'tmdb_v4_')

# The watch services with a switch (Settings > Accounts, service_<name>): their menus are dir_<name>[_...], their lists <name>_...
SWITCHED_SERVICES = ('trakt', 'mdblist', 'simkl', 'wetrakr')


""" Lazyimports
from tmdbhelper.lib.items.kodi import KodiDb
"""


TOP_UP_PAGES = 10  # a genre page that comes up short: at most this many following pages,
TOP_UP_TITLES = 400  # this many titles looked at,
TOP_UP_SECONDS = 6  # and no further page started after this long


EPLIST_PREWARM_WAIT = 0.8  # seconds without another episode list request before a neighbouring season is built


class ContainerDirectoryCommon(CommonContainerAPIs):
    def __init__(self, handle, paramstring, **kwargs):
        # Log Settings
        self.log_timers = get_setting('timer_reports')
        self.timer_lists = {}

        # plugin:// params configuration
        self.handle = handle  # plugin:// handle
        self.paramstring = paramstring  # plugin://plugin.video.themoviedb.helper?paramstring
        self.params = kwargs  # paramstring dictionary
        from tmdbhelper.lib.items.listsort import apply as apply_list_sort, get_options, row_id, row_choice, shown_media, shown_remembered
        self.row_build = None  # True: built by the service for the skin-row cache (always a single page)
        self.plain_row = None  # (address, params) of a row built in a picked sort
        self.row_id = ''  # set for a list that can be sorted: what a widget row's Sort by is kept under
        as_row = False  # a widget / skin row built in the sort picked on it (7.5.207)
        from tmdbhelper.lib.items.listgenre import row_choice as genre_row_choice, list_choice as genre_list_choice, is_asked
        if get_options(kwargs):
            self.row_id = row_id(kwargs)  # before apply() changes sort_by
            key = row_choice(kwargs) if handle != -1 else None  # the service builds exactly the address it is given
            genre = genre_row_choice(kwargs) if handle != -1 else ''
            if (key or genre) and not get_condvisibility('Window.IsVisible(MyVideoNav.xml)') and (self.is_widget or self.is_skin_row):
                if key:
                    kwargs['list_sort'] = key  # is_skin_row was asked first: it compares the plain address with the skin's rows
                    self.paramstring = f'{paramstring}&list_sort={key}'
                if genre:
                    kwargs['list_genre'] = genre
                    self.paramstring = f'{self.paramstring}&list_genre={genre}'
                as_row = True
        elif is_asked(kwargs) and handle != -1:  # an anime / Asian drama row is built in its Genre, under its own address
            genre = genre_row_choice(kwargs)
            if genre and not get_condvisibility('Window.IsVisible(MyVideoNav.xml)') and self.shown_as_row:
                kwargs['list_genre'] = genre
                self.paramstring = f'{paramstring}&list_genre={genre}'
                as_row = True
        if as_row:
            self.plain_row = (paramstring, {k: v for k, v in kwargs.items() if k not in ('list_sort', 'list_genre')})  # before apply()
        # a list sorted and filtered as it is shown. A copy: get_tmdb_id() changes a collection's tmdb_type later
        self.title_list = dict(kwargs) if shown_media(kwargs) else None
        self.show_row_id = row_id({k: v for k, v in kwargs.items() if k != 'page'}) if self.title_list else ''  # what its row's picks are kept under
        picked = bool(kwargs.get('list_sort'))  # apply() runs either way: it also clears the last list's sort on this thread
        self.update_listing = False  # endOfDirectory(updateListing=) set True to replace current path
        if handle != -1 and not as_row:
            from tmdbhelper.lib.items.listsort import take_replace
            self.update_listing = take_replace(kwargs)  # asked of the address as it is, before a remembered pick is added
        if self.opened_list:
            from tmdbhelper.lib.items.listsort import note_opened
            note_opened(paramstring)
        browsing = handle != -1 and not boolean(kwargs.get('widget', False)) and get_condvisibility('Window.IsVisible(MyVideoNav.xml)')
        used = apply_list_sort(kwargs, browsing=browsing)
        genre_browsing = browsing
        if self.title_list:
            opened = browsing and self.opened_list  # never a row of the information dialog in front of a list
            if opened:
                used = shown_remembered(self.title_list)
                if used:
                    kwargs['list_sort'] = self.title_list['list_sort'] = used
            if not is_asked(kwargs):
                genre_browsing = opened
        self.genre = genre_list_choice(kwargs, genre_browsing) if get_options(kwargs) or is_asked(kwargs) or self.title_list else ''
        genre_remembered = bool(self.genre) and not kwargs.get('list_genre')
        if self.genre:
            kwargs['list_genre'] = self.genre  # the Next page tile takes it along
        self.sort_remembered = bool(used) and not picked or genre_remembered  # the path does not name the pick, so no saved copy of the page
        self.parent_params = self.params.copy()  # TODO: CLEANUP
        self.filters = {
            'filter_key': self.params.get('filter_key', None),
            'filter_value': self.params.get('filter_value', None),
            'filter_operator': self.params.get('filter_operator', None),
            'exclude_key': self.params.get('exclude_key', None),
            'exclude_value': self.params.get('exclude_value', None),
            'exclude_operator': self.params.get('exclude_operator', None)
        }

        # endOfDirectory
        self.cache_to_disc = True  # endOfDirectory(cacheToDisc=) False: Kodi keeps no saved copy of the page (menus, GitHub issue #13)
        if (kwargs.get('list_sort') or kwargs.get('list_genre')) and not str(kwargs.get('info')).startswith('random_'):  # a random list keeps its saved page, so Back does not draw another set
            self.cache_to_disc = False  # a picked sort is never a saved page: the add-on must run to take its place in the history
        self.plugin_category = ''  # Container.PluginCategory / ListItem.Property(widget)
        self.container_content = ''  # Container.Content({})
        self.empty_quiet = False  # a list that has nothing to look up (a person list with no person id): finish it empty, no TMDb request and no popup (7.0.118)
        self.container_update = ''  # Add path to call Containr.Update({}) at end of directory
        self.container_refresh = False  # True call Container.Refresh at end of directory
        self.library = None  # TODO: FIX -- Currently broken -- SetInfo(library, info)
        self.show_old_ok = False  # True for a list on screen that may show old data and fetch the new afterwards
        self._ib_built = None
        self._old_list_api = None
        self.sort_methods = []  # List of kwargs dictionaries [{'sortMethod': SORT_METHOD_UNSORTED}]
        self.sort_by_dbid = False
        self._built_at = 0  # 7.5.151: time the build of this list started (the WatchStamp of a list Kodi keeps for Back)

        # KodiDB
        self.kodi_db = None
        self.thumb_override = 0

    @cached_property
    def is_fanarttv(self):
        return self.params.get('fanarttv', '').lower()

    @cached_property
    def is_widget(self):
        return boolean(self.params.get('widget', False))

    @cached_property
    def is_skin_row(self):
        """A plain list the active skin shows as a row (a hub row, a banner), opened by the skin and not from the
        library window: cached like a widget. Everything else (show all, details lists, searches) is built as before."""
        if self.row_build is not None:
            return self.row_build
        if self.is_widget or get_condvisibility('Window.IsVisible(MyVideoNav.xml)'):
            return False
        from tmdbhelper.lib.items.widget_cache import is_skin_row
        return is_skin_row(self.paramstring, self.params.get('info'))

    @cached_property
    def is_eplist_cache(self):
        """A season's episode list, or (7.5.131) a show's season list, opened by Kodi or the skin: saved for a short time (widget_cache, "Episode list cache")."""
        if self.handle == -1 or self.is_widget or self.is_skin_row:
            return False
        from tmdbhelper.lib.items.widget_cache import eplist_enabled, EPLIST_INFOS
        return self.params.get('info') in EPLIST_INFOS and eplist_enabled()

    @cached_property
    def is_search_cache(self):
        """A Bingie fastsearch request opened for real (not a background revalidation build): saved for a short
        time (widget_cache, "Search list cache")."""
        if self.handle == -1:
            return False
        from tmdbhelper.lib.items.widget_cache import search_enabled
        return self.is_fastsearch and search_enabled()

    @cached_property
    def is_cacheonly(self):
        return boolean(self.params.get('cacheonly', False))

    @cached_property
    def is_fastsearch(self):
        """7.5.140: opt-in for skins that search as you type (Bingie): skip work a search row does not need. Absent = unchanged."""
        return self.params.get('info') == 'search' and boolean(self.params.get('fastsearch', False))

    @cached_property
    def is_detailed(self):
        return boolean(self.params.get('detailed', False)) or self.params.get('info') == 'details'

    @cached_property
    def context_additions(self):
        if self.context_additions_make_node:
            return [(get_localized(32496), 'RunScript(plugin.video.themoviedb.helper,make_node)')]
        return []

    @cached_property
    def opened_on_other_skin(self):
        """ A list open in the Videos window on a skin other than Bingie. A widget=true address is always a home row """
        from tmdbhelper.lib.items.listsort import skin_has_menus
        if skin_has_menus() or self.is_widget or self.row_build or self.handle == -1:
            return False
        return bool(get_condvisibility('Window.IsVisible(MyVideoNav.xml)'))

    @cached_property
    def no_menus(self):
        """ Another skin's home screen: no Sort by and no Genre there """
        from tmdbhelper.lib.items.listsort import skin_has_menus
        return not skin_has_menus() and not self.opened_on_other_skin

    @cached_property
    def shown_as_row(self):
        """ A widget or skin row. A discover row is never a saved skin row, so there: anything opened outside the Videos window """
        if self.is_widget or self.row_build or self.is_skin_row:
            return True
        return self.params.get('info') == 'discover' and self.handle != -1 and not get_condvisibility('Window.IsVisible(MyVideoNav.xml)')

    @property
    def opened_list(self):
        """ A list open in the Videos window itself, not a row of the information dialog in front of one. Asked each time: a list
        opened from that dialog starts building while the dialog is still closing """
        return bool(self.handle != -1 and get_condvisibility('Window.IsVisible(MyVideoNav.xml) + !Window.IsVisible(movieinformation)'))

    @cached_property
    def _row_pick_applies(self):
        """ A row's saved picks are for its first page, shown as a widget or skin row """
        if not self.show_row_id or self.handle == -1 or self.params.get('page'):
            return False
        return bool(not get_condvisibility('Window.IsVisible(MyVideoNav.xml)') and self.shown_as_row)

    def _row_order(self):
        """ The sort of a list sorted as shown: from its address (or remembered), else the one saved for its row; '' as built """
        if not self.title_list:
            return ''
        from tmdbhelper.lib.items.listsort import ROW_ONLY_SORTS, row_only_choice
        key = self.title_list.get('list_sort')
        if key:
            return key if key in ROW_ONLY_SORTS else ''  # "default" ends here
        return (row_only_choice(self.show_row_id) or '') if self._row_pick_applies else ''

    def _row_genre(self):
        """ The genre of a list filtered as shown, the same way; '' to show all """
        if not self.title_list:
            return ''  # your own lists are filtered as they are built
        from tmdbhelper.lib.items.listgenre import saved_row, valid_key, is_asked
        if is_asked(self.title_list):
            return ''  # AniList or TMDb was asked for the genre
        if self.genre:
            return self.genre
        if self.title_list.get('list_genre') or not self._row_pick_applies:
            return ''
        key = saved_row(self.show_row_id)  # the id the menu saves under
        return key if key and valid_key(self.title_list, key) else ''

    def _menu_target(self):
        """ For a list that picks anew on every build, the address of the list it turned into; else '' """
        from tmdbhelper.lib.items.listsort import PICKS_ANEW
        if str(self.params.get('info')) not in PICKS_ANEW:
            return ''
        from urllib.parse import urlencode
        params = {k: v for k, v in self.parent_params.items() if v and k not in ('page', 'list_sort', 'list_genre')}
        params.setdefault('plugin_category', self.plugin_category)
        return urlencode(params) if params.get('info') else ''

    @cached_property
    def genre_menu(self):
        """ The command of the titles' Genre: where Sort by is """
        from tmdbhelper.lib.items.listgenre import allowed
        if self.no_menus or not self.sort_menu:
            return ''
        from urllib.parse import parse_qsl
        target = self._menu_target()
        if not allowed(dict(parse_qsl(target)) if target else self.title_list or self.params):
            return ''
        return self.sort_menu.replace('sort_widget_row', 'genre_widget_row', 1).replace('sort_current_list', 'genre_current_list', 1)

    @cached_property
    def sort_menu(self):
        """ The command of the titles' Sort by, '' for a list that cannot be sorted. A widget / skin row has its own """
        if self.no_menus:
            return ''
        if self.title_list:
            from tmdbhelper.lib.items.listsort import row_command, current_command
            if self.shown_as_row:
                if self.params.get('page') and not get_condvisibility('Window.IsVisible(MyVideoNav.xml)'):
                    return ''  # a row's later page: the pick is made on its first
                return row_command(self.show_row_id, self._menu_target())
            return current_command(self._menu_target()) if self.opened_list else ''
        if not self.row_id:
            return ''
        if self.is_widget or self.row_build or self.is_skin_row:
            from tmdbhelper.lib.items.listsort import row_command
            return row_command(self.row_id)
        return 'RunScript(plugin.video.themoviedb.helper,sort_current_list)'

    @cached_property
    def context_additions_make_node(self):
        return menu_switch('contextmenu_make_node', self.menu_switches) if not self.is_widget else False

    @cached_property
    def menu_switches(self):
        return {}  # filled by the first item that needs a context-menu switch (see ListItem._menu_switch)

    @cached_property
    def hide_watched(self):
        if self.is_widget or self.params.get('info') in HIDE_IN_LISTS:
            return get_setting('widgets_hidewatched')
        return bool(self.hide_source) and get_setting('widgets_hidewatched')  # a show opened from an In Progress widget row

    @cached_property
    def hide_source(self):
        """Service named by `hidewatched=` in the path: the In Progress widget a show was opened from (its show items carry it while
        Hide watched is on, its season items pass it on). The seasons and episodes lists then hide what THAT service has watched, not the
        highest of all three: MDBList / Simkl whole-show marks read a show Trakt lists as unfinished as fully watched."""
        source = (self.params.get('hidewatched') or '').lower()
        return source if source in HIDE_SOURCES.values() else None

    def _source_watched(self, li, playcounts):
        """Whether the hide source counts this season / episode as watched. Special folders (Up Next, Specials groups) are never hidden."""
        if li.infoproperties.get('specialseason'):
            return False
        count = playcounts[self.hide_source]
        if li.infolabels.get('mediatype') == 'season':
            total = try_int(li.infolabels.get('episode'))
            return bool(total) and count >= total
        return count > 0

    @cached_property
    def nodate_is_unaired(self):
        return get_setting('nodate_is_unaired')

    @cached_property
    def tmdb_cache_only(self):
        if self.is_cacheonly:  # cacheonly=true param overrides all other settings
            return True
        if not self.ftv_is_cache_only:  # fanarttv lookups require TMDb lookups for tvshow ID -- TODO: only force on tvshows
            return False
        if get_setting('tmdb_details'):  # user setting
            return False
        return True

    @cached_property
    def is_excluded(self):
        from tmdbhelper.lib.items.filters import is_excluded
        return is_excluded

    @cached_property
    def trakt_playdata(self):
        from tmdbhelper.lib.items.trakt import TraktPlayData
        return TraktPlayData(
            watchedindicators=get_setting('trakt_watchedindicators'),
            pauseplayprogress=get_setting('trakt_playprogress'),
            traktepisodetypes=get_setting('trakt_episodetypes'))

    @cached_property
    def mdblist_playdata(self):
        from tmdbhelper.lib.items.mdblist import MDbListPlayData
        return MDbListPlayData(
            watchedindicators=get_setting('mdblist_watchedindicators'),
            pauseplayprogress=get_setting('mdblist_playprogress'))

    @cached_property
    def simkl_playdata(self):
        from tmdbhelper.lib.items.simkl import SimklPlayData
        return SimklPlayData(
            watchedindicators=get_setting('simkl_watchedindicators'),
            pauseplayprogress=get_setting('simkl_playprogress'))

    @cached_property
    def wetrakr_playdata(self):
        from tmdbhelper.lib.items.wetrakr import WeTrakrPlayData
        return WeTrakrPlayData(
            watchedindicators=get_setting('wetrakr_watchedindicators'),
            pauseplayprogress=get_setting('wetrakr_playprogress'))

    @cached_property
    def ib(self):
        from tmdbhelper.lib.items.builder import ItemBuilder
        ib = self._ib_built = ItemBuilder(
            tmdb_api=self.tmdb_api, ftv_api=self.ftv_api, trakt_api=self.trakt_api, tvdb_art_api=self.tvdb_art_api,
            log_timers=self.log_timers, timer_lists=self.timer_lists, ftv_art_forced=self.is_fanarttv == 'true')
        ib.show_old = self.show_old_ok
        return ib

    @property
    def page_length(self):
        if self.is_widget or self.row_build or not get_condvisibility('Window.IsVisible(MyVideoNav.xml)'):
            return 1
        return get_setting('pagemulti_library', 'int')

    @cached_property
    def pagination(self):
        if not boolean(self.params.get('nextpage', True)):
            return False
        if self.is_widget and not get_setting('widgets_nextpage'):
            return False
        return True

    @property
    def ftv_is_cache_only(self):
        if self.is_cacheonly:  # cacheonly=true param overrides all other settings
            return True
        if self.is_fanarttv == 'true':
            return False
        if self.is_fanarttv == 'false':
            return True
        if self.is_widget and get_setting('widget_fanarttv_lookup'):  # user settings
            return False
        if not self.is_widget and get_setting('fanarttv_lookup'):  # user setting
            return False
        return True

    def get_kodi_database(self, tmdb_type):
        if not get_setting('local_db'):
            return
        with TimerList(self.timer_lists, 'get_kodi', log_threshold=0.05, logging=self.log_timers):
            from tmdbhelper.lib.items.kodi import KodiDb
            return KodiDb(tmdb_type)

    @cached_property
    def remove_unaired_object(self):
        return self.parent_params.get('info') not in NO_UNAIRED_CHECK

    @cached_property
    def format_unaired_labels(self):
        return self.parent_params.get('info') not in NO_UNAIRED_LABEL

    @cached_property
    def hide_unaired_always(self):
        return self.parent_params.get('info') in HIDE_UNAIRED_ALWAYS

    @staticmethod
    def is_future_dated_episode(li):
        """ An episode whose own premiered date is after today. No date means not known to be unaired, so it is kept. """
        from tmdbhelper.lib.addon.tmdate import is_unaired_timestamp
        premiered = li.infolabels.get('premiered')
        return li.infolabels.get('mediatype') == 'episode' and bool(premiered) and bool(is_unaired_timestamp(premiered, no_date=False))

    @cached_property
    def remove_episode_counts(self):
        return self.parent_params.get('info') in REMOVE_EPISODE_COUNT

    def make_item(self, li):
        if not li:
            return

        with TimerList(self.timer_lists, 'item_abc', log_threshold=0.05, logging=self.log_timers):

            # Remove episode counts for some types of lists (eg stars_in_tvshows) where API uses episode_count for appearances instead of totalepisodes
            if self.remove_episode_counts:
                li.infolabels.pop('episode', None)

            # Reformat ListItem.Label for episodes to match Kodi default 1x01.Title
            li.set_episode_label()

            # Check if unaired and either apply special formatting or hide item depending on user settings
            if self.format_unaired_labels and not li.infoproperties.get('specialseason'):
                is_unaired = li.is_unaired(no_date=self.nodate_is_unaired)
                if self.remove_unaired_object and is_unaired:
                    return
                if self.hide_unaired_always and self.is_future_dated_episode(li):
                    kodi_log(f'Next Up: {li.infolabels.get("tvshowtitle")} S{li.infolabels.get("season")}E{li.infolabels.get("episode")} left out, it airs {li.infolabels.get("premiered")}', 1)
                    return

            # Add details from Kodi library
            try:
                li.set_details(details=self.kodi_db.get_kodi_details(li), reverse=True)
            except AttributeError:
                pass

            # Filter out items that are excluded (done after adding Kodi details so can filter against them)
            if not li.next_page and self.is_excluded(li, is_listitem=True, **self.filters):
                return

        with TimerList(self.timer_lists, 'item_xyz', log_threshold=0.05, logging=self.log_timers):
            # Watched indicators — service-specific personal views use only their own service's data;
            # all other views use the union (max across all enabled services).
            _info = self.params.get('info') or ''
            trakt_raw = self.trakt_playdata.get_playcount(li)  # None = no Trakt data (service or watched indicators off)
            trakt_playcount = trakt_raw or 0
            mdb_playcount = self.mdblist_playdata.get_playcount(li) or 0
            simkl_playcount = self.simkl_playdata.get_playcount(li) or 0
            wetrakr_playcount = self.wetrakr_playdata.get_playcount(li) or 0
            if _info in ('mdblist_watchlist', 'mdblist_history', 'mdblist_upnext', 'mdblist_ondeck'):
                playcount = mdb_playcount
            elif _info in ('simkl_plantowatch', 'simkl_history', 'simkl_upnext', 'simkl_ondeck', 'simkl_watching', 'simkl_hold', 'simkl_dropped'):
                playcount = simkl_playcount
            elif _info in ('wetrakr_plantowatch', 'wetrakr_history', 'wetrakr_upnext', 'wetrakr_ondeck', 'wetrakr_watching', 'wetrakr_hold', 'wetrakr_dropped'):
                playcount = wetrakr_playcount
            elif _info == 'trakt_inprogress' and li.infolabels.get('mediatype') == 'tvshow' and trakt_raw is not None:
                # In Progress lists the shows Trakt says are unfinished (aired > watched). Taking the highest count of all services here
                # let MDBList / Simkl whole-show marks (every aired episode marked on one day) read "all watched", so Hide watched
                # dropped shows the list itself had just selected (8 of 13 on the test account)
                playcount = trakt_playcount
            elif _info == 'trakt_nextepisodes' and li.infolabels.get('mediatype') == 'episode' and trakt_raw is not None:
                # Next Up lists the episode Trakt itself names as the next one to watch. Taking the highest count of all services let an
                # MDBList / Simkl whole-show mark (every aired episode marked on one day) read it "watched", so Hide watched dropped the
                # episode the list had just selected (Bumpkin S2E1 on the test account)
                playcount = trakt_playcount
            else:
                playcount = max(trakt_playcount, mdb_playcount, simkl_playcount, wetrakr_playcount)
            li.set_playcount(playcount=playcount)
            if _info in ('mdblist_upnext', 'wetrakr_upnext') and li.infolabels.get('mediatype') == 'tvshow':
                li.infolabels['playcount'] = 0  # In Progress lists unfinished shows by the service's own history (WeTrakr: a paused episode); the local count (whole-show marks) can read "all watched" and Hide watched would drop the row
            if self.hide_watched and self.hide_source and li.infolabels.get('mediatype') in ('season', 'episode'):
                # opened from an In Progress row: hide by that service's own watched data; the marks shown stay the highest of all services
                # Simkl has no episode-level watched rows of its own (TVDB numbering), so a Simkl row hides by the highest of all services
                # WeTrakr has (TMDb numbering): its own season count and its own episode plays, read even while Trakt / MDBList indicators are on
                if self._source_watched(li, {'trakt': trakt_playcount, 'mdblist': mdb_playcount, 'simkl': max(trakt_playcount, mdb_playcount, simkl_playcount, wetrakr_playcount),
                                             'wetrakr': (self.wetrakr_playdata.get_playcount(li, own=True) or 0) if self.hide_source == 'wetrakr' else 0}):
                    li.hidden_by_source = True  # dropped in make_items, unless that would leave nothing to open
            elif self.hide_watched and try_int(li.infolabels.get('playcount')) != 0:
                return
            if self.hide_watched and li.infolabels.get('mediatype') == 'tvshow' and HIDE_SOURCES.get(_info):
                li.params['hidewatched'] = HIDE_SOURCES[_info]  # its seasons / episodes list hides watched items too
            elif self.hide_source and li.is_folder and li.infolabels.get('mediatype') == 'season' and not li.infoproperties.get('specialseason'):
                li.params['hidewatched'] = self.hide_source  # a season's episode list inherits it

            li.menu_switches = self.menu_switches
            is_title = not self.title_list or li.infolabels.get('mediatype') in ('movie', 'tvshow')  # an award list also holds episodes
            li.set_context_menu(additions=self.context_additions, sort_menu=self.sort_menu if is_title else '', genre_menu=self.genre_menu if is_title else '')  # Set the context menu items
            li.set_uids_to_info()  # Add unique ids to properties so accessible in skins
            li.set_thumb_to_art(self.thumb_override == 2) if self.thumb_override else None  # Special override for calendars to prevent thumb spoilers
            li.set_params_reroute(self.is_fanarttv, self.params.get('extended'), self.is_cacheonly)  # Reroute details to proper end point
            li.set_params_to_info(self.plugin_category)  # Set path params to properties for use in skins
            li.infoproperties.update(self.property_params or {})
            if self.thumb_override:
                li.infolabels.pop('dbid', None)  # Need to pop the DBID if overriding thumb to prevent Kodi overwriting
            if li.next_page:
                li.params['plugin_category'] = self.plugin_category  # Carry the plugin category to next page in plugin:// path
            self.trakt_playdata.set_episode_type(li)
            self.trakt_playdata.set_playprogress(li)
            # MDBList progress: only applied if Trakt has not already set a resume point
            self.mdblist_playdata.set_playprogress(li)
            # Simkl progress: Phase D (no-op for now)
            self.simkl_playdata.set_playprogress(li)
            # WeTrakr progress: only applied if no other service has set a resume point
            self.wetrakr_playdata.set_playprogress(li)
            return li

    def make_items(self, items):
        from tmdbhelper.lib.addon.thread import ParallelThread
        with ParallelThread(items, self.make_item) as pt:
            item_queue = pt.queue
        items = self.sort_items_by_dbid(item_queue)
        return self._drop_hidden_by_source(items) if self.hide_source else items

    @staticmethod
    def _drop_hidden_by_source(items):
        """Drop what the hide source has watched. If nothing real would be left (a show the service counts fully watched, e.g. one
        kept In Progress by a paused episode) list everything instead, and do not pass the hide on to the episode lists."""
        hidden = [li for li in items if li and getattr(li, 'hidden_by_source', False)]
        shown = [li for li in items if li and not getattr(li, 'hidden_by_source', False)]
        if not hidden or any(not li.infoproperties.get('specialseason') for li in shown):
            return shown
        for li in items:
            if li:
                li.params.pop('hidewatched', None)
        return [li for li in items if li]

    def sort_items_by_dbid(self, items):
        if not self.sort_by_dbid:
            return items
        items_dbid = [li for li in items if li and li.infolabels.get('dbid')]
        items_tmdb = [li for li in items if li and not li.infolabels.get('dbid')]
        return items_dbid + items_tmdb

    @staticmethod
    def precache_parent(tmdb_id, season=None):
        return

    @staticmethod
    def build_detailed_items(items):
        return items

    def build_items(self, items):
        """ Build items in threads """

        items = self.build_detailed_items(items)

        # Wait for sync threads
        with TimerList(self.timer_lists, '--sync', log_threshold=0.05, logging=self.log_timers):
            self.trakt_playdata.pre_sync_join()
            self.mdblist_playdata.pre_sync_join()
            self.simkl_playdata.pre_sync_join()
            self.wetrakr_playdata.pre_sync_join()

        # 7.5.165: the show's marks as the items are about to read them; a list they move under is not saved
        from tmdbhelper.lib.items.widget_cache import EPLIST_INFOS, marks_fp, settings_state, eplist_season
        if self.params.get('info') in EPLIST_INFOS:
            self.eplist_settings = settings_state()
            self.eplist_marks = marks_fp(self.params.get('tmdb_id'), self.params.get('info'), eplist_season(self.params))

        if self.is_widget or self.is_skin_row:
            try:
                from tmdbhelper.lib.items.widget_cache import row_titles
                self.row_titles = row_titles(items)  # before Hide Watched or a filter removes any
            except Exception:
                self.row_titles = None

        # Finalise listitems in parallel threads
        with TimerList(self.timer_lists, '--make', log_threshold=0.05, logging=self.log_timers):
            items = self.make_items(items)

        return items

    def _row_info(self):
        return {'built': getattr(self, 'rows_built', None), 'titles': getattr(self, 'row_titles', None), 'hides': bool(self.hide_watched)}

    def add_items(self, items):
        from xbmcplugin import addDirectoryItems
        addDirectoryItems(self.handle, [(li.get_url(), li.get_listitem(), li.is_folder) for li in items if li])

    def set_mixed_content(self, response):
        self.library = 'video'

        lengths = [
            len(response.get('movies', [])),
            len(response.get('shows', [])),
            len(response.get('persons', [])),
            len(response.get('seasons', [])),
            len(response.get('episodes', []))
        ]

        if lengths.index(max(lengths)) == 0:
            self.container_content = 'movies'
        elif lengths.index(max(lengths)) == 1:
            self.container_content = 'tvshows'
        elif lengths.index(max(lengths)) == 2:
            self.container_content = 'actors'
        elif lengths.index(max(lengths)) == 3:
            self.container_content = 'seasons'
        elif lengths.index(max(lengths)) == 4:
            self.container_content = 'episodes'

        if lengths[0] and (lengths[1] or lengths[3] or lengths[4]):
            self.kodi_db = self.get_kodi_database('both')
        elif lengths[0]:
            self.kodi_db = self.get_kodi_database('movie')
        elif (lengths[1] or lengths[3] or lengths[4]):
            self.kodi_db = self.get_kodi_database('tv')

    def set_params_to_container(self):
        params = {f'Param.{k}': f'{v}' for k, v in self.params.items() if k and v}
        if self.handle == -1:
            return params
        from xbmcplugin import setProperty
        for k, v in params.items():
            setProperty(self.handle, k, v)  # Set params to container properties
        return params

    def finish_container(self):
        from xbmcplugin import setPluginCategory, setContent, endOfDirectory, addSortMethod
        setPluginCategory(self.handle, self.plugin_category)  # Container.PluginCategory
        setContent(self.handle, self.container_content)  # Container.Content
        sort_methods = self.sort_methods
        if self.container_content == 'episodes':
            from tmdbhelper.lib.items.widget_cache import list_sort_methods
            sort_methods = list_sort_methods(self.container_content, sort_methods)
        for i in sort_methods:
            addSortMethod(self.handle, **i)
        self._stamp_watched()
        endOfDirectory(self.handle, updateListing=self.update_listing, cacheToDisc=self._keep_saved_copy())

    def _keep_saved_copy(self):
        """ 7.5.151 (GitHub issue #22): TV show and season lists are kept by Kodi again, so Back is instant like a movie list (no add-on run, no
        busy circle). Their watched counts are kept right by the WatchStamp check instead (_stamp_watched, monitor/menurefresh.py): a kept list is
        refreshed once on Back when something was watched or marked after it was built (GitHub issue #15). Widgets and skin rows keep their own caching. """
        return self.cache_to_disc

    def _stamp_watched(self):
        """ 7.5.151: a TV show / season list that Kodi keeps for Back carries its build time (Container.Property(WatchStamp)). The service refreshes
        it once on Back if the watch data changed since. Never for a list that Back must not run again: search, because-you-watched, random
        (the keyboard would open again or other titles would be picked), a widget, a skin row or a list that ends in a Container.Update / Refresh. """
        if self.handle == -1 or not self._built_at or self.container_content not in ('tvshows', 'seasons'):
            return
        if self.is_widget or self.is_skin_row or self.container_update or self.container_refresh:
            return
        info = str(self.params.get('info') or '')
        if 'search' in info or 'because' in info or info.startswith('random'):
            return
        if 'random' in (self.params.get('sort_how'), self.params.get('sort_by'), self.params.get('page')):
            return
        from xbmcplugin import setProperty
        from tmdbhelper.lib.items.widget_cache import WATCH_STAMP_PROPERTY
        setProperty(self.handle, WATCH_STAMP_PROPERTY, f'{self._built_at:.3f}')

    def missing_tmdb_type(self):
        """True when this list cannot be built because its path has no type and get_items requires one."""
        if self.params.get('tmdb_type'):
            return False
        from inspect import signature, Parameter
        param = signature(self.get_items).parameters.get('tmdb_type')
        return param is not None and param.default is Parameter.empty

    def get_tmdb_id(self):

        if self.is_fastsearch:
            # 7.5.140: ListSearch never reads params['tmdb_id'] -- skip the extra TMDb lookup on the fastsearch opt-in path.
            self.params['tmdb_id'] = None
            return

        if self.params.get('info') == 'collection' and self.params.get('tmdb_type') == 'movie':
            movie_tmdb_id = self.params.get('tmdb_id') or self.tmdb_api.get_tmdb_id(**self.params)
            self.params['tmdb_id'] = self.tmdb_api.get_collection_tmdb_id(movie_tmdb_id)
            self.params['tmdb_type'] = 'collection'
            return

        if self.params.get('tmdb_id'):
            return

        # Nothing to look up: the lookup would only return None, after building the TMDb API object and opening its database
        if not (self.params.get('imdb_id') or self.params.get('tvdb_id') or self.params.get('query')):
            self.params['tmdb_id'] = None
            return

        self.params['tmdb_id'] = self.tmdb_api.get_tmdb_id(**self.params)

    def get_items(self, **kwargs):
        """ Abstract method for getting items
        TODO: abc.abstractmethod to force ???
        """
        return

    def _warm_next_page(self, items):
        """Hand the paramstring of the next page to the service so it is fetched while the user reads this page."""
        try:
            if self.handle == -1:
                return
            from tmdbhelper.lib.items.widget_cache import prewarm_enabled
            if not prewarm_enabled():
                return
            nxt = next((i for i in items if i and getattr(i, 'next_page', False)), None)
            url = nxt.get_url() if nxt else None
            if url and '?' in url:
                import xbmcgui
                xbmcgui.Window(10000).setProperty('TMDbHelper.Widgets.WarmNext', url.split('?', 1)[1])
        except Exception:
            pass

    def _eplist_presync(self):
        """The same calls a build makes first (the watch services' sync threads), so the saved list can be compared with their current answers."""
        import time
        started = time.time()
        try:
            if self._sync_threads_need_requests() and (get_setting('service_trakt') or get_setting('service_mdblist') or get_setting('service_simkl') or get_setting('service_wetrakr')):
                from tmdbhelper.lib.addon.thread import preload_requests
                preload_requests()
            self.trakt_playdata.pre_sync_start(**self.params)
            self.mdblist_playdata.pre_sync_start(**self.params)
            self.simkl_playdata.pre_sync_start(**self.params)
            self.wetrakr_playdata.pre_sync_start(**self.params)
            self.trakt_playdata.pre_sync_join()
            self.mdblist_playdata.pre_sync_join()
            self.simkl_playdata.pre_sync_join()
            self.wetrakr_playdata.pre_sync_join()
            kodi_log(f'EpList: services asked before the saved list is checked ({time.time() - started:.2f} s)', 2)
        except Exception as exc:
            kodi_log(f'EpList: services not asked: {exc}', 1)

    def _eplist_seasons_total(self):
        try:
            return self.ib.parent_tv['listitem']['infolabels']['season']
        except Exception:
            return None

    def _prewarm_neighbours(self, token, seasons_total=None):
        """After the list is on screen: build the next and the previous season too, so moving there is instant.
        Gives up as soon as another episode list is asked for."""
        try:
            from tmdbhelper.lib.items.widget_cache import (
                prewarm_enabled, eplist_neighbours, eplist_still_latest, eplist_fresh, save_eplist_cache, activity_snapshot,
                claim_eplist, release_eplist)
            if not prewarm_enabled():
                return
            self._prewarm_lists(eplist_neighbours(self.paramstring, seasons_total), token, seasons_total)
        except Exception as exc:
            kodi_log(f'EpList: pre-warm failed: {exc}', 1)

    def _prewarm_lists(self, paramstrings, token, seasons_total=None):
        """ Build and save episode / season lists in the background, giving up as soon as another one is asked for """
        try:
            from tmdbhelper.lib.items.widget_cache import eplist_still_latest, eplist_fresh, save_eplist_cache, activity_snapshot, claim_eplist, release_eplist
            for paramstring in paramstrings:
                if eplist_fresh(paramstring):
                    continue
                if not eplist_still_latest(token, EPLIST_PREWARM_WAIT):
                    return
                claim = claim_eplist(paramstring)
                if not claim:
                    continue  # another pre-warm is building it
                try:
                    if not eplist_still_latest(token):  # asked for just before the mark was set: that request builds it itself
                        return
                    import time
                    from tmdbhelper.lib.monitor.widget_warmer import WidgetWarmer
                    built, before = time.time(), activity_snapshot()
                    items, container = WidgetWarmer._build(paramstring)
                    save_eplist_cache(paramstring, items, built, container, seasons_total, before)
                    kodi_log(f'EpList: pre-warmed {paramstring} ({time.time() - built:.1f} s)', 2)
                finally:
                    release_eplist(claim)
        except Exception as exc:
            kodi_log(f'EpList: pre-warm failed: {exc}', 1)

    def _used_old(self):
        return bool((self._ib_built and self._ib_built.old_items) or (self._old_list_api and self._old_list_api.old_requests))

    def _refresh_old(self, token=None):
        """ The list is on screen with some old data: fetch the new, so the next visit shows it (no refresh of this one) """
        try:
            if self._old_list_api and self._old_list_api.old_requests:
                self._old_list_api.refresh_old_lists()
            if self._ib_built and self._ib_built.old_items:
                kodi_log(f'Showed {len(self._ib_built.old_items)} old item(s), rebuilding: {self.paramstring}', 2)
                if not self._ib_built.refresh_old():
                    return  # not all of it could be fetched: the list is not saved, the next visit builds it again
            if token:  # a season / episode list is saved: build it once more from the new data
                self.show_old_ok = False
                self._prewarm_lists([self.paramstring], token, self._eplist_seasons_total() if self.params.get('info') == 'episodes' else None)
        except Exception as exc:
            kodi_log(f'Refresh of old data failed: {exc}', 1)

    def _revalidate_search(self, token):
        """A stale search list was just served: rebuild it in the background and save it, unless another search
        was asked for meanwhile. Query-only check (not token's exact-type match): the skin fires one fastsearch
        request per search type for the same typed word a few ms apart, and an exact-type wait would make every
        type but the last-to-register look "superseded" by its own sibling (same race `confirm_recent_search`
        had, fixed the same way)."""
        try:
            from tmdbhelper.lib.items.widget_cache import _search_parts, _query_still_latest, save_search_cache, SEARCH_REVALIDATE_WAIT
            q = _search_parts(self.paramstring)[1]
            if not _query_still_latest(q, SEARCH_REVALIDATE_WAIT):
                return
            import time
            from tmdbhelper.lib.monitor.widget_warmer import WidgetWarmer
            built = time.time()
            items, container = WidgetWarmer._build(self.paramstring)
            if items:
                save_search_cache(self.paramstring, items, built, container)
        except Exception as exc:
            kodi_log(f'SearchCache: revalidate failed: {exc}', 1)

    def _settle_search(self, settled):
        """Called once the skin already has this search's results on screen (fresh HIT, or just after the lazy
        save) - everything here runs in the background of an already-returned plugin process, never delaying
        what the user sees. Confirms the query as a recent search (only if the user has moved on, i.e. stopped
        typing/backspacing further), then predicts one likely next search."""
        if not settled:
            return
        try:
            from tmdbhelper.lib.items.widget_cache import confirm_recent_search
            confirm_recent_search(settled)
        except Exception as exc:
            kodi_log(f'SearchCache: recent-search record failed: {exc}', 1)
        token = settled[0]
        self._predict_search(token)

    def _predict_search(self, token):
        """A settled search just confirmed/served: if prediction is on and a recent, different, still-cold query
        shares this one's prefix, build and cache it too - bounded to one build, and abandoned if a newer search
        request arrives meanwhile. Query-only check (not token's exact-type match), same reason and same fix as
        _revalidate_search above."""
        try:
            from tmdbhelper.lib.items.widget_cache import (
                search_predict_enabled, predict_search, _search_parts, _query_still_latest, save_search_cache,
                SEARCH_PREDICT_WAIT)
            if not search_predict_enabled():
                return
            target = predict_search(self.paramstring)
            if not target:
                return
            q = _search_parts(self.paramstring)[1]
            if not _query_still_latest(q, SEARCH_PREDICT_WAIT):
                return
            import time
            from tmdbhelper.lib.monitor.widget_warmer import WidgetWarmer
            built = time.time()
            items, container = WidgetWarmer._build(target)
            if items and _query_still_latest(q):
                save_search_cache(target, items, built, container, origin='predict')
        except Exception as exc:
            kodi_log(f'SearchCache: predict failed: {exc}', 1)

    def _stale_kodi_marks(self, items):
        """Items whose own Kodi resume point is to be reset because no watch service holds one (GitHub issue #13, 7.0.110)."""
        try:
            if self.handle == -1:
                return []
            from tmdbhelper.lib.items.kodi_marks import stale_marks
            return stale_marks(items)
        except Exception:
            return []

    def _reset_kodi_marks(self, marks, limit_name):
        try:
            from tmdbhelper.lib.items import kodi_marks
            return kodi_marks.reset_marks(marks, getattr(kodi_marks, limit_name))
        except Exception:
            return []

    def _notify_empty(self):
        """True for an empty list the user opened by hand: not a widget, not a row that prompts or acts."""
        if self.is_widget or self.container_update or self.container_refresh:
            return False
        return self.params.get('info') not in EMPTY_NO_NOTICE

    @staticmethod
    def _paused_services_note():
        """ " (Simkl paused until 3:00 AM tomorrow)" while a watch service is held back by its request limit: an empty list may only be
        a list that could not be read, and "Nothing here yet" alone would say it has nothing in it. """
        try:
            from tmdbhelper.lib.addon import api_limit
            return api_limit.paused_note()
        except Exception:
            return ''

    def _notify_empty_popup(self):
        """7.5.151 (GitHub issue #23): the plain "Nothing here yet" pop-up is gone. An empty list that comes up while a watch service is paused still
        gets the limit pop-up (it says which service is paused and until when, since the list may only be unreadable): at most NOTICE_CAP of them (api_limit)."""
        note = self._paused_services_note()
        if not note:
            return
        from tmdbhelper.lib.addon import api_limit
        service = next((i for i in api_limit.NAMES if api_limit.blocked_until(i)), None)
        api_limit._notify('TMDb Helper', f'{get_localized(32720)}{note}', service=service, until=api_limit.blocked_until(service) if service else 0)

    def _finish_empty_row(self):
        """A list opened by hand that came up empty: one "Nothing here yet" row (it names a paused watch service) and a finished directory,
        so Kodi stays in the list instead of going back out of the add-on. Selecting the row opens the main menu (as in Seren). Not saved by Kodi."""
        from xbmcgui import ListItem
        from xbmcplugin import addDirectoryItem
        li = ListItem(label=f'{get_localized(32720)}{self._paused_services_note()}', offscreen=True)
        li.setArt({'icon': 'DefaultFolder.png', 'thumb': 'DefaultFolder.png'})
        addDirectoryItem(self.handle, 'plugin://plugin.video.themoviedb.helper/', li, True)
        self.plugin_category = self.params.get('plugin_category') or self.plugin_category
        self.container_content = ''
        self.cache_to_disc = False
        self.finish_container()

    def _switched_off_service(self):
        """The service a menu or list belongs to when that service is switched off, else ''. Local settings only."""
        info = str(self.params.get('info') or '')
        if info in EMPTY_NO_NOTICE:  # asks for typing or a pick: an empty result there is a cancelled prompt
            return ''
        name = info[4:] if info.startswith('dir_') else info
        for service in SWITCHED_SERVICES:
            if (name == service or name.startswith(f'{service}_')) and not get_setting(f'service_{service}'):
                return service
        return ''

    def _opened_in_library_window(self):
        return bool(self.handle != -1 and not self.is_widget and not self.is_skin_row and not self.container_update
                    and not self.container_refresh and get_condvisibility('Window.IsVisible(MyVideoNav.xml)'))

    def _go_to_main_menu(self):
        """Kodi reopened a page of a service that has been switched off (the Videos window keeps the last path) and there is nothing to show. Finish
        it with the "Nothing here yet" row (never a failed directory, which drops to Kodi's own video menu) and ask the service to replace it with
        the main menu once it is on screen (monitor/menurefresh.py): a Container.Update from here is lost while the window is still loading."""
        from time import time
        from jurialmunkey.window import get_property
        from tmdbhelper.lib.addon.menustate import MENU_REDIRECT_PROPERTY
        kodi_log(f'lib.container - {self.params.get("info")}: its service is switched off, opening the main menu', 1)
        get_property(MENU_REDIRECT_PROPERTY, set_property=f'{time()}|plugin://plugin.video.themoviedb.helper/?{self.paramstring}')
        self._finish_empty_row()

    def _sync_threads_need_requests(self):
        """ True when the sync threads started in get_directory may fetch something (and so import `requests`, about 0.3 s the first time). """
        return True

    def _default_order_items(self):
        """ A sorted row left with no titles (Hide watched takes them out after the page is cut, so a sort such as Random
        can pick only watched ones) is shown in its default order. The saved sort stays. """
        from tmdbhelper.lib.items.routes import get_container
        paramstring, params = self.plain_row
        plain = get_container(params.get('info'))(-1, paramstring, **dict(params))  # handle -1: no saved sort is applied
        plain.row_build = self.is_skin_row
        plain.get_tmdb_id()
        return plain.get_directory(items_only=True)

    def _following_page(self, tile, genre):
        """(the genre candidates of the page the Next page tile opens, built; how many titles that page held); None for no page."""
        from tmdbhelper.lib.items.listgenre import surely_not, _genre_ids
        from tmdbhelper.lib.items.router import Router
        from tmdbhelper.lib.items.routes import get_container
        router = Router(-1, tile.get_url().split('?', 1)[1])  # exactly what pressing Next page opens
        page = get_container(router.params.get('info'))(-1, router.paramstring, **router.params)
        page.row_build = False
        for name in ('trakt_playdata', 'mdblist_playdata', 'simkl_playdata', 'wetrakr_playdata', 'sort_menu', 'genre_menu', 'menu_switches'):
            setattr(page, name, getattr(self, name))  # synced once, and the titles carry this list's menus
        page.get_tmdb_id()
        rows = page.get_items(**page.params)
        if not rows:
            return None
        names = _genre_ids()
        wanted = [i for i in rows if not surely_not(i, genre, names)]
        page.property_params = page.set_params_to_container()
        page.plugin_category = page.params.get('plugin_category') or page.plugin_category
        return page.build_items(wanted), len(rows)

    def _filter_page(self, items, genre):
        """The titles of the genre. An opened list that comes up short of a page is filled from the pages after it, used
        whole, and Next page goes on after the last one used, so no title is skipped."""
        from tmdbhelper.lib.items.listgenre import filter_shown, note_none, anime_unanswered
        opened = self.opened_list
        if not opened or self.container_update or self.container_refresh:
            return filter_shown(items, genre, first_page=not self.params.get('page'), fetch=opened)

        def title(i):
            media = (getattr(i, 'infolabels', None) or {}).get('mediatype')
            if media in ('movie', 'tvshow'):
                return media, str((getattr(i, 'unique_ids', None) or {}).get('tmdb') or id(i))

        def split(rows):
            tile = next((i for i in rows if i and getattr(i, 'next_page', None)), None)
            return [i for i in rows if i and i is not tile], tile

        def once(rows, seen):  # TMDb can list a title twice, also within what one page holds
            return [i for i in rows if title(i) is None or not (title(i) in seen or seen.add(title(i)))]

        seen = set()
        want = sum(1 for i in items if i and title(i))
        kept = filter_shown(items, genre, first_page=False, fetch=True)
        if not want:
            return kept
        body, tile = split(kept)
        body = once(body, seen)
        found = sum(1 for i in body if title(i))

        import time
        from tmdbhelper.lib.items.listsort import is_own_tile
        started, pages, looked = time.monotonic(), 0, 0
        while (tile is not None and found < want and pages < TOP_UP_PAGES and looked < TOP_UP_TITLES
               and time.monotonic() - started < TOP_UP_SECONDS and not is_own_tile(tile) and self.opened_list):
            try:
                following = self._following_page(tile, genre)
            except Exception as exc:  # the titles found so far are still shown, with the same Next page
                kodi_log(f'Genre top-up stopped: {type(exc).__name__}', 1)
                break
            if following is None:
                break
            rows, held = following
            more, next_tile = split(rows)
            if next_tile is not None and int(next_tile.next_page) <= int(tile.next_page):
                break
            fresh = once(more, seen)
            anime_unanswered(clear=True)
            fresh = filter_shown(fresh + ([next_tile] if next_tile is not None else []), genre, first_page=False, fetch=True)
            if anime_unanswered():
                break  # AniList did not answer: this page is not used up, Next page opens it
            fresh, tile = split(fresh)
            body.extend(fresh)  # titles, and the people a mixed search lists beside them
            found += sum(1 for i in fresh if title(i))
            pages, looked = pages + 1, looked + held

        kodi_log(f'Genre top-up: {genre} {found}/{want}, {pages} more page(s), {looked} titles, '
                 f'{time.monotonic() - started:.1f}s, next={tile.next_page if tile is not None else "end"}', 1)
        if not found and not self.params.get('page'):  # never an empty first page: its titles are where the menu is
            note_none(genre, more=tile is not None and not is_own_tile(tile))
            body = split(items)[0]
        return body + ([tile] if tile is not None else [])

    def get_directory(self, items_only=False, build_items=True):
        # Widget cache: serve cached items instantly for spurious re-requests
        # (e.g. after YouTube trailer causes skin to unload/reload widgets)
        # A plain list the skin shows as a row is cached the same way (separate cache key: is_skin_row)
        if (self.is_widget or self.is_skin_row) and not items_only and build_items and not self.opened_on_other_skin \
                and not (self.opened_list and self._row_genre()):  # a genre page is filled from later pages: its saved copy holds only one
            from tmdbhelper.lib.items.widget_cache import cache_state, load_cache, note_used
            row = not self.is_widget
            if cache_state(self.paramstring, row) != 'miss':  # 'stale' is served too: the service rebuilds it in the background
                if load_cache(self.paramstring, self.handle, row, order=self._row_order(), genre=self._row_genre()):
                    note_used(self.paramstring, row)
                    return

        import time as _time
        self.rows_built = _time.time()  # 7.5.177: a saved row carries the start of its build
        eplist = self.is_eplist_cache and not items_only and build_items
        if eplist:
            import time
            from tmdbhelper.lib.items.widget_cache import note_eplist_request, load_eplist_cache, eplist_needs_presync, activity_snapshot, join_eplist_build
            eplist_token = note_eplist_request(self.paramstring)
            join_eplist_build(self.paramstring)  # 7.5.163: being pre-warmed right now: wait for it, then the load below shows it
            validated = time.time()
            if eplist_needs_presync(self.paramstring):
                self._eplist_presync()  # 7.5.153: a list saved earlier is checked against the services first, which need a current answer
            cached = load_eplist_cache(self.paramstring, self.handle, validated)
            if cached:
                if self.params.get('info') == 'episodes':
                    self._prewarm_neighbours(eplist_token, cached.get('seasons_total'))
                return
            eplist_built, eplist_before = time.time(), activity_snapshot()

        search_cache = self.is_search_cache and not items_only and build_items
        if search_cache:
            import time
            from tmdbhelper.lib.items.widget_cache import note_search_request, note_recent_search, load_search_cache
            search_token = note_search_request(self.paramstring)
            search_settled = note_recent_search(self.paramstring, search_token)
            search_state = load_search_cache(self.paramstring, self.handle)
            if search_state == 'fresh':
                self._settle_search(search_settled)
                return
            if search_state == 'stale':
                self._revalidate_search(search_token)
                return
            search_built = time.time()

        if items_only or not build_items:
            self._built_at = 0
        elif eplist:
            self._built_at = eplist_built
        else:
            import time
            self._built_at = time.time()

        # never a widget or a skin row (they have their own show-old-then-rebuild), a search, or a background build
        self.show_old_ok = bool(self.handle != -1 and build_items and not items_only and not search_cache and not self.is_widget and not self.is_skin_row)
        if self.sort_remembered:
            self.show_old_ok = False
            if not str(self.params.get('info')).startswith('random_'):
                self.cache_to_disc = False

        with TimerList(self.timer_lists, 'total', logging=self.log_timers):
            if not self.is_fastsearch:
                # 7.5.140: fastsearch skips the watch-service pre-sync -- search tiles show watched marks from the
                # last local sync instead of a fresh one; pre_sync_join (below) already tolerates a skipped start.
                if self._sync_threads_need_requests() and (get_setting('service_trakt') or get_setting('service_mdblist') or get_setting('service_simkl') or get_setting('service_wetrakr')):
                    from tmdbhelper.lib.addon.thread import preload_requests
                    preload_requests()  # the sync threads below must not make the first `import requests` at the same moment
                self.trakt_playdata.pre_sync_start(**self.params)
                self.mdblist_playdata.pre_sync_start(**self.params)
                self.simkl_playdata.pre_sync_start(**self.params)
                self.wetrakr_playdata.pre_sync_start(**self.params)
            with TimerList(self.timer_lists, 'get_list', logging=self.log_timers):
                from tmdbhelper.lib.items.listgenre import scope as genre_scope
                from tmdbhelper.lib.items.listsort import SUPPORT
                with genre_scope(self.genre if self.params.get('info') in SUPPORT else ''):  # your own lists: filtered before paging
                    items = self.get_items(**self.params)
            if not items:
                if build_items and not items_only and self._switched_off_service() and self._opened_in_library_window():
                    self._go_to_main_menu()
                    return
                if (getattr(self, 'empty_quiet', False) or self.params.get('info') in (*BLANK_MENUS, *EMPTY_FINISHED)) and build_items and not items_only:
                    self.finish_container()
                    return
                if build_items and not items_only and self.handle != -1 and self._notify_empty() and not self.is_skin_row                         and str(self.params.get('info')).startswith(ACCOUNT_LIST_PREFIXES)                         and get_condvisibility('Window.IsVisible(MyVideoNav.xml)'):  # never a tile in a skin's own row
                    self._finish_empty_row()  # 7.5.111: stay in the list, as Seren's cancel_directory does
                    return
                # 7.5.162: always close the directory. A failed one still sends Kodi back (and clears a skin row). Left unclosed, with
                # reuselanguageinvoker on, Kodi does not see the script end until the next call: the busy circle stayed until Back.
                if build_items and not items_only and self.handle != -1:
                    from xbmcplugin import endOfDirectory
                    endOfDirectory(self.handle, succeeded=False, cacheToDisc=False)
                if build_items and not items_only and self._notify_empty():  # any other list, and skin rows
                    self._notify_empty_popup()
                return
            if not build_items:
                return items
            self.property_params = self.set_params_to_container()
            self.plugin_category = self.params.get('plugin_category') or self.plugin_category
            with TimerList(self.timer_lists, 'add_items', logging=self.log_timers):
                items = self.build_items(items)
                if items_only:
                    return items
                if self.plain_row and not any(li and li.infolabels.get('mediatype') in ('movie', 'tvshow', 'season', 'episode') for li in items):
                    items = self._default_order_items() or items  # Sort by is on the titles: a row must not lose them all
                # Widget cache: save built items before adding to Kodi directory
                if self.is_widget:
                    from tmdbhelper.lib.items.widget_cache import save_cache
                    save_cache(self.paramstring, items, self.plugin_category, self.container_content, **self._row_info())
                elif self.is_skin_row and not (self.container_update or self.container_refresh or self.opened_on_other_skin):  # a saved row holds its context menu
                    from tmdbhelper.lib.items.widget_cache import save_cache
                    save_cache(self.paramstring, items, self.plugin_category, self.container_content, row=True, **self._row_info())
                elif eplist and not self._used_old():  # old data is never saved: it is rebuilt and saved after the list
                    from tmdbhelper.lib.items.widget_cache import save_eplist_cache
                    save_eplist_cache(self.paramstring, items, eplist_built, self, self._eplist_seasons_total() if self.params.get('info') == 'episodes' else None, eplist_before)
                genre = self._row_genre()  # the saved copy above keeps every genre, in default order
                if genre:
                    items = self._filter_page(items, genre)
                    if self.opened_list and not any(items):  # a last page with no such title
                        self._finish_empty_row()
                        return
                marks = self._stale_kodi_marks(items)  # normally []: only items Kodi still holds a resume point for that no service has one for
                if marks:
                    marks = self._reset_kodi_marks(marks, 'BEFORE_LIST')
                order = self._row_order()
                if order:
                    from tmdbhelper.lib.items.listsort import sort_shown
                self.add_items(sort_shown(items, order) if order else items)
                if not self.is_widget:
                    self._warm_next_page(items)
            self.finish_container()
        if search_cache:
            # Lazy write: the list is already on screen; save it now instead of before add_items as widgets do.
            from tmdbhelper.lib.items.widget_cache import save_search_cache
            save_search_cache(self.paramstring, items, search_built, self)
            self._settle_search(search_settled)
        if self.log_timers:
            from tmdbhelper.lib.addon.logger import log_timer_report
            log_timer_report(self.timer_lists, self.paramstring)
        if self.container_update:
            executebuiltin(f'Container.Update({self.container_update})')
        if self.container_refresh:
            executebuiltin('Container.Refresh')
        if marks:
            self._reset_kodi_marks(marks, 'AFTER_LIST')  # last of all: the list is already shown, the rest of the resets hold nothing up
        if self._used_old():
            self._refresh_old(eplist_token if eplist else None)
        if eplist and self.params.get('info') == 'episodes':
            self._prewarm_neighbours(eplist_token, self._eplist_seasons_total())


class ContainerDirectoryItemBuilder(ContainerDirectoryCommon):
    @cached_property
    def ib(self):
        from tmdbhelper.lib.items.builder import ItemBuilder
        ib = self._ib_built = ItemBuilder(
            tmdb_api=self.tmdb_api, ftv_api=self.ftv_api, trakt_api=self.trakt_api, tvdb_art_api=self.tvdb_art_api,
            log_timers=self.log_timers, timer_lists=self.timer_lists, ftv_art_forced=self.is_fanarttv == 'true')
        ib.show_old = self.show_old_ok
        return ib

    def precache_parent(self, tmdb_id, season=None):
        self.ib.get_parents(tmdb_type='tv', tmdb_id=tmdb_id, season=season)

    def build_detailed_item(self, i):
        if not self.pagination and 'next_page' in i:
            return
        with TimerList(self.timer_lists, 'item_api', log_threshold=0.05, logging=self.log_timers):
            li = self.ib.get_listitem(i, use_iterprops=self.is_detailed)
        if li.infoproperties.get('plot_affix'):
            li.infolabels['plot'] = f"{li.infoproperties['plot_affix']}. {li.infolabels.get('plot')}"
        return li

    def build_detailed_items(self, items):
        from tmdbhelper.lib.addon.thread import ParallelThread
        self.ib.cache_only = self.tmdb_cache_only
        self.ib.parent_params = self.parent_params
        with TimerList(self.timer_lists, '--build', log_threshold=0.05, logging=self.log_timers):
            self.ib.preload(items)
            try:
                with ParallelThread(items, self.build_detailed_item) as pt:
                    item_queue = pt.queue
            finally:
                self.ib._cache.drop_preloaded()
        return [i for i in item_queue if i]


class ContainerDirectoryItemDetails(ContainerDirectoryCommon):
    @cached_property
    def lidc(self):
        from tmdbhelper.lib.items.database.listitem import ListItemDetailsConfigurator
        lidc = ListItemDetailsConfigurator(tmdb_api=self.tmdb_api, trakt_api=self.trakt_api)
        lidc.pagination = self.pagination
        return lidc

    def build_detailed_item(self, li):
        if li.infoproperties.get('plot_affix'):
            li.infolabels['plot'] = f"{li.infoproperties['plot_affix']}. {li.infolabels.get('plot')}"
        return li

    def build_detailed_items(self, items):
        with TimerList(self.timer_lists, '--build', log_threshold=0.05, logging=self.log_timers):
            items = self.lidc.configure_listitems_threaded(items)
            return [i for i in (self.build_detailed_item(li) for li in items if li) if i]


class ContainerDirectory(SeasonLayoutDisplay, ContainerDirectoryItemBuilder):
    pass
# ContainerDirectory = ContainerDirectoryItemDetails
