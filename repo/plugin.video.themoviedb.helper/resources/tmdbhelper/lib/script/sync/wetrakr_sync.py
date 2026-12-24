from tmdbhelper.lib.files.ftools import cached_property
from tmdbhelper.lib.addon.plugin import get_localized, get_setting, executebuiltin
from tmdbhelper.lib.addon.dialog import BusyDialog
from tmdbhelper.lib.addon.logger import kodi_log
from xbmcgui import Dialog

SERVICE_NAME = 'WeTrakr'


def has_entries(value):
    """ True when a WeTrakr answer part (an array, or an object of arrays per target) holds anything """
    if isinstance(value, dict):
        return any(has_entries(v) for v in value.values())
    if isinstance(value, (list, tuple, set)):
        return any(has_entries(v) for v in value)
    return bool(value)


def read_outcome(response):
    """ What a write answered, as (status, detail): 'ok', 'already' (WeTrakr says the title already has that state) or 'failed'.

    A 2xx answer is not enough: WeTrakr answers 200 with counts of what changed under `added` / `removed`, and names what it did not do under
    `notFound` (id not resolved), `existing` or `errored` (e.g. "Already watched!", "Nothing to remove"). A season or a show can be partly done
    (some episodes changed, the rest listed as errored), so anything that really changed counts as done first; only an answer that changed nothing
    is 'already' (the title was in that state) or 'failed'. """
    if response is None:
        return 'failed', 'no answer from WeTrakr'
    code = response.status_code
    try:
        data = response.json()
    except ValueError:
        data = None
    if code == 404 and isinstance(data, dict) and data.get('error') == 'NO_SESSION':
        return 'already', 'no resume point left on WeTrakr'  # DELETE /scrobble/playing with nothing paused (live-probed 2026-11-21)
    if not 200 <= code < 300:
        return 'failed', f'HTTP {code}'
    if data is None:
        return 'ok', ''
    if not isinstance(data, dict):
        return 'ok', ''
    if has_entries(data.get('added')) or has_entries(data.get('removed')):
        return 'ok', ''
    if has_entries(data.get('notFound')) or has_entries(data.get('not_found')):
        return 'failed', 'WeTrakr could not find the title'
    if has_entries(data.get('existing')):
        return 'already', 'already in that state on WeTrakr'
    errored = data.get('errored') or data.get('errors')
    if has_entries(errored):
        if 'already' in f'{errored}'.lower() or 'nothing to remove' in f'{errored}'.lower():
            return 'already', 'already in that state on WeTrakr'
        return 'failed', 'WeTrakr refused the change'
    return 'ok', ''


