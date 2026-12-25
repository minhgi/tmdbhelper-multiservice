import re
import time
import hashlib
import datetime
import xbmc
from tmdbhelper.lib.items.artselect import _ArtworkSelector
from tmdbhelper.lib.addon.plugin import get_setting, fanarttv_art_enabled, get_artwork_quality, get_artwork_quality_key, convert_media_type
from tmdbhelper.lib.items.listitem import ListItem
from tmdbhelper.lib.files.bcache import BasicCache, BasicCacheService
from tmdbhelper.lib.api.tmdb.api import TMDb
from tmdbhelper.lib.api.fanarttv.api import FanartTV
from tmdbhelper.lib.addon.tmdate import set_timestamp, get_timestamp
from tmdbhelper.lib.addon.consts import IMAGEPATH_QUALITY_POSTER, IMAGEPATH_QUALITY_FANART, IMAGEPATH_QUALITY_THUMBS, IMAGEPATH_QUALITY_CLOGOS, IMAGEPATH_ALL, ARTWORK_BLACKLIST_POSTER, ARTWORK_BLACKLIST_FANART
from tmdbhelper.lib.addon.thread import ParallelThread
from tmdbhelper.lib.addon.logger import TimerList, kodi_log

IMAGEPATH_KEYS = {  # art key -> which of the quality tables it follows
    "fanart": IMAGEPATH_QUALITY_FANART,
    "tvshow.fanart": IMAGEPATH_QUALITY_FANART,
    "season.fanart": IMAGEPATH_QUALITY_FANART,
    "landscape": IMAGEPATH_QUALITY_THUMBS,
    "tvshow.landscape": IMAGEPATH_QUALITY_THUMBS,
    "season.landscape": IMAGEPATH_QUALITY_THUMBS,
    "clearlogo": IMAGEPATH_QUALITY_CLOGOS,
    "tvshow.clearlogo": IMAGEPATH_QUALITY_CLOGOS,
    "season.clearlogo": IMAGEPATH_QUALITY_CLOGOS,
    "thumb": IMAGEPATH_QUALITY_THUMBS,
    "tvshow.thumb": IMAGEPATH_QUALITY_THUMBS,
    "season.thumb": IMAGEPATH_QUALITY_THUMBS,
    "poster": IMAGEPATH_QUALITY_POSTER,
    "tvshow.poster": IMAGEPATH_QUALITY_POSTER,
    "season.poster": IMAGEPATH_QUALITY_POSTER
}


def get_imagepath_map(quality, poster=None, fanart=None):
    """Art key -> image path for a quality (0 original ... 3 low). The poster and fanart tables can follow their own level (the Poster / Fanart image quality settings);
    landscape, thumb and clearlogo always follow the default quality."""
    levels = {id(IMAGEPATH_QUALITY_POSTER): quality if poster is None else poster, id(IMAGEPATH_QUALITY_FANART): quality if fanart is None else fanart}
    return {k: table[levels.get(id(table), quality)] for k, table in IMAGEPATH_KEYS.items()}


def get_artwork_blacklist(poster, fanart):
    """Art keys fanart.tv may not replace TMDb's for (the TMDb image is the right size). With no override this equals ARTWORK_BLACKLIST[quality]."""
    return (ARTWORK_BLACKLIST_FANART if fanart >= 2 else []) + (ARTWORK_BLACKLIST_POSTER if poster >= 1 else [])


CACHE_DAYS = 10000
OLD_ITEM_DAYS = 30  # an item that cannot really change may be shown this long after its end, and is rebuilt after the list
SETTLED_AFTER_DAYS = 60  # a film or an episode this long after its release
BACKFILL_BLACKLIST = []  # GitHub #20: a season/episode poster now backfills from the show, same as fanart/clearlogo already did

# TheTVDB art follows the same artwork quality setting as TMDb. TVDB only has the full image (fanart 1920 px, logo 800 px)
# and a thumbnail, so the thumbnail is used when it is at least TVDB_THUMB_MIN_SHARE of the TMDb size for the chosen quality
# (quality 0 = original: always the full image). Thumbnail widths are not in the TVDB answer (thumbnailWidth is 0), so
# these are measured values (fanart 1920x1080 -> 640x360, logo 800x310 -> 400x155).
TVDB_THUMB_SUFFIX = '.thumb'  # same key suffix api/tvdb/artwork.py stores the thumbnail under ('fanart.thumb')
TVDB_THUMB_WIDTH = {'clearlogo': 400, 'fanart': 640}
TVDB_THUMB_MIN_SHARE = 0.8


