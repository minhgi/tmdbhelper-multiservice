import xbmcgui
from tmdbhelper.lib.addon.plugin import get_infolabel, get_condvisibility, get_localized, get_setting, get_skindir
from tmdbhelper.lib.addon.logger import kodi_try_except, kodi_log
from jurialmunkey.window import get_property, get_current_window
from tmdbhelper.lib.monitor.common import CommonMonitorFunctions, SETMAIN_ARTWORK, SETPROP_RATINGS
from tmdbhelper.lib.monitor.itemdetails import ListItemDetails
from tmdbhelper.lib.monitor.readahead import ListItemReadAhead, READAHEAD_CHANGED, READAHEAD_COMPLETED
from tmdbhelper.lib.monitor.baseitem import BaseItemSkinDefaults
from tmdbhelper.lib.monitor.skinsettings import SkinSettings
from tmdbhelper.lib.items.listitem import ListItem
from tmdbhelper.lib.files.bcache import BasicCache
from tmdbhelper.lib.addon.thread import SafeThread
from tmdbhelper.lib.monitor.studioicons import StudioIcons
from threading import Lock

CV_USE_LISTITEM = (
    "!Skin.HasSetting(TMDbHelper.ForceWidgetContainer) + "
    "!Window.IsActive(script-tmdbhelper-recommendations.xml) + ["
    "!Skin.HasSetting(TMDbHelper.UseLocalWidgetContainer) | String.IsEmpty(Window.Property(TMDbHelper.WidgetContainer))] + ["
    "Window.IsVisible(movieinformation) | "
    "Window.IsVisible(musicinformation) | "
    "Window.IsVisible(songinformation) | "
    "Window.IsVisible(addoninformation) | "
    "Window.IsVisible(pvrguideinfo) | "
    "Window.IsVisible(tvchannels) | "
    "Window.IsVisible(tvguide)]")

CV_USE_LOCAL_CONTAINER = "Skin.HasSetting(TMDbHelper.UseLocalWidgetContainer)"


class ListItemInfoGetter():

    def get_infolabel(self, info, position=0):
        return get_infolabel(f'{self._container_item.format(position)}{info}')

    def get_condvisibility(self, info, position=0):
        return get_condvisibility(f'{self._container_item.format(position)}{info}')

    def get_item_identifier(self, position=0):
        return str((
            'current_listitem_v5.1.17',
            self.get_infolabel('dbtype', position),
            self.get_infolabel('dbid', position),
            self.get_infolabel('IMDBNumber', position),
            self.get_infolabel('title', position) or self.get_infolabel('label', position),
            self.get_infolabel('tvshowtitle', position),
            self.get_infolabel('year', position),
            self.get_infolabel('season', position),
            self.get_infolabel('episode', position),))

    # ==========
    # PROPERTIES
    # ==========

    @property
    def cur_item(self):
        return self.get_item_identifier()

    @property
    def cur_window(self):
        return get_current_window()

    @property  # CHANGED _cur_window
    def widget_id(self):
        window_id = self._cur_window if get_condvisibility(CV_USE_LOCAL_CONTAINER) else None
        return get_property('WidgetContainer', window_id=window_id, is_type=int)

    @property  # CHANGED _widget_id and assign
    def container(self):
        return f'Container({self._widget_id}).' if self._widget_id else 'Container.'

    @property  # CHANGED _container
    def container_item(self):
        return 'ListItem.' if get_condvisibility(CV_USE_LISTITEM) else f'{self._container}ListItem({{}}).'

    @property
    def container_content(self):
        return get_infolabel('Container.Content()')

    # ==================
    # COMPARISON METHODS
    # ==================

    def is_same_item(self, update=False):
        self._cur_item = self.cur_item
        if self._cur_item == self._pre_item:
            return self._cur_item
        if update:
            self._pre_item = self._cur_item

    def is_same_window(self, update=True):
        # _cur_window is already set by setup_current_container() which
        # always runs before this method in both on_listitem and imgmon paths
        if self._cur_window == self._pre_window:
            return self._cur_window
        if update:
            self._pre_window = self._cur_window

    # ================
    # SETUP PROPERTIES
    # ================

    def setup_current_container(self):
        """ Cache property getter return values for performance """
        self._cur_window = self.cur_window
        self._widget_id = self.widget_id
        self._container = self.container
        self._container_item = self.container_item


