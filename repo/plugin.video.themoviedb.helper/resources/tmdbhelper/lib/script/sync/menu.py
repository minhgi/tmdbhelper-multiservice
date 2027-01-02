from tmdbhelper.lib.files.ftools import cached_property
from tmdbhelper.lib.addon.dialog import BusyDialog
from tmdbhelper.lib.script.sync.basic import ItemWatched, ItemUnwatched, ItemWatchlist, ItemCollection, ItemFavorites
from tmdbhelper.lib.script.sync.rating import ItemRating
from tmdbhelper.lib.script.sync.comments import ItemComments
from tmdbhelper.lib.script.sync.userlist import ItemUserList, ItemMDbList, ItemMDbListManage
from tmdbhelper.lib.script.sync.progress import ItemProgress
from tmdbhelper.lib.script.sync.dropped import ItemTraktDrop
from tmdbhelper.lib.script.sync.mdblist_sync import (
    ItemMDbListWatched, ItemMDbListUnwatched, ItemMDbListWatchlist, ItemMDbListCollection,
    ItemMDbListRating, ItemMDbListClearProgress, ItemMDbListDrop)
from tmdbhelper.lib.script.sync.simkl_sync import (
    ItemSimklWatched, ItemSimklUnwatched, ItemSimklWatching, ItemSimklPlanToWatch, ItemSimklHold, ItemSimklDrop,
    ItemSimklClearProgress, ItemSimklRating)
from tmdbhelper.lib.script.sync.wetrakr_sync import (
    ItemWeTrakrWatched, ItemWeTrakrUnwatched, ItemWeTrakrClearProgress, ItemWeTrakrRating, ItemWeTrakrHold, ItemWeTrakrDrop,
    ItemWeTrakrPlanning)
from tmdbhelper.lib.script.sync.unwatch_lists import (
    ItemTraktUnwatchedSeasons, ItemTraktUnwatchedEpisodes, ItemMDbListUnwatchedSeasons, ItemMDbListUnwatchedEpisodes,
    ItemSimklUnwatchedSeasons, ItemSimklUnwatchedEpisodes, ItemWeTrakrUnwatchedSeasons, ItemWeTrakrUnwatchedEpisodes)
from tmdbhelper.lib.script.sync.watch_lists import ItemTraktWatchedEpisodes, ItemMDbListWatchedEpisodes, ItemSimklWatchedEpisodes, ItemWeTrakrWatchedEpisodes
from tmdbhelper.lib.script.sync.watch_lists import (
    ItemTraktWatchedSeasons, ItemMDbListWatchedSeasons, ItemSimklWatchedSeasons, ItemWeTrakrWatchedSeasons)
from xbmcgui import Dialog


class MenuAttributes:
    """
    choices
    """
    @cached_property
    def choices(self):
        return self.get_choices()

    def get_choices(self):
        from tmdbhelper.lib.addon.thread import ParallelThread

        def _threaditem(i):
            return i(self.tmdb_type, self.tmdb_id, self.season, self.episode).get_self()

        with BusyDialog():
            with ParallelThread([v for _, v in self.items.items()], _threaditem) as pt:
                item_queue = pt.queue
            choices = [i for i in item_queue if i]

        return choices

    """
    trakt_api
    """
    @cached_property
    def trakt_api(self):
        return self.get_trakt_api()

    def get_trakt_api(self):
        from tmdbhelper.lib.api.trakt.api import TraktAPI
        return TraktAPI()


class Menu(MenuAttributes):
    items = {
        'watched': ItemWatched,
        'watched_seasons': ItemTraktWatchedSeasons,
        'watched_episodes': ItemTraktWatchedEpisodes,
        'unwatched': ItemUnwatched,
        'unwatched_seasons': ItemTraktUnwatchedSeasons,
        'unwatched_episodes': ItemTraktUnwatchedEpisodes,
        'watchlist': ItemWatchlist,
        'collection': ItemCollection,
        'favorites': ItemFavorites,
        'userlist': ItemUserList,
        'dropped': ItemTraktDrop,
        'progress': ItemProgress,
        'comments': ItemComments,
        'rating': ItemRating,
    }

    def __init__(self, tmdb_type, tmdb_id, season=None, episode=None):
        self.tmdb_type = tmdb_type
        self.tmdb_id = tmdb_id
        self.season = season
        self.episode = episode

    def choose(self):
        if not self.choices:
            return -1
        if len(self.choices) == 1:
            return 0
        return Dialog().contextmenu([i.name for i in self.choices])

    def select(self, sync_type=None):
        if sync_type:
            self.items = {sync_type: self.items[sync_type]}
        x = self.choose()
        if x == -1:
            return
        self.choices[x].sync()


def sync_trakt_item(tmdb_type, tmdb_id, season=None, episode=None, sync_type=None):
    menu = Menu(tmdb_type, tmdb_id, season, episode)
    menu.select(sync_type)