class ItemWeTrakrSyncBase:
    """ Base of the WeTrakr context menu items (Set as watched / unwatched, Reset resume position, Add rating).

    Everything is sent by TMDb id and TMDb numbering (WeTrakr resolves titles by TMDb id; seasons and episodes of a show by number in the nested
    shows > seasons > episodes form). Nothing is written to the local WeTrakrSync.db by hand (the rating write-through of ItemWeTrakrRating and the
    cleared resume point apart; set as watched / unwatched read the watched marks again, see resync_watched): after an
    accepted write the saved last_activities answer is dropped, so the list refreshed right afterwards asks WeTrakr again and reads the changed data
    (the same path a finished play takes).
    The menu is built from local data only (no request); an item is hidden when the local copy says it does not apply.
    """

    allow_seasons = True
    allow_episodes = True
    preconfigured = True

    def __init__(self, tmdb_type, tmdb_id, season=None, episode=None):
        self.tmdb_type = tmdb_type
        self.tmdb_id = tmdb_id
        self.season = season
        self.episode = episode

    # --- API + local copy ---

    @cached_property
    def wetrakr_api(self):
        from tmdbhelper.lib.api.wetrakr.api import WeTrakrAPI
        return WeTrakrAPI()

    @cached_property
    def wetrakr_syncdata(self):
        return self.wetrakr_api.wetrakr_syncdata

    @cached_property
    def is_authorized(self):
        return bool(self.wetrakr_api.is_authorized)

    # --- Item type ---

    @cached_property
    def wetrakr_type(self):
        if self.tmdb_type == 'movie':
            return 'movie'
        if self.tmdb_type != 'tv':
            return None
        if self.season is None:
            return 'show'
        if self.episode is None:
            return 'season'
        return 'episode'

    @cached_property
    def is_allowed_type(self):
        if self.wetrakr_type is None:
            return False
        if self.wetrakr_type == 'season':
            return self.allow_seasons
        if self.wetrakr_type == 'episode':
            return self.allow_episodes
        return True

    # --- Payloads ---

    @cached_property
    def tmdb_int(self):
        try:
            return int(self.tmdb_id)
        except (TypeError, ValueError):
            return None

    def tracking_payload(self, status='watched'):
        """ Body of POST /sync/tracking and /sync/tracking/remove/all (the same shape). A season or episode is the nested form, by number. """
        if self.tmdb_int is None:
            return {}
        ids = {'tmdb': self.tmdb_int}
        if self.wetrakr_type == 'movie':
            return {'movies': [{'ids': ids, 'status': status}]}
        if self.wetrakr_type == 'show':
            return {'shows': [{'ids': ids, 'status': status}]}
        if self.wetrakr_type == 'season':
            return {'shows': [{'ids': ids, 'status': status, 'seasons': [{'number': int(self.season)}]}]}
        if self.wetrakr_type == 'episode':
            return {'shows': [{'ids': ids, 'status': status, 'seasons': [
                {'number': int(self.season), 'episodes': [{'number': int(self.episode)}]}]}]}
        return {}

    def playing_payload(self):
        """ Body of DELETE /scrobble/playing: the movie, or the show and its episode (a resume point exists for those only) """
        if self.tmdb_int is None:
            return {}
        if self.wetrakr_type == 'movie':
            return {'movie': {'ids': {'tmdb': self.tmdb_int}}}
        if self.wetrakr_type == 'episode':
            return {'show': {'ids': {'tmdb': self.tmdb_int}}, 'episode': {'season': int(self.season), 'number': int(self.episode)}}
        return {}

    def rating_payload(self, rating=None):
        """ Body of POST /sync/ratings (with a rating) and /sync/ratings/remove (without). A season or episode is nested under its show by number. """
        if self.tmdb_int is None:
            return {}
        ids = {'tmdb': self.tmdb_int}
        extra = {} if rating is None else {'rating': rating}
        if self.wetrakr_type == 'movie':
            return {'movies': [{'ids': ids, **extra}]}
        if self.wetrakr_type == 'show':
            return {'shows': [{'ids': ids, **extra}]}
        if self.wetrakr_type == 'season':
            return {'shows': [{'ids': ids, 'seasons': [{'number': int(self.season), **extra}]}]}
        if self.wetrakr_type == 'episode':
            return {'shows': [{'ids': ids, 'seasons': [
                {'number': int(self.season), 'episodes': [{'number': int(self.episode), **extra}]}]}]}
        return {}

    # --- API call ---

    def call_api(self, method, path, payload):
        if not payload:
            return None
        with BusyDialog():
            return self.wetrakr_api.user_request(method, path, body=payload)

    # --- Local state (no request) ---

    def get_sync_value(self, key):
        """ One value of this item's row in the local copy; None when there is no row or it cannot be read. Never starts a sync. """
        try:
            db_type = 'movie' if self.tmdb_type == 'movie' else 'tv'
            season = self.season if self.wetrakr_type in ('season', 'episode') else None
            episode = self.episode if self.wetrakr_type == 'episode' else None
            item_id = self.wetrakr_syncdata.get_name(db_type, self.tmdb_id, season, episode)
            values = self.wetrakr_syncdata.cache.get_values(item_id=item_id, keys=(key,))
            return values[0] if values else None
        except Exception:
            return None

    @cached_property
    def watched_known(self):
        """ The local copy knows the watched state only while the watched read-back setting is on (it is empty otherwise) """
        return bool(get_setting('wetrakr_watchedindicators'))

    @cached_property
    def local_item_id(self):
        db_type = 'movie' if self.tmdb_type == 'movie' else 'tv'
        season = self.season if self.wetrakr_type == 'episode' else None
        episode = self.episode if self.wetrakr_type == 'episode' else None
        return self.wetrakr_syncdata.get_name(db_type, self.tmdb_id, season, episode)

    def shown_playcount(self):
        """ Play count of the focused list item when it is this movie / episode, else None (unknown). Local, no request: the fallback for when the
        local copy is empty because the watched read-back is off (the same idea as Simkl's episode_is_watched). """
        try:
            from tmdbhelper.lib.addon.plugin import get_infolabel
            if self.wetrakr_type == 'episode':
                shown = (get_infolabel('ListItem.Property(item.season)') or get_infolabel('ListItem.Season'),
                         get_infolabel('ListItem.Property(item.episode)') or get_infolabel('ListItem.Episode'))
                if shown != (f'{self.season}', f'{self.episode}'):
                    return None
            elif self.wetrakr_type == 'movie':
                if get_infolabel('ListItem.UniqueID(tmdb)') != f'{self.tmdb_id}':
                    return None
            else:
                return None
            return int(get_infolabel('ListItem.PlayCount') or 0)
        except Exception:
            return None

    @cached_property
    def watched_state(self):
        """ True / False when the watched state is known without a request, None when it is not.
        Read-back on: the local copy (movie / episode: it has a play; show / season: at least one episode is watched).
        Read-back off: the focused list item's play count, for a movie or episode only. """
        if self.watched_known:
            if self.wetrakr_type in ('movie', 'episode'):
                return bool(self.get_sync_value('plays'))
            return bool(self.get_sync_value('watched_episodes'))
        count = self.shown_playcount()
        return None if count is None else count > 0

    def set_local_planning(self, planned):
        """ Write Plan to Watch membership of this movie / show through to the local copy (the read that follows replaces it with WeTrakr's own
        list). Only while the data is read back ("Get watched indicators"), as for the rating. """
        if not self.watched_known or self.wetrakr_type not in ('movie', 'show') or self.tmdb_int is None:
            return
        try:
            cache = self.wetrakr_syncdata.cache
            item_id = self.wetrakr_syncdata.get_name('movie' if self.tmdb_type == 'movie' else 'tv', self.tmdb_id)
            if not planned:
                cache.execute_sql('UPDATE simplecache SET planning_at=NULL WHERE id=?', (item_id,))
                return
            from datetime import datetime, timezone
            stamp = datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%S.000Z')
            cache.execute_sql(cache.statement_insert_or_ignore('simplecache', ('id',)), (item_id,))
            cache.execute_sql(
                'UPDATE simplecache SET planning_at=?, item_type=?, tmdb_type=?, tmdb_id=? WHERE id=?',
                (stamp, self.wetrakr_type, 'movie' if self.tmdb_type == 'movie' else 'tv', self.tmdb_int, item_id))
        except Exception as exc:
            kodi_log(f'WeTrakr: plan to watch not written to the local copy - {type(exc).__name__}', 1)

    # --- Result ---

    @cached_property
    def sync_response(self):
        return self.get_sync_response()

    def get_sync_response(self):
        raise NotImplementedError

    @cached_property
    def outcome(self):
        return read_outcome(self.sync_response)

    @cached_property
    def is_successful_sync(self):
        return self.outcome[0] == 'ok'

    def reset_lastactivities(self):
        """ The write moved WeTrakr's stamps: forget the saved last_activities so the next list read looks again """
        try:
            self.wetrakr_syncdata.reset_lastactivities()
        except Exception as exc:
            kodi_log(f'WeTrakr: last activities not reset - {type(exc).__name__}', 1)

    def display_dialog(self):
        status, detail = self.outcome
        if status == 'ok':
            msg = get_localized(32297)
        elif status == 'already':
            Dialog().ok(self.name, f'{self.name}: {detail}.')
            return
        else:
            kodi_log(f'WeTrakr {self.__class__.__name__} {self.tmdb_type} {self.tmdb_id}: failed - {detail}', 1)
            from tmdbhelper.lib.addon import outbox
            if outbox.saved_recently('wetrakr'):
                return   # 7.5.67: saved for later (the pop-up said so): "failed" would contradict it
            msg = get_localized(32296)
        Dialog().ok(self.name, msg.format(SERVICE_NAME, self.tmdb_type, 'TMDb', self.tmdb_id))

    def refresh_containers(self, force=False):
        from tmdbhelper.lib.addon import outbox
        if not force and self.outcome[0] == 'failed' and not outbox.saved_recently('wetrakr'):   # 7.5.68: a saved mark shows in the list
            return
        from tmdbhelper.lib.script.method.kodi_utils import reload_widgets
        executebuiltin('Container.Refresh')
        from tmdbhelper.lib.items.widget_cache import item_scope
        from tmdbhelper.lib.items.widget_cache import item_titles
        reload_widgets(shows=item_scope(self), titles=item_titles(self))

    def _cross_sync(self):
        """ No-op hook: Set as watched / unwatched override it to mirror the action to the other services """

    def sync(self):
        _ = self.sync_response
        if self.outcome[0] != 'failed':
            self.reset_lastactivities()
        self.display_dialog()
        self.refresh_containers()
        if self.is_successful_sync:  # something changed on WeTrakr ('already' changes nothing and could add a second play elsewhere)
            self._cross_sync()

    # --- Menu gate ---

    def get_self(self):
        if not self.is_authorized:
            return None
        if not get_setting('service_wetrakr'):
            return None
        if not self.is_allowed_type:
            return None
        return self

    @cached_property
    def name(self):
        return self.get_name()

    def get_name(self):
        raise NotImplementedError