class ListItemMonitorFunctions(CommonMonitorFunctions, ListItemInfoGetter):
    def __init__(self, parent):
        super(ListItemMonitorFunctions, self).__init__()
        self._cur_item = 0
        self._pre_item = 1
        self._cur_window = 0
        self._pre_window = 1
        self._cache = BasicCache(filename=f'QuickService.db')
        self._ignored_labels = ['..', get_localized(33078).lower(), get_localized(209).lower()]
        self._listcontainer = None
        self._last_listitem = None
        self._skin_settings = None  # Skin settings read once for the item being finalised
        self._container_lock = Lock()  # Only taken around adding an item to the container; never held while waiting on anything else
        self._readahead = None
        self._readahead_thread = None
        self._item = None
        self.property_prefix = 'ListItem'
        self._clearfunc_wp = {'func': None}
        self._clearfunc_lc = {'func': None}
        self._readahead_li = get_setting('service_listitem_read_ahead')  # Allows readahead queue of next ListItems when idle
        self._pre_artwork_thread = None
        self._baseitem_skindefaults = BaseItemSkinDefaults()
        self._parent = parent

    # ==========
    # PROPERTIES
    # ==========

    @property
    def listcontainer_id(self):
        return int(get_infolabel('Skin.String(TMDbHelper.MonitorContainer)') or 0)

    @property
    def listcontainer(self):
        return self.get_listcontainer(self._cur_window, self._listcontainer_id)

    @property
    def baseitem_properties(self):
        infoproperties = {}
        for k, v, func in self._baseitem_skindefaults[get_skindir()]:
            if func == 'boolean':
                infoproperties[k] = 'True' if all([self.get_condvisibility(i) for i in v]) else None
                continue
            try:
                value = next(j for j in (self.get_infolabel(i) for i in v) if j)
                value = func(value) if func else value
                infoproperties[k] = value
            except StopIteration:
                infoproperties[k] = None
        return infoproperties

    # =======
    # GETTERS
    # =======

    def get_listcontainer(self, window_id=None, container_id=None):
        if not window_id or not container_id:
            return
        if not get_condvisibility(f'Control.IsVisible({container_id})'):
            return -1
        return container_id

    # ================
    # SETUP PROPERTIES
    # ================

    def setup_current_container(self):
        """ Cache property getter return values for performance """
        super().setup_current_container()
        self._listcontainer_id = self.listcontainer_id
        self._listcontainer = self.listcontainer

    def setup_current_item(self):
        self._item = ListItemDetails(self, position=0)
        self._item.setup_current_listitem()

    # =========
    # FUNCTIONS
    # =========

    def clear_properties(self, ignore_keys=None):
        super().clear_properties(ignore_keys=ignore_keys)

    def add_item_listcontainer(self, listitem, window_id=None, container_id=None):
        try:
            _win = xbmcgui.Window(window_id or self._cur_window)  # Note get _win separate from _lst
            _lst = _win.getControl(container_id or self._listcontainer)  # Note must get _lst in same func as addItem else crash
        except Exception:
            _lst = None
        if not _lst:
            return
        _lst.addItem(listitem)  # Note dont delay adding listitem after retrieving list else memory reference changes
        return listitem

    # =======
    # ACTIONS
    # =======

    def add_listcontainer_item(self, listitem, window_id=None, container_id=None):
        """ Adds listitem to the hidden container and makes it the last item. Held together under one lock so that a worker
        that is re-adding an earlier item can never come after a later item has been added. """
        with self._container_lock:
            self.add_item_listcontainer(listitem, window_id, container_id)
            self._last_listitem = listitem

    def update_listcontainer_item(self, item, listitem, artwork=None, ratings=None, window_id=None, container_id=None):
        """ Kodi's render thread reads an item that was added to the container without a lock, so artwork and ratings that
        arrive later are not set on the added item: a new item is built with them and added in its place.
        The item is built outside the lock (building is slow). Does nothing when a later item (or the blank exit item) has
        taken the place of listitem. window_id and container_id are those of the first add. Returns the new item. """
        if not artwork and not ratings:
            return
        if self._last_listitem is not listitem:
            return
        new_listitem = item.get_builtitem(extra_art=artwork, extra_properties=ratings)
        with self._container_lock:
            if self._last_listitem is not listitem:
                return
            self.add_item_listcontainer(new_listitem, window_id, container_id)
            self._last_listitem = new_listitem
        return new_listitem

    def clear_listcontainer(self):
        """ Adds the blank item, and stops the last item's artwork and ratings from adding it back """
        with self._container_lock:
            self.add_item_listcontainer(ListItem().get_listitem())
            self._last_listitem = None

    def on_finalise_listcontainer(self, process_artwork=True, process_ratings=True):
        """ Constructs ListItem adds to hidden container
        process_artwork=True: Optional bool to process artwork
        process_ratings=True: Optional bool to process ratings
        Processing of artwork and ratings is done in a background thread to avoid locking main loop
        """
        _item = self._item
        _item.get_additional_properties(self.baseitem_properties)
        # Read now: the OMDb thread replaces the item's infoproperties later
        _icons = None
        if self._skin_settings and self._skin_settings.is_enabled('EnableStudioIcons'):
            _details = _item._itemdetails
            try:  # an icon problem must not cost the title its info and ratings
                _icons = StudioIcons(_details.tmdb_type, _details.listitem.get('infoproperties'))
            except Exception as exc:
                kodi_log(f'Studio icons: {exc!r}', 1)
        _listitem = _item.get_builtitem(extra_properties=dict(_icons.ready) if _icons else None)
        _pre_item = self._pre_item
        _detailed = {'artwork': None, 'ratings': None}

        if _pre_item != self.cur_item:
            return

        _window_id, _container_id = self._cur_window, self._listcontainer  # The re-add goes to the list of this first add
        self.add_listcontainer_item(_listitem, _window_id, _container_id)

        def _process_artwork():
            _artwork = _item.get_builtartwork()
            _artwork.update(_item.get_image_manipulations(built_artwork=_artwork, use_winprops=True))
            _detailed['artwork'] = _artwork

        def _process_ratings():
            _ratings = _item.get_all_ratings() or {}
            _ratings = _ratings.get('infoproperties')
            _detailed['ratings'] = _ratings

        def _process_artwork_ratings():
            self.get_property('IsUpdatingRatings', 'True')

            # Thread ratings and artwork processing
            t_artwork = SafeThread(target=_process_artwork) if process_artwork else None
            t_ratings = SafeThread(target=_process_ratings) if process_ratings else None
            t_icons = SafeThread(target=_icons.create) if _icons and _icons.missing else None
            t_artwork.start() if t_artwork else None
            t_ratings.start() if t_ratings else None
            t_icons.start() if t_icons else None

            # Wait for threads to join before readding listitem
            t_artwork.join() if t_artwork else None
            t_ratings.join() if t_ratings else None
            t_icons.join(2) if t_icons else None  # a slow image server must not hold back the ratings; the icon is then there next time

            self.get_property('IsUpdatingRatings', clear_property=True)

            # Check focused item is still the same before updating
            if _pre_item != self.cur_item:
                return

            self._parent.images_monitor._pre_item = _pre_item

            self.update_listcontainer_item(
                _item, _listitem,
                artwork=_detailed['artwork'] if process_artwork else None,
                ratings={**((_detailed['ratings'] if process_ratings else None) or {}), **(dict(_icons.ready) if _icons else {})} or None,
                window_id=_window_id, container_id=_container_id)

        if process_artwork or process_ratings or (_icons and _icons.missing):
            t = SafeThread(target=_process_artwork_ratings)
            t.start()

    def on_finalise_winproperties(self, process_artwork=True, process_ratings=True):
        _item = self._item
        _item.get_additional_properties(self.baseitem_properties)
        _pre_item = self._pre_item

        if _pre_item != self.cur_item:
            return

        # Proces artwork in a thread
        def _process_artwork():
            _artwork = _item.get_builtartwork()
            _artwork_properties = set()

            if _pre_item != self.cur_item:
                return

            with self._parent.mutex_lock:
                self._parent.images_monitor.remote_artwork[_pre_item] = _artwork.copy()
                self._parent.images_monitor.update_artwork()
                self.set_iter_properties(_artwork, SETMAIN_ARTWORK, property_object=_artwork_properties)
                self.clear_property_list(SETMAIN_ARTWORK.difference(_artwork_properties))

        # Process ratings in a thread
        def _process_ratings():
            _details = _item.get_all_ratings() or {}
            _ratings_properties = set()

            with self._parent.mutex_lock:
                if _pre_item != self.cur_item:
                    return
                self.set_iter_properties(_details.get('infoproperties', {}), SETPROP_RATINGS, property_object=_ratings_properties)
                self.clear_property_list(SETPROP_RATINGS.difference(_ratings_properties))

        def _process_artwork_ratings():
            self.get_property('IsUpdatingRatings', 'True')

            # Thread ratings and artwork processing
            t_artwork = SafeThread(target=_process_artwork) if process_artwork else None
            t_ratings = SafeThread(target=_process_ratings) if process_ratings else None
            t_artwork.start() if t_artwork else None
            t_ratings.start() if t_ratings else None

            # Wait for threads to join before readding listitem
            t_artwork.join() if t_artwork else None
            t_ratings.join() if t_ratings else None

            self.get_property('IsUpdatingRatings', clear_property=True)

        if process_artwork or process_ratings:
            t = SafeThread(target=_process_artwork_ratings)
            t.start()

        with self._parent.mutex_lock:
            # Copy previous properties for clearing intersection
            prev_properties = self.properties.copy()
            self.properties = set()

            # Set our properties
            self.set_properties(_item._itemdetails.listitem, self.baseitem_properties)

            ignore_keys = prev_properties.intersection(self.properties)
            ignore_keys.update(SETPROP_RATINGS)
            ignore_keys.update(SETMAIN_ARTWORK)
            for k in prev_properties - ignore_keys:
                self.clear_property(k)

    def on_finalise(self):
        func = self.on_finalise_listcontainer if self._listcontainer else self.on_finalise_winproperties
        skin_settings = self._skin_settings or SkinSettings()
        func(
            process_artwork=not skin_settings.is_enabled('DisableArtwork'),
            process_ratings=not skin_settings.is_enabled('DisableRatings'))
        self.get_property('IsUpdating', clear_property=True)

    def on_readahead(self):
        # No readahead if disabled by user
        if not self._readahead_li:
            return

        # No readahead in info dialog
        if get_condvisibility(CV_USE_LISTITEM):
            return

        # No readahead has started, or the item/window it was built for is gone (a finished queue stays idle until then)
        if not self._readahead or (self._readahead._pre_window, self._readahead._pre_item) != (self._cur_window, self._cur_item):
            self._readahead = ListItemReadAhead(self, self._cur_window, self._cur_item)

        # A finished readahead thread must be joined: an unjoined thread keeps its OS semaphore for good (one leaked
        # per thread, every poll tick, was the service's ~5 handles/s climb)
        if self._readahead_thread is not None and not self._readahead_thread.is_alive():
            if getattr(self._readahead_thread, '_success', True):  # SafeThread.join() would run a never-started target inline
                self._readahead_thread.join()
            self._readahead_thread = None

        # Queue exhausted: sit idle until the item changes (no thread needed on every poll tick)
        if self._readahead._completed:
            return

        # One readahead step at a time: a step still running means the next poll tick has nothing to start
        if self._readahead_thread is not None:
            return

        # Readahead next item and if the main item changes in the meantime we reset to None
        readahead = self._readahead

        def _next_readahead():
            if readahead._locked:
                return
            status = readahead.next_readahead()
            if status == READAHEAD_COMPLETED:
                readahead._completed = True
            if status != READAHEAD_CHANGED:
                return
            if self._readahead is readahead:
                self._readahead = None

        # Readahead is threaded to avoid locking up main lookup while loop
        t = SafeThread(target=_next_readahead)
        self._readahead_thread = t
        t.start()

    @kodi_try_except('lib.monitor.listitem.on_listitem')
    def on_listitem(self):
        self.setup_current_container()

        # We want to set a special container but it doesn't exist so exit
        if self._listcontainer == -1:
            return

        # Check if the item has changed before retrieving details again
        if self.is_same_window(update=True) and self.is_same_item(update=True):
            return self.on_readahead()

        # Ignore some special folders like next page and parent folder
        if (self.get_infolabel('Label') or '').lower().split(' (', 1)[0] in self._ignored_labels:
            return self.on_exit()

        # Read the skin settings once for this item
        self._skin_settings = SkinSettings()

        # Set a property for skins to check if item details are updating
        self.get_property('IsUpdating', 'True')

        # Get the current listitem details for the details lookup
        self.setup_current_item()

        # Get item details
        uncached_func = self._clearfunc_lc if self._listcontainer else self._clearfunc_wp
        self._item.get_itemdetails(**uncached_func)

        # Identify the focused item for skins (e.g. Arctic Fuse 3 builds its Cast/Crew rows from these)
        self.set_property('monitor.tmdb_id', self._item._itemdetails.tmdb_id or None)
        self.set_property('monitor.tmdb_type', self._item._itemdetails.tmdb_type or None)
        self.set_property('monitor.season', self._item._season or None)
        self.set_property('monitor.episode', self._item._episode or None)

        # Get library stats for person
        if not self._skin_settings.is_enabled('DisablePersonStats'):
            self._item.get_person_stats()

        # Finish up setting our details to the container/window
        self.on_finalise()

    @kodi_try_except('lib.monitor.listitem.on_context_listitem')
    def on_context_listitem(self):
        if not self._last_listitem:
            return
        _id_dialog = xbmcgui.getCurrentWindowDialogId()
        _id_d_list = self.get_listcontainer(_id_dialog, self._listcontainer_id)
        if not _id_d_list or _id_d_list == -1:
            return
        _id_window = xbmcgui.getCurrentWindowId()
        _id_w_list = self.get_listcontainer(_id_window, self._listcontainer_id)
        if not _id_w_list or _id_w_list == -1:
            return
        self.add_item_listcontainer(self._last_listitem, _id_dialog, _id_d_list)

    def on_scroll(self):
        return

    def on_exit(self, is_done=True):

        if self._listcontainer:
            self.clear_listcontainer()

        self.clear_properties()

        if is_done:
            self.get_property('IsUpdating', clear_property=True)