class MDbListMenu(MenuAttributes):
    items = {
        'mdblist_watched': ItemMDbListWatched,
        'mdblist_watched_seasons': ItemMDbListWatchedSeasons,
        'mdblist_watched_episodes': ItemMDbListWatchedEpisodes,
        'mdblist_unwatched': ItemMDbListUnwatched,
        'mdblist_unwatched_seasons': ItemMDbListUnwatchedSeasons,
        'mdblist_unwatched_episodes': ItemMDbListUnwatchedEpisodes,
        'mdblist_watchlist': ItemMDbListWatchlist,
        'mdblist_collection': ItemMDbListCollection,
        'mdblist_list': ItemMDbList,
        'mdblist_managelists': ItemMDbListManage,
        'mdblist_drop': ItemMDbListDrop,
        'mdblist_clearprogress': ItemMDbListClearProgress,
        'mdblist_rating': ItemMDbListRating,
    }

    def __init__(self, tmdb_type, tmdb_id, season=None, episode=None):
        self.tmdb_type = tmdb_type
        self.tmdb_id = tmdb_id
        self.season = season
        self.episode = episode

    def choose(self):
        if not self.choices:
            return -1
        if len(self.choices) == 1:
            return 0
        return Dialog().contextmenu([i.name for i in self.choices])

    def select(self, sync_type=None):
        if sync_type:
            self.items = {sync_type: self.items[sync_type]}
        x = self.choose()
        if x == -1:
            return
        self.choices[x].sync()


def sync_mdblist_item(tmdb_type, tmdb_id, season=None, episode=None, sync_type=None):
    menu = MDbListMenu(tmdb_type, tmdb_id, season, episode)
    menu.select(sync_type)


class SimklMenu(MenuAttributes):
    items = {
        'simkl_watched': ItemSimklWatched,
        'simkl_watched_seasons': ItemSimklWatchedSeasons,
        'simkl_watched_episodes': ItemSimklWatchedEpisodes,
        'simkl_unwatched': ItemSimklUnwatched,
        'simkl_unwatched_seasons': ItemSimklUnwatchedSeasons,
        'simkl_unwatched_episodes': ItemSimklUnwatchedEpisodes,
        'simkl_watching': ItemSimklWatching,
        'simkl_plantowatch': ItemSimklPlanToWatch,
        'simkl_hold': ItemSimklHold,
        'simkl_drop': ItemSimklDrop,
        'simkl_clearprogress': ItemSimklClearProgress,
        'simkl_rating': ItemSimklRating,
    }

    def __init__(self, tmdb_type, tmdb_id, season=None, episode=None):
        self.tmdb_type = tmdb_type
        self.tmdb_id = tmdb_id
        self.season = season
        self.episode = episode
        self.direct = False

    def choose(self):
        if not self.choices:
            return -1
        # A Simkl episode has a single entry (Set as watched / unwatched), which used to run the moment Simkl options
        # was picked. Show the list anyway, unless one action was asked for by name (a skin button).
        if len(self.choices) == 1 and self.direct:
            return 0
        return Dialog().contextmenu([i.name for i in self.choices])

    def select(self, sync_type=None):
        if sync_type:
            self.items = {sync_type: self.items[sync_type]}
            self.direct = True
        x = self.choose()
        if x == -1:
            return
        self.choices[x].sync()


def sync_simkl_item(tmdb_type, tmdb_id, season=None, episode=None, sync_type=None):
    menu = SimklMenu(tmdb_type, tmdb_id, season, episode)
    menu.select(sync_type)


class WeTrakrMenu(MenuAttributes):
    items = {
        'wetrakr_watched': ItemWeTrakrWatched,
        'wetrakr_watched_seasons': ItemWeTrakrWatchedSeasons,
        'wetrakr_watched_episodes': ItemWeTrakrWatchedEpisodes,
        'wetrakr_unwatched': ItemWeTrakrUnwatched,
        'wetrakr_unwatched_seasons': ItemWeTrakrUnwatchedSeasons,
        'wetrakr_unwatched_episodes': ItemWeTrakrUnwatchedEpisodes,
        'wetrakr_watchlist': ItemWeTrakrPlanning,
        'wetrakr_hold': ItemWeTrakrHold,
        'wetrakr_drop': ItemWeTrakrDrop,
        'wetrakr_clearprogress': ItemWeTrakrClearProgress,
        'wetrakr_rating': ItemWeTrakrRating,
    }

    def __init__(self, tmdb_type, tmdb_id, season=None, episode=None):
        self.tmdb_type = tmdb_type
        self.tmdb_id = tmdb_id
        self.season = season
        self.episode = episode
        self.direct = False

    def choose(self):
        if not self.choices:
            return -1
        # Show the list even when one entry applies, unless one action was asked for by name (a skin button)
        if len(self.choices) == 1 and self.direct:
            return 0
        return Dialog().contextmenu([i.name for i in self.choices])

    def select(self, sync_type=None):
        if sync_type:
            self.items = {sync_type: self.items[sync_type]}
            self.direct = True
        x = self.choose()
        if x == -1:
            return
        self.choices[x].sync()


def sync_wetrakr_item(tmdb_type, tmdb_id, season=None, episode=None, sync_type=None):
    menu = WeTrakrMenu(tmdb_type, tmdb_id, season, episode)
    menu.select(sync_type)