def resync_watched(syncdata):
    """ Read the watched marks again right after a watched / unwatched write (made in the WeTrakr menu, or copied here from another menu), so the
    WeTrakr menu opened next offers the option that applies: it is built from the saved marks only and never reads WeTrakr itself. Only while the
    watched marks are read back. A read that fails keeps the saved marks. """
    if not get_setting('wetrakr_watchedindicators'):
        return
    try:
        syncdata.sync('show', ('plays',), forced=True)  # one read covers movies and episodes
    except Exception as exc:
        kodi_log(f'WeTrakr: watched marks not read again - {type(exc).__name__}', 1)


class ItemWeTrakrWatchedState(ItemWeTrakrSyncBase):
    """ Base of the two entries that change the watched marks: the saved marks are read again before the result is shown """

    def reset_lastactivities(self):
        super().reset_lastactivities()
        with BusyDialog():
            resync_watched(self.wetrakr_syncdata)


class ItemWeTrakrWatched(ItemWeTrakrWatchedState):
    """ Mark a movie / show / season / episode as watched: POST /sync/tracking with status watched, allow_rewatch false (a title the account already
    watched is answered "Already watched!" and nothing is logged twice). A show is marked as a whole; a season or episode by number.
    Offered unless the watched state is known to be watched (a show / season is always offered: its total is not stored). """

    def get_self(self):
        if not super().get_self():
            return None
        if self.watched_state and self.wetrakr_type in ('movie', 'episode'):
            return None
        return self

    def get_name(self):
        return get_localized(16103)  # "Set as watched"

    def reset_lastactivities(self):
        if self.wetrakr_type == 'movie':  # WeTrakr takes a movie off Plan to Watch when it is watched (live-probed 2026-11-28)
            self.set_local_planning(False)
        super().reset_lastactivities()

    def get_sync_response(self):
        payload = self.tracking_payload('watched')
        if payload:
            payload['allow_rewatch'] = False
        return self.call_api('POST', '/sync/tracking', payload)

    def clear_resume_point(self):
        """ A title set as watched must not keep a resume point. WeTrakr drops the paused row itself when a play is logged (live-probed 2026-11-21:
        the playing list is empty right after), so only the local row is cleared, at once, instead of waiting for the next playback read. """
        if self.wetrakr_type not in ('movie', 'episode') or self.outcome[0] == 'failed':
            return
        clear_local_resume_point(self.wetrakr_syncdata, self.local_item_id)

    def sync(self):
        _ = self.sync_response
        self.clear_resume_point()
        if self.outcome[0] != 'failed':
            self.reset_lastactivities()
        self.display_dialog()
        self.refresh_containers()
        if self.is_successful_sync:
            self._cross_sync()

    def _cross_sync(self):
        from tmdbhelper.lib.script.sync.cross_sync import mirror_watched_from_wetrakr
        mirror_watched_from_wetrakr(self.tmdb_type, self.tmdb_id, self.season, self.episode, remove=False)