def _tvdb_thumb_fits(tmdb_imagepath, kind):
    match = re.search(r'/w(\d+)$', tmdb_imagepath)  # '.../original' has no width: full image
    return bool(match) and TVDB_THUMB_WIDTH[kind] >= TVDB_THUMB_MIN_SHARE * int(match.group(1))


def get_tvdb_use_thumb(quality, fanart=None):
    return {
        'clearlogo': _tvdb_thumb_fits(IMAGEPATH_QUALITY_CLOGOS[quality], 'clearlogo'),
        'fanart': _tvdb_thumb_fits(IMAGEPATH_QUALITY_FANART[quality if fanart is None else fanart], 'fanart'),
    }


class ItemBuilder(_ArtworkSelector):
    _basic_cache_cls = BasicCache

    def __init__(self, tmdb_api=None, ftv_api=None, trakt_api=None, cache_only=False, log_timers=False, timer_lists: dict = None, tvdb_art_api=None, ftv_art_forced=False):
        self.ftv_art_forced = ftv_art_forced  # the skin path says fanarttv=true: fanart.tv art is wanted whatever the settings
        self.parent_tv = {}
        self.parent_season = {}
        self.tmdb_api = tmdb_api or TMDb()
        self.ftv_api = ftv_api or FanartTV()
        self.trakt_api = trakt_api
        self.tvdb_art_api = tvdb_art_api  # optional TheTVDB clearlogo/fanart gap-fill: lookups happen only when this is set
        self.tvdb_art_enabled = get_setting('tvdb_artwork')  # cached TVDB art is shown only while the setting is on
        self._cache = self._basic_cache_cls(filename='ItemBuilder.db')
        self._regex = re.compile(r'({})'.format('|'.join(IMAGEPATH_ALL)))
        self.parent_params = None
        self.cache_only = cache_only
        self.timer_lists = timer_lists if isinstance(timer_lists, dict) else {}
        self.log_timers = log_timers
        self.show_old = False  # set by a list that rebuilds old items once it is on screen
        self.old_items = {}

    def _timestamp(self, days=14):
        return set_timestamp(days * 24 * 3600)

    def _timeint(self, x, div=5):
        return int(x) // div

    def get_parents(self, tmdb_type, tmdb_id, season=None):
        with TimerList(self.timer_lists, f'{tmdb_type}.{tmdb_id}.{season}', log_threshold=0.05, logging=self.log_timers):
            if tmdb_type != 'tv' or not tmdb_id:
                return
            self.parent_tv = self.get_item(tmdb_type=tmdb_type, tmdb_id=tmdb_id)
            if season is None:
                return
            self.parent_season = self.get_item(tmdb_type=tmdb_type, tmdb_id=tmdb_id, season=season)

    def _current_season(self, tmdb_type, tmdb_id, season, season_item):
        """ GitHub #20: an episode compares itself only with its season. When the show's artwork changed after that season was stored, the season is
        rebuilt first (a season does compare itself with its show), so the show's art reaches the episode. Only when artwork is involved: a show
        that was refreshed for other reasons costs one cache read and nothing else. """
        show = self._cache.get_cache(self.get_cache_name(tmdb_type, tmdb_id))
        if not show or self._timeint(show['expires']) <= self._timeint(season_item['expires']):
            return season_item
        show_manual = any((show.get('artwork') or {}).get('manual', {}).values())
        season_manual = (season_item.get('artwork') or {}).get('manual', {})
        if not show_manual and not show.get('art_refresh') and not any(v for k, v in season_manual.items() if k[:7] == 'tvshow.'):
            return season_item
        kodi_log(f'ItemBuilder: season {season} of tv {tmdb_id} rebuilt, the show artwork changed', 1)
        return self.get_item(tmdb_type, tmdb_id, season) or season_item

    def map_artwork(self, artwork):
        """ Remaps artwork from TMDb to expected quality """
        imagepath_map = get_imagepath_map(get_artwork_quality(), get_artwork_quality('poster'), get_artwork_quality('fanart'))
        return {k: self._regex.sub(imagepath_map[k], v) for k, v in artwork.items() if v and k in imagepath_map}

    def join_base_artwork(self, base_artwork, base_items, prefix='', backfill=False):
        for k, v in base_artwork.items():
            if not v:
                continue
            if k[:7] == 'tvshow.':
                if not prefix:
                    base_items[k] = v
                continue
            k = f'{prefix}{k}'
            base_items[k] = v
        backfill_items = base_items.copy() if backfill else {}
        for k, v in backfill_items.items():
            if k[:7] != 'tvshow.':
                continue
            k = k.replace('tvshow.', '')
            if k in base_items:
                continue
            if k not in BACKFILL_BLACKLIST:
                base_items[k] = v
        return base_items

    def get_ftv_typeid(self, tmdb_type, item, season=None, tmdb_id=None):
        unique_ids = item['listitem'].get('unique_ids', {}) if item else {}
        if tmdb_type in ('movie', 'collection'):
            return (tmdb_id or unique_ids.get('tmdb'), 'movies')
        if tmdb_type == 'tv':
            if season is None:
                return (unique_ids.get('tvdb'), 'tv')
            return (unique_ids.get('tvshow.tvdb') or unique_ids.get('tvdb'), 'tv')
        return None, None

    def _get_ftv_artwork(self, tmdb_type, item, season=None, tmdb_id=None):
        with TimerList(self.timer_lists, 'item_ftv', log_threshold=0.05, logging=self.log_timers):
            artwork = None
            if not self.ftv_api:
                return
            ftv_id, ftv_type = self.get_ftv_typeid(tmdb_type, item, season, tmdb_id)
            if not ftv_type:
                return
            if not ftv_id:
                return -1 if ftv_type == 'movies' else None
            artwork = self.ftv_api.get_all_artwork(ftv_id, ftv_type, season)
        return artwork

    def _get_tvdb_artwork(self, tmdb_type, item, art, ftv_art):
        """ Gap-fill from TheTVDB. Only asked when TMDb and fanart.tv gave no clearlogo or no fanart.
        Returns {} when nothing is needed or TVDB has nothing, None when TVDB could not be reached (retried later). """
        with TimerList(self.timer_lists, 'item_tvdb', log_threshold=0.05, logging=self.log_timers):
            ftv_art = ftv_art or {}
            if all(art.get(k) or ftv_art.get(k) for k in ('clearlogo', 'fanart')):
                return {}
            return self.tvdb_art_api.get_artwork(tmdb_type, item['listitem'].get('unique_ids', {}), self.tmdb_api.language)

    def _needs_tvdb(self, item):
        return bool(self.tvdb_art_api) and not self.tvdb_art_api.cache_only and 'tvdb' not in item['artwork']  # cache-only TVDB cannot fetch, so an up-to-date item is not rebuilt for it

    def _get_tmdb_artwork(self, item):
        if not item or 'artwork' not in item:
            return {}
        return item['artwork'].setdefault(get_artwork_quality_key(), self.map_artwork(item['artwork'].get('tmdb')) or {})

    def get_artwork(self, item, tmdb_type, season=None, episode=None, base_item=None, prefix='', ftv_art=None):
        if not item:
            return

        # TMDb Artwork reconfigure quality and merge base_item
        item_artwork = self._get_tmdb_artwork(item)
        item_artwork = self.join_base_artwork(self._get_tmdb_artwork(base_item), item_artwork, prefix=prefix, backfill=True)
        item['artwork'][get_artwork_quality_key()] = item_artwork

        # FanartTV retrieve artwork and merge base_item
        ftv_art = ftv_art or item['artwork'].setdefault('fanarttv', {})
        if not ftv_art and episode is None:  # No episode art on ftv so don't look it up
            ftv_art = self._get_ftv_artwork(tmdb_type, base_item or item, season=season) or {}
        if ftv_art == -1:
            ftv_art = {}
        item['artwork']['fanarttv'] = ftv_art
        if base_item and 'artwork' in base_item:
            self.join_base_artwork(base_item['artwork'].get('fanarttv', {}), ftv_art, prefix=prefix, backfill=True)

        # TheTVDB gap-fill (optional). Movies and shows ask TVDB; seasons and episodes inherit the show's TVDB art
        if self.tvdb_art_api and 'tvdb' not in item['artwork']:
            if season is None and episode is None:
                tvdb_art = self._get_tvdb_artwork(tmdb_type, item, item_artwork, ftv_art)
            else:
                base_tvdb = base_item['artwork'].get('tvdb') if base_item and 'artwork' in base_item else {}  # None = the show has not been asked yet
                tvdb_art = None if base_tvdb is None else self.join_base_artwork(base_tvdb, {}, prefix=prefix, backfill=True)
            if tvdb_art is not None:  # None = TVDB unreachable: leave unset so a later build tries again
                item['artwork']['tvdb'] = tvdb_art
        return item

    MISSING_DAYS = 1 / 24  # a season or episode TMDb answered "not found" for is not asked again for an hour

    @staticmethod
    def _missing_name(tmdb_type, tmdb_id, season, episode):
        return f'missing.v1.{tmdb_type}.{tmdb_id}.{season}.{episode}'

    def _is_missing(self, tmdb_type, tmdb_id, season, episode):
        """ TMDb said "not found" for this season / episode lately (a season it lacks has no episodes either) """
        names = [self._missing_name(tmdb_type, tmdb_id, season, episode)]
        if episode is not None:
            names.append(self._missing_name(tmdb_type, tmdb_id, season, None))
        return any(self._cache.get_cache(name) for name in names)

    def get_tmdb_item(
            self, tmdb_type, tmdb_id, season=None, episode=None, base_item=None, manual_art=None,
            base_is_season=False, cache_refresh=False):
        if season == -1:
            return
        # Seasons / episodes a list builds from Trakt's numbering often do not exist at TMDb (a year as the season number, an episode past the end): TMDb
        # answers 404, which is not cached, so every build of every page asked again. Only a 404 is remembered (a timeout or an outage is not a "not
        # found"), only for seasons / episodes (a show or a movie missing at TMDb must not vanish from every list), and never when a refresh was asked for.
        remember = season is not None and not cache_refresh
        if remember and self._is_missing(tmdb_type, tmdb_id, season, episode):
            return
        started = time.monotonic()
        with TimerList(self.timer_lists, 'item_tmdb', log_threshold=0.05, logging=self.log_timers) as tl:
            details = self.tmdb_api.get_details_request(tmdb_type, tmdb_id, season, episode, cache_refresh=cache_refresh)
            if not details:
                if remember and getattr(self.tmdb_api, 'last_404', 0.0) >= started:
                    self._cache.set_cache({'missing': 1}, self._missing_name(tmdb_type, tmdb_id, season, episode), cache_days=self.MISSING_DAYS)
                if self.log_timers and tl.total_time > tl.log_threshold:  # TMDb API missing item so log fail time
                    kodi_log(f'item_tmdb -- get_details_request({tmdb_type},{tmdb_id},{season},{episode}) FAILED after {tl.total_time:.3f} sec', 1)
                return
            if season is not None:
                tmdb_type = 'season' if episode is None else 'episode'
            item = {
                'listitem': self.tmdb_api.mapper.get_info(
                    details, tmdb_type,
                    base_item=base_item['listitem'] if base_item else None,
                    base_is_season=base_is_season),
                'expires': self._timestamp(),
                'artwork': {}}
            item['artwork']['tmdb'] = item['artwork'][get_artwork_quality_key()] = item['listitem'].pop('art')
            if manual_art:
                item['artwork']['manual'] = manual_art
            item['listitem']['art'] = {}
        return item

    def _mpaa_current(self, item):
        """ GitHub #19: an item stored with another MPAA Rating Prefix (7.5.137 and older kept it under the plain name) is rebuilt; art picked by hand carries over """
        prefix = getattr(self.tmdb_api, 'mpaa_prefix', '')
        mpaa = ((item.get('listitem') or {}).get('infolabels') or {}).get('mpaa')
        return not prefix or not isinstance(mpaa, str) or not mpaa or mpaa.startswith(prefix)

    def get_cache_name(self, tmdb_type, tmdb_id, season=None, episode=None, salted=True):
        language = self.tmdb_api.language
        # Fallback to English decides which TMDb images are requested and which fanart.tv art is picked, both baked into the stored item.
        # Added to the name only when OFF (the default is on), like the language: existing caches stay valid, a change starts a fresh build.
        fallback = '' if not salted or getattr(self.tmdb_api, 'artlang_fallback', True) else '.nofb'
        # English plot fallback (GitHub issue #11) is baked into the stored plot: added only when ON (the default is off) and only for a language other
        # than English, so existing caches stay valid and a change starts a fresh build (2 = since 7.0.86, which also fills person biographies)
        if salted and language[:2] != 'en' and get_setting('force_english_plot_fallback'):
            fallback += '.enplot2'
        # MPAA Rating Prefix (GitHub #19) is baked into the stored mpaa: the plain name stays for 'Rated ' (the default up to 7.5.137), so those caches stay valid; any other value, the empty default included, has its own name
        mpaa_prefix = getattr(self.tmdb_api, 'mpaa_prefix', 'Rated ')
        if salted and mpaa_prefix != 'Rated ':
            fallback += '.mp' + hashlib.md5(mpaa_prefix.encode('utf-8')).hexdigest()[:6]
        return f'v2.{language}{fallback}.{tmdb_type}.{tmdb_id}.{season}.{episode}'

    def get_item(self, tmdb_type, tmdb_id, season=None, episode=None, cache_refresh=False):
        if not tmdb_type or not tmdb_id:
            return

        # Get cached item
        name = self.get_cache_name(tmdb_type, tmdb_id, season, episode)
        item = None if cache_refresh else self._cache.get_cache(name)
        if self.cache_only:
            return item

        # Get the parent tvshow/season for season/episode
        base_item = None
        base_name_season = None
        if season is not None:
            if episode is not None:
                base_name_season = season
            parent = self.parent_tv if base_name_season is None else self.parent_season
            base_name = self.get_cache_name(tmdb_type, tmdb_id, base_name_season)
            base_item = parent or self._cache.get_cache(base_name)
            if episode is not None and base_item and not parent and not cache_refresh:
                base_item = self._current_season(tmdb_type, tmdb_id, season, base_item)
            if base_item and not cache_refresh and not self._mpaa_current(base_item):  # a season / episode copies its mpaa from here (GitHub #19)
                base_item = self.get_item(tmdb_type, tmdb_id, base_name_season) or base_item

        if item and self.show_old and not cache_refresh and self._may_show_old(item, base_item, tmdb_type, season, episode):
            self.old_items[name] = (tmdb_type, tmdb_id, season, episode)  # shown as it is now, rebuilt by refresh_old()
            return item

        # Check that our current item hasn't expired and needs refreshing
        if item and get_timestamp(item['expires']) and self._mpaa_current(item):  # Our item hasn't expired (and carries today's MPAA Rating Prefix)
            # Check that our parent item doesn't have newer details that we need to merge
            if not base_item or self._timeint(base_item['expires']) <= self._timeint(item['expires']):  # No new details in parent item
                # Check that we aren't missing any artwork or need to remap artwork quality
                if not self.ftv_api or item['artwork'].get('fanarttv'):  # We have fanarttv artwork (or user disabled fanarttv)
                    if item['artwork'].get(get_artwork_quality_key()) and not self._needs_tvdb(item):  # We also have artwork at the correct quality level (and TVDB, if on, has been asked)
                        return item  # Our item is up-to-date so we return it
                # Else we've got current item details but we need to grab some artwork or remap quality
                prefix = 'tvshow.' if season is not None and episode is None else ''  # Seasons should map tvshow art with prefix
                item = self._cache.get_cache_fresh(name) or item  # written back below: never from the memory cache (7.5.178)
                item = self.get_artwork(item, tmdb_type, season, episode, base_item, prefix=prefix)  # Get art and map it
                return self._cache.set_cache(item, name, cache_days=CACHE_DAYS)  # Re-add our item to the cache with new details

        # Item isn't current so it needs a refresh but let's make sure we keep manually set artwork
        prefix = ''
        plain_name = self.get_cache_name(tmdb_type, tmdb_id, season, episode, salted=False)
        if item:
            item = self._cache.get_cache_fresh(name) or item  # the art picked by hand carries over from the stored item (7.5.178)
        previous = item or (self._cache.get_cache_fresh(plain_name) if plain_name != name else None)  # after a Fallback to English change the item is new: carry over the art picked by hand
        manual_art = previous['artwork'].get('manual', {}) if previous and episode is None else {}  # Episodes inherit season/tvshow art so don't have their own manual art
        manual_art = {k: v for k, v in manual_art.items() if v and '.' not in k}  # Only get main art and filter out parent prefixed items
        if season is not None:
            prefix = 'tvshow.' if episode is None else prefix  # Seasons should prefix tvshow parent art to avoid mixing
            base_artwork = base_item['artwork'].get('manual', {}) if base_item else {}  # Get parent manual art if available
            base_artwork = {k: v for k, v in base_artwork.items() if v}  # Filter out empties
            if cache_refresh or not base_item:  # No parent item or refreshing so let's try to get a new one
                base_item = self.get_item(tmdb_type, tmdb_id, base_name_season, cache_refresh=cache_refresh)
            manual_art = self.join_base_artwork(base_artwork, manual_art, prefix=prefix)  # Join our manual artwork with our base

        # Try to get FTV artwork (if IDs are available) in parallel thread at same time as item
        with ParallelThread(
                [tmdb_type] if episode is None else [],
                self._get_ftv_artwork, base_item or item,
                season=season, tmdb_id=tmdb_id) as pt:
            item = self.get_tmdb_item(
                tmdb_type, tmdb_id, season=season, episode=episode,
                base_item=base_item, manual_art=manual_art,
                base_is_season=base_name_season is not None,
                cache_refresh=cache_refresh)
            item_queue = pt.queue
        ftv_art = item_queue[0] if item_queue else None
        item = self.get_artwork(item, tmdb_type, season, episode, base_item, prefix=prefix, ftv_art=ftv_art)
        if not item:
            return  # TMDb could not be reached or has nothing: the stored item, hand-picked art included, stays as it is
        return self._cache.set_cache(item, name, cache_days=CACHE_DAYS)

    # ---- reading a whole list at once ----

    def preload(self, items):
        """ One query for every stored item (and parent) of a list, before it is built item by item """
        try:
            names, keys = [], []
            for i in items:
                if 'next_page' in i:
                    continue
                labels = i.get('infolabels') or {}
                mediatype = labels.get('mediatype')
                if not mediatype:
                    continue
                tmdb_type = convert_media_type(mediatype, 'tmdb', parent_type=True)
                ids = i.get('unique_ids') or {}
                child = mediatype in ['season', 'episode']
                tmdb_id = ids.get('tvshow.tmdb') if child else ids.get('tmdb')
                if not tmdb_type or not tmdb_id:
                    continue
                season = labels.get('season', 0) if child else None
                episode = labels.get('episode') if mediatype == 'episode' else None
                names.append(self.get_cache_name(tmdb_type, tmdb_id, season, episode))
                if season is not None:
                    keys.append((tmdb_type, tmdb_id, season, episode))
                    if not self.parent_tv:
                        names.append(self.get_cache_name(tmdb_type, tmdb_id))
                    if episode is not None and not self.parent_season:
                        names.append(self.get_cache_name(tmdb_type, tmdb_id, season))
            absent = set(self._cache.preload(names))
            marks = []
            for tmdb_type, tmdb_id, season, episode in keys:  # "TMDb has no such season / episode" is looked up for these
                if self.get_cache_name(tmdb_type, tmdb_id, season, episode) not in absent:
                    continue
                marks.append(self._missing_name(tmdb_type, tmdb_id, season, episode))
                if episode is not None:
                    marks.append(self._missing_name(tmdb_type, tmdb_id, season, None))
            if marks:
                self._cache.preload(marks)
        except Exception as exc:
            kodi_log(f'ItemBuilder: preload failed - {exc!r}', 1)

    # ---- showing an old item at once and rebuilding it afterwards ----

    @staticmethod
    def _released_before(premiered, days):
        try:
            text = str(premiered)
            released = datetime.date(int(text[0:4]), int(text[5:7]), int(text[8:10]))
        except (ValueError, TypeError, IndexError):
            return False
        return (datetime.date.today() - released).days > days

    def _may_show_old(self, item, base_item, tmdb_type, season, episode):
        """ True only when age is the sole reason to rebuild the item, it ran out less than OLD_ITEM_DAYS ago, and it cannot really change """
        try:
            expires = item['expires']
            if get_timestamp(expires) or not get_timestamp(int(expires) + OLD_ITEM_DAYS * 86400):
                return False
            if not self._mpaa_current(item):
                return False
            if base_item and self._timeint(base_item['expires']) > self._timeint(item['expires']):
                return False
            if self.ftv_api and not item['artwork'].get('fanarttv'):
                return False
            if not item['artwork'].get(get_artwork_quality_key()) or self._needs_tvdb(item):
                return False
            labels = item['listitem']['infolabels']
            if (tmdb_type == 'movie' and season is None) or episode is not None:
                return self._released_before(labels.get('premiered'), SETTLED_AFTER_DAYS)
            if tmdb_type != 'tv':
                return False
            show = labels if season is None else base_item['listitem']['infolabels']
            return show.get('status') in ('Ended', 'Canceled')
        except (KeyError, TypeError, ValueError, AttributeError):
            return False

    def refresh_old(self, seconds=15, limit=40):
        """ Rebuild what was shown old: shows and films first, then seasons, then episodes. Stops on time, shutdown or playback.
        True when everything that was shown old is current now. """
        items = list(self.old_items.values())[:limit]
        self.old_items = {}
        self.show_old = False
        self.parent_tv = {}
        self.parent_season = {}
        self._cache.drop_preloaded()
        if not items:
            return True
        monitor = xbmc.Monitor()
        ends = time.monotonic() + seconds
        done = []

        def rebuild(key):
            if time.monotonic() > ends or monitor.abortRequested() or xbmc.getCondVisibility('Player.HasVideo'):
                return
            item = self.get_item(*key)
            if item and get_timestamp(item.get('expires')):
                done.append(key)

        class _Rebuild(ParallelThread):
            thread_max = 4

        for level in (lambda k: k[2] is None, lambda k: k[2] is not None and k[3] is None, lambda k: k[3] is not None):
            batch = [k for k in items if level(k)]
            if batch:
                with _Rebuild(batch, rebuild):
                    pass
        return len(done) == len(items)  # False: something is still old or missing

    def get_item_artwork(self, artwork, art_dict=None, is_season=False):
        def set_artwork(details=None, blacklist=None):
            if not details:
                return
            if not blacklist:
                art_dict.update(details)
                return
            for k, v in details.items():
                if not v:
                    continue
                if k in blacklist and art_dict.get(k):
                    continue
                art_dict[k] = v
        art_dict = {} if art_dict is None else art_dict
        quality, poster_quality, fanart_quality = get_artwork_quality(), get_artwork_quality('poster'), get_artwork_quality('fanart')
        tmdb_art = artwork.get(get_artwork_quality_key()) or self.map_artwork(artwork.get('tmdb', {}))
        if not (self.ftv_art_forced or fanarttv_art_enabled()):  # no fanart.tv option is on: TMDb art only (GitHub issue #9); the saved value of "Prefer TMDb first" does not matter then
            set_artwork(tmdb_art)
        elif get_setting('fanarttv_secondpref'):  # read now, not at import: a long-running service must follow a settings change
            set_artwork(artwork.get('fanarttv'))
            set_artwork(tmdb_art, blacklist=['landscape'] if is_season else [])
        else:
            set_artwork(tmdb_art)
            set_artwork(artwork.get('fanarttv'), blacklist=get_artwork_blacklist(poster_quality, fanart_quality))
        if self.tvdb_art_enabled:  # gap-fill only: never replaces TMDb, fanart.tv or manual art. Read-time gate so turning the setting off takes effect at once
            tvdb_use_thumb = get_tvdb_use_thumb(quality, fanart_quality)
            tvdb_art = artwork.get('tvdb') or {}
            for k, v in tvdb_art.items():
                if k.endswith(TVDB_THUMB_SUFFIX):  # the smaller image of the key before it, picked below
                    continue
                if tvdb_use_thumb.get(k.rsplit('.', 1)[-1]):  # items built before 7.0.70 have no thumbnail: they keep the full image
                    v = tvdb_art.get(f'{k}{TVDB_THUMB_SUFFIX}') or v
                if v and not art_dict.get(k):
                    art_dict[k] = v
        set_artwork(artwork.get('manual'))
        return art_dict

    def _undo_iterprops(self, item, tmdb_type, tmdb_id, season, episode):
        if 'infoproperties_basic' not in item:
            name = self.get_cache_name(tmdb_type, tmdb_id, season, episode)
            item = self._cache.get_cache_fresh(name) or item  # written back below: never from the memory cache (7.5.178)
            item['infoproperties_basic'] = {
                k: v for k, v in item['listitem']['infoproperties'].items()
                if not re.match(r'.*\.[0-9]*\..*', k)}  # Filter out indexed properties to leave only basic props
            name = self.get_cache_name(tmdb_type, tmdb_id, season, episode)
            self._cache.set_cache(item, name, cache_days=CACHE_DAYS)  # Set back to cache
        item['listitem']['infoproperties'] = item['infoproperties_basic']  # Set filtered ip to ip
        return item

    def _calendar_trakt_plot(self, li):
        """ A Trakt calendar row (episode or movie) carries Trakt's overview, which is English, as the property 'calendar_plot' and not as its plot: the plot of the row
        is TMDb's, in the user's language. Trakt's text is only the last resort when TMDb gave none: always for English, otherwise only while 'English plot
        fallback' is on. The property is removed either way so no skin sees it. """
        text = li.infoproperties.pop('calendar_plot', None)
        if not text or (li.infolabels.get('plot') or '').strip():
            return
        if self.tmdb_api.iso_language == 'en' or get_setting('force_english_plot_fallback'):
            li.infolabels['plot'] = text

    def get_listitem(self, i, use_iterprops=True):
        li = self._get_listitem(i, use_iterprops)
        self._calendar_trakt_plot(li)
        return li

    def _get_listitem(self, i, use_iterprops=True):
        li = ListItem(parent_params=self.parent_params, **i)
        mediatype = li.infolabels.get('mediatype')
        tmdb_type = li.tmdb_type
        tmdb_id = li.unique_ids.get('tvshow.tmdb') if mediatype in ['season', 'episode'] else li.unique_ids.get('tmdb')
        season = li.infolabels.get('season', 0) if mediatype in ['season', 'episode'] else None
        episode = li.infolabels.get('episode') if mediatype == 'episode' else None
        if mediatype == 'episode' and not episode and tmdb_id and li.infoproperties.get('calendar_code'):  # a calendar episode not placed in TMDb's numbering (anime "E3"): there is no episode to look up, so it carries the show's artwork
            show = self.get_item('tv', tmdb_id)
            if show and 'artwork' in show:
                art = self.get_item_artwork(show['artwork'])
                li.art = {**art, **{f'tvshow.{k}': art[k] for k in ('poster', 'fanart') if art.get(k)}}
            return li
        item = self.get_item(tmdb_type, tmdb_id, season, episode)
        if not item or 'listitem' not in item:
            return li
        if not use_iterprops:
            item = self._undo_iterprops(item, tmdb_type, tmdb_id, season, episode)
        li.set_details(item['listitem'], override=True)  # Old method for override checked (if self.tmdb_api.iso_language == 'en') to override only for non-English but lets standardise behaviour
        li.art = self.get_item_artwork(item['artwork'], is_season=mediatype in ['season', 'episode'])
        if mediatype == 'episode':
            # GitHub #20: art picked by hand for this episode's season (Manage Artwork on an episode edits its season), for the TV calendar's landscape
            # rows. In an episode's 'manual' art the keys without '.' are the season's picks; the show's picks are 'tvshow.*'.
            manual = (item.get('artwork') or {}).get('manual') or {}
            picked = manual.get('landscape') or manual.get('fanart')
            if picked:
                li.infoproperties['season_wide_art'] = picked
            from tmdbhelper.lib.items.anime_enrichment import apply_anime_overlay
            apply_anime_overlay(li, self.tmdb_api.iso_language)   # anime episode titles/plots/stills (setting "Anime episode enrichment"); not stored in the item cache. The plot follows the language rule of overlay_plot
        return li


class ItemBuilderService(ItemBuilder):
    _basic_cache_cls = BasicCacheService  # Use a different mem cache queue level for service to write out more frequently since it runs continuously