class ItemWeTrakrUnwatched(ItemWeTrakrWatchedState):
    """ Remove every play of a movie / show / season / episode: POST /sync/tracking/remove/all with status watched (remove alone takes only the
    latest play). Offered unless the watched state is known to be unwatched (a show / season: no watched episode in the local copy). """

    def get_self(self):
        if not super().get_self():
            return None
        if self.watched_state is False:
            return None
        return self

    def get_name(self):
        return get_localized(16104)  # "Set as unwatched"

    def get_sync_response(self):
        return self.call_api('POST', '/sync/tracking/remove/all', self.tracking_payload('watched'))

    def clear_resume_point(self):
        """ An item set as unwatched must not keep a resume point. WeTrakr takes the watched plays away but leaves a paused row it holds for the same
        movie / episode (a part-way rewatch, say), and the In-Progress lists still show a show with a paused episode (live-probed 2026-11-29, seeded
        show). Same as the Trakt entry, which also clears its playback progress. It is deleted BEFORE the plays are removed: deleted after, WeTrakr
        puts the show back on its Watching list (live-probed both orders: before = Watching and paused rows both empty afterwards).
        DELETE /scrobble/playing answers 404 when nothing is paused: that is not shown.
        A show or a season has no paused row of its own: the paused rows of the episodes inside it go (clear_paused_in_scope). """
        if self.wetrakr_type in ('show', 'season'):
            with BusyDialog():
                clear_paused_in_scope(self.wetrakr_api, self.tmdb_int, seasons=None if self.wetrakr_type == 'show' else [self.season])
            return
        if self.wetrakr_type not in ('movie', 'episode'):
            return
        try:
            self.call_api('DELETE', '/scrobble/playing', self.playing_payload())
        except Exception as exc:
            kodi_log(f'WeTrakr: resume point not cleared - {type(exc).__name__}', 1)
        clear_local_resume_point(self.wetrakr_syncdata, self.local_item_id)

    def sync(self):
        self.clear_resume_point()
        _ = self.sync_response
        if self.outcome[0] != 'failed':
            self.reset_lastactivities()
        self.display_dialog()
        self.refresh_containers()
        if self.is_successful_sync:
            self._cross_sync()

    def _cross_sync(self):
        from tmdbhelper.lib.script.sync.cross_sync import mirror_watched_from_wetrakr
        mirror_watched_from_wetrakr(self.tmdb_type, self.tmdb_id, self.season, self.episode, remove=True)


class ItemWeTrakrClearProgress(ItemWeTrakrSyncBase):
    """ Delete the resume point (paused row) of a movie / episode without marking it unwatched: DELETE /scrobble/playing.
    Offered only while the local copy holds a resume point, which needs the resume point read-back setting. """
    allow_seasons = False

    @cached_property
    def is_allowed_type(self):
        return self.wetrakr_type in ('movie', 'episode')

    def get_self(self):
        if not super().get_self():
            return None
        if not self.get_sync_value('paused_progress'):
            return None
        return self

    def get_name(self):
        return get_localized(38209)  # "Reset resume position"

    def get_sync_response(self):
        return self.call_api('DELETE', '/scrobble/playing', self.playing_payload())

    def sync(self):
        _ = self.sync_response
        if self.outcome[0] != 'failed':
            from tmdbhelper.lib.monitor import resume_cleared
            resume_cleared.note(self.tmdb_type, self.tmdb_id, self.season, self.episode)
            from tmdbhelper.lib.script.sync.cross_sync import mirror_clear_progress
            mirror_clear_progress('wetrakr', self.tmdb_type, self.tmdb_id, self.season, self.episode)
            clear_local_resume_point(self.wetrakr_syncdata, self.local_item_id)
            self.reset_lastactivities()
        self.display_dialog()
        self.refresh_containers()


def clear_local_resume_point(syncdata, item_id):
    try:
        syncdata.cache.execute_sql('UPDATE simplecache SET paused_progress=NULL, paused_at=NULL WHERE id=?', (item_id,))
    except Exception:
        pass


def _as_int(value):
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def clear_paused_in_scope(api, tmdb_id, seasons=None, episodes=None):
    """ Before an unwatched mark of a SHOW, a SEASON or ticked seasons / episodes: delete the paused rows (resume points) of the episodes inside it.
    WeTrakr's remove/all takes the plays away but keeps every paused row, and the In-Progress lists still show a show with a paused episode
    (live-probed 2026-11-29, seeded show: season and whole-show remove/all both left both paused rows). A show-only DELETE /scrobble/playing
    answers 400, so one DELETE per paused episode, found by one read of GET /sync/tracking/playing/episodes made now (an action, not a menu
    build; it also finds a pause made on another device since the last sync). Runs BEFORE the plays are removed: deleted after, WeTrakr puts the
    show back on its Watching list (same probe, delete-first order checked for season, show and ticked episodes).
    seasons / episodes both None = the whole show; seasons = whole season numbers; episodes = {season: [numbers]}. Returns how many were
    deleted. Never raises; a read that fails clears nothing (the unwatched mark itself still goes ahead). """
    try:
        show = _as_int(tmdb_id)
        if show is None:
            return 0
        ok, rows = api.get_list('/sync/tracking/playing/episodes')
        if not ok:
            kodi_log('WeTrakr: resume points of the show not read, none cleared', 1)
            return 0
        whole = {_as_int(s) for s in seasons or ()}
        picked = {_as_int(s): {_as_int(n) for n in numbers or ()} for s, numbers in (episodes or {}).items()}
        everything = seasons is None and episodes is None
        syncdata = api.wetrakr_syncdata
        cleared = 0
        for row in rows or ():
            if _as_int(((row or {}).get('show_ids') or {}).get('tmdb')) != show:
                continue
            season, number = _as_int(row.get('season_number')), _as_int(row.get('number'))
            if season is None or number is None:
                continue
            if not (everything or season in whole or number in picked.get(season, ())):
                continue
            api.user_request('DELETE', '/scrobble/playing', body={'show': {'ids': {'tmdb': show}}, 'episode': {'season': season, 'number': number}})
            clear_local_resume_point(syncdata, syncdata.get_name('tv', show, season, number))
            cleared += 1
        return cleared
    except Exception as exc:
        kodi_log(f'WeTrakr: resume points of the show not cleared - {type(exc).__name__}', 1)
        return 0


class ItemWeTrakrRating(ItemWeTrakrSyncBase):
    """ Rate a movie / show / season / episode on WeTrakr (0-10, one decimal is kept by WeTrakr; 0 removes the rating, as the other services' items do).

    Add / change: POST /sync/ratings         {"movies": [{"ids": {"tmdb": N}, "rating": X}]}  (shows; seasons and episodes nested by number)
    Remove:       POST /sync/ratings/remove  the same without rating
    The rating is read back (7.5.7, WeTrakrSyncRatings, one list of the account's ratings, read again only when WeTrakr's ratings stamp moves) into the
    local copy, with the watched read-back ("Get watched indicators" on): the entry then says "Change rating (X)" (X as stored: 8.5 stays 8.5), else
    "Add rating". The dialog takes whole numbers 0-10 (as Simkl's). Rating changes nothing else on the account (live-probed 2026-11-21: Watching, Plan to
    Watch, watched and resume lists unchanged after rating a movie, a show, a season and an episode), so the entry needs no "is it in the library" gate. """

    @cached_property
    def current_rating(self):
        """ The rating the local copy holds, 0 when there is none or the ratings are not read back (they come with "Get watched indicators") """
        if not self.watched_known:
            return 0
        try:
            return float(self.get_sync_value('rating') or 0)
        except (TypeError, ValueError):
            return 0

    def get_name(self):
        if self.current_rating:
            return f'{get_localized(32489)} ({self.current_rating:g})'  # "Change rating (X)"
        return get_localized(32485)  # "Add rating"

    @cached_property
    def rating_item_id(self):
        db_type = 'movie' if self.tmdb_type == 'movie' else 'tv'
        season = self.season if self.wetrakr_type in ('season', 'episode') else None
        episode = self.episode if self.wetrakr_type == 'episode' else None
        return self.wetrakr_syncdata.get_name(db_type, self.tmdb_id, season, episode)

    def update_rating_in_db(self):
        """ Write the accepted rating through to the local copy so the next menu shows it at once (the read that follows replaces it with WeTrakr's own
        row). Only while the ratings are read back: with it off the copy holds no ratings and must not start collecting some. """
        rating = getattr(self, '_rating_value', None)
        if rating is None or not self.watched_known or self.outcome[0] == 'failed':
            return
        try:
            cache = self.wetrakr_syncdata.cache
            if not rating:
                cache.execute_sql('UPDATE simplecache SET rating=NULL, rated_at=NULL WHERE id=?', (self.rating_item_id,))
                return
            from datetime import datetime, timezone
            stamp = datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%S.000Z')
            season = int(self.season) if self.wetrakr_type in ('season', 'episode') else None
            episode = int(self.episode) if self.wetrakr_type == 'episode' else None
            cache.execute_sql(cache.statement_insert_or_ignore('simplecache', ('id',)), (self.rating_item_id,))
            cache.execute_sql(
                'UPDATE simplecache SET rating=?, rated_at=?, item_type=?, tmdb_type=?, tmdb_id=?, season_number=?, episode_number=? WHERE id=?',
                (float(rating), stamp, self.wetrakr_type, 'movie' if self.tmdb_type == 'movie' else 'tv', self.tmdb_int, season, episode, self.rating_item_id))
        except Exception as exc:
            kodi_log(f'WeTrakr: rating not written to the local copy - {type(exc).__name__}', 1)

    def get_sync_response(self):
        try:
            x = int(Dialog().numeric(0, f'{self.name} (0-10)'))
        except ValueError:
            return None  # cancelled: _rating_value stays unset
        if x < 0 or x > 10:
            return None
        self._rating_value = x
        from tmdbhelper.lib.script.sync.rating import get_rating_header
        self.name = get_rating_header(x, self.current_rating)  # popup title; read before the new value is stored
        if x == 0:
            return self.call_api('POST', '/sync/ratings/remove', self.rating_payload())
        return self.call_api('POST', '/sync/ratings', self.rating_payload(x))

    def sync(self):
        _ = self.sync_response  # shows the input dialog, then sends
        if not hasattr(self, '_rating_value'):
            return  # cancelled or out of range
        self.update_rating_in_db()
        if self.outcome[0] != 'failed':
            self.reset_lastactivities()
        self.display_dialog()
        self.refresh_containers()
        if self.outcome[0] != 'failed':
            from tmdbhelper.lib.script.sync.cross_sync import mirror_rating_from_wetrakr
            mirror_rating_from_wetrakr(self.tmdb_type, self.tmdb_id, self.season, self.episode, self._rating_value)


# The lists an add to Plan to Watch takes a title off, by title type. A movie: Dropped (either list takes it off the other); a watched movie stays
# watched and is on both lists, a paused movie keeps its resume point (all live-probed 2026-11-28). A show moves from the list it is on.
PLANNING_CHECK_LISTS = {'movie': ('dropped',), 'show': ('watching', 'waiting', 'watched', 'hold', 'dropped')}
WETRAKR_LIST_NAMES = {'watching': 'Watching', 'waiting': 'Waiting', 'watched': 'Watched', 'hold': 'On Hold', 'dropped': 'Dropped'}


class ItemWeTrakrPlanning(ItemWeTrakrSyncBase):
    """ Add a movie / show to Plan to Watch, or remove it (7.5.55). The menu offers the one that applies by the local copy (no request); with the
    read-back off the copy says nothing and only Add is offered (WeTrakr answers 'existing' for a title already there).
    Add: the lists the add would take the title off are read first, and the user is asked before a title is moved; if a list cannot be read,
    nothing is sent. POST /sync/tracking status planning. Remove: POST /sync/tracking/remove, which names that list only (plays stay). """

    allow_seasons = False
    allow_episodes = False
    cancelled = False

    @cached_property
    def is_allowed_type(self):
        return self.wetrakr_type in ('movie', 'show')

    @cached_property
    def remove(self):
        return bool(self.watched_known and self.get_sync_value('planning_at'))

    def get_name(self):
        return get_localized(32292 if self.remove else 32291)  # "Add to watchlist" / "Remove from watchlist", as Simkl's Plan to Watch entry

    def list_holding(self):
        """ (checked, list or None): which list, of those an add would take the title off, has it now. checked False = a list could not be read """
        with BusyDialog():
            for status in PLANNING_CHECK_LISTS[self.wetrakr_type]:
                ok, rows = self.wetrakr_api.get_list(f'/sync/tracking/{status}/{self.wetrakr_type}s')
                if not ok:
                    return False, None
                if any(f"{((row or {}).get('ids') or {}).get('tmdb')}" == f'{self.tmdb_int}' for row in rows):
                    return True, status
        return True, None

    def get_sync_response(self):
        payload = self.tracking_payload('planning')
        if not payload:
            return None
        if self.remove:
            return self.call_api('POST', '/sync/tracking/remove', payload)
        checked, holding = self.list_holding()
        if not checked:
            from tmdbhelper.lib.addon import outbox
            if not outbox.would_save('wetrakr'):
                return None
            # paused with the queue on: the write is refused here and kept; the lists are read again just before it is sent (7.5.71)
            return self.call_api('POST', '/sync/tracking', payload)
        if holding and not Dialog().yesno(self.name, get_localized(32847).format(WETRAKR_LIST_NAMES[holding])):
            self.cancelled = True
            return None
        return self.call_api('POST', '/sync/tracking', payload)

    @cached_property
    def outcome(self):
        status, detail = read_outcome(self.sync_response)
        if status == 'failed' and self.remove and self.sync_response is not None:
            try:
                errored = f"{self.sync_response.json().get('errored') or ''}".lower()
            except Exception:
                errored = ''
            if 'nothing to remove' in errored:
                return 'already', 'not on the Plan to Watch list on WeTrakr'
        return status, detail

    def sync(self):
        _ = self.sync_response
        if self.cancelled:
            return
        if self.outcome[0] != 'failed':
            self.set_local_planning(not self.remove)  # 'already' says the list holds (or does not hold) it, so the copy is made to agree
            self.reset_lastactivities()
        self.display_dialog()
        self.refresh_containers()
        if self.is_successful_sync:
            self._cross_sync()

    def _cross_sync(self):
        from tmdbhelper.lib.script.sync.cross_sync import mirror_watchlist_from_wetrakr
        mirror_watchlist_from_wetrakr(self.tmdb_type, self.tmdb_id, self.remove)


class ItemWeTrakrStatus(ItemWeTrakrSyncBase):
    """ Put a title on one of WeTrakr's status lists (7.5.28), or take it off that list (the local copy says which; POST /sync/tracking/remove
    with the status). A show, and for Dropped (7.5.54) a movie too; never a season or an episode. A watched movie that is dropped keeps its plays: it
    is then on both the watched and the dropped list, and restoring takes it off the dropped list only (live-probed 2026-11-28). POST /sync/tracking with the show and its status: moving a show to a new
    list takes it off the previous one and its plays stay (live-probed 2026-11-25); a show already on that list is answered under `existing`,
    which read_outcome reports as 'already'. """

    allow_seasons = False
    allow_episodes = False
    status = None  # the WeTrakr status written
    list_types = ('show',)  # what this status can be given to (WeTrakr refuses hold on a movie)

    def get_self(self):
        if not super().get_self():
            return None
        if self.wetrakr_type not in self.list_types:
            return None
        _ = self.remove
        return self

    @cached_property
    def remove(self):
        if not self.watched_known:
            return False
        try:
            self.wetrakr_syncdata.sync('show', ('hold_at',))  # read only when the list stamps moved
        except Exception:
            pass
        return bool(self.get_sync_value(f'{self.status}_at'))

    def get_sync_response(self):
        path = '/sync/tracking/remove' if self.remove else '/sync/tracking'
        return self.call_api('POST', path, self.tracking_payload(self.status))

    @cached_property
    def outcome(self):
        status, detail = read_outcome(self.sync_response)
        if status == 'failed' and self.remove and self.sync_response is not None:
            try:
                errored = f"{self.sync_response.json().get('errored') or ''}".lower()
            except Exception:
                errored = ''
            if 'nothing to remove' in errored:
                return 'already', 'not on that list on WeTrakr'
        return status, detail

    def set_local_status(self):
        """ The copy follows our own change at once: onto this list means off the other and off Plan to Watch """
        if not self.watched_known or self.tmdb_int is None:
            return
        try:
            cache = self.wetrakr_syncdata.cache
            item_id = self.wetrakr_syncdata.get_name('movie' if self.tmdb_type == 'movie' else 'tv', self.tmdb_id)
            if self.remove:
                cache.execute_sql(f'UPDATE simplecache SET {self.status}_at=NULL WHERE id=?', (item_id,))
                return
            self.set_local_planning(False)
            cache.execute_sql(cache.statement_insert_or_ignore('simplecache', ('id',)), (item_id,))
            cache.execute_sql(
                'UPDATE simplecache SET hold_at=?, dropped_at=?, item_type=?, tmdb_type=?, tmdb_id=? WHERE id=?',
                ('1' if self.status == 'hold' else None, '1' if self.status == 'dropped' else None,
                 self.wetrakr_type, 'movie' if self.tmdb_type == 'movie' else 'tv', self.tmdb_int, item_id))
        except Exception as exc:
            kodi_log(f'WeTrakr: on hold / dropped not written to the local copy - {type(exc).__name__}', 1)

    def reset_lastactivities(self):
        if self.outcome[0] != 'failed':
            self.set_local_status()
        super().reset_lastactivities()


class ItemWeTrakrHold(ItemWeTrakrStatus):
    """ Put a show on hold (WeTrakr status hold; the On Hold list) """
    status = 'hold'

    def get_name(self):
        return get_localized(32559 if self.remove else 32829)  # "Remove from hold" / "Put on hold"


class ItemWeTrakrDrop(ItemWeTrakrStatus):
    """ Drop a show or a movie (WeTrakr status dropped; the Dropped list) """
    status = 'dropped'
    list_types = ('show', 'movie')

    def get_name(self):
        if self.remove:
            return get_localized(32561)  # "Remove from dropped"
        return get_localized(32560 if self.wetrakr_type == 'movie' else 32577)  # "Drop" / "Drop show"
