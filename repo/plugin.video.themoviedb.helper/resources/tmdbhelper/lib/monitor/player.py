from xbmc import Player
from json import loads
from threading import RLock
from jurialmunkey.parser import boolean
from jurialmunkey.window import get_property
from tmdbhelper.lib.monitor.average_rating import get_average_rating, keep_episode_imdb
from tmdbhelper.lib.monitor.images import ImageFunctions
from tmdbhelper.lib.monitor.common import CommonMonitorFunctions, SETPROP_RATINGS, SETMAIN_ARTWORK
from tmdbhelper.lib.addon.plugin import get_condvisibility, get_infolabel, get_current_setting as get_setting
from tmdbhelper.lib.addon.thread import SafeThread
from tmdbhelper.lib.addon.logger import kodi_log


SEEK_SETTLE_DELAY = 3  # seconds without another seek before the new position is posted to Trakt
SEEK_LOCK_WAIT = 5  # seconds a stop waits for a skip re-post that is being sent, so Trakt gets the stop after it
EXTERNAL_GUARD_DELAY = 12  # seconds the observer waits at the end of playback before checking whether the playing add-on already reported it

# Add-ons that report their own playback, and the services each one reports to: {addon id: {service: reports(setting)}}.
# setting(key) reads one of that add-on's settings ('' when unset). Keep the conditions the same as the add-on's own.
EXTERNAL_OWNERS = {
    'plugin.video.seren': {
        'trakt': lambda s: bool(s('trakt.auth')) and s('trakt.enabled') == 'true' and s('trakt.scrobbling') != 'false',
        'mdblist': lambda s: bool(s('mdblist.auth') or s('mdblist.apikey')) and s('mdblist.enabled') == 'true' and s('mdblist.scrobbling') != 'false',
        'simkl': lambda s: bool(s('simkl.v2.auth') or s('simkl.v2.refresh')) and s('simkl.enabled') != 'false' and s('simkl.scrobbling') != 'false',
    },
    'plugin.video.elementum': {
        'trakt': lambda s: bool(s('trakt_token')) and (s('trakt_scrobble') == 'true' or s('trakt_sync_watched') != 'false'),
    },
}


# Add-ons that play a plain stream URL (Kodi then shows no plugin:// origin) name themselves in a Home property instead:
# {addon id: property name}. The value is JSON {"mediatype": "movie" | "episode", "tmdb_id", "season", "episode"} and only
# counts when it matches the item that is playing. Read with prefix=-1: get_property would otherwise add "TMDbHelper.".
EXTERNAL_HANDSHAKES = {'plugin.video.seren': 'seren.playback'}


def get_external_handshake_origin(identity):
    """ Id of the add-on that claims the playing item through its Home property, '' if none does """
    for addon_id, name in EXTERNAL_HANDSHAKES.items():
        try:
            marker = loads(get_property(name, prefix=-1) or '{}')
            if marker.get('mediatype') != identity['tmdb_type'] or f'{marker.get("tmdb_id")}' != identity['tmdb_id']:
                continue
            if identity['tmdb_type'] == 'episode' and (
                    int(marker.get('season') or 0) != int(identity['season']) or int(marker.get('episode') or 0) != int(identity['episode'])):
                continue
            return addon_id
        except (ValueError, TypeError, AttributeError):
            continue
    return ''


def get_external_owned_services(addon_id):
    """ Services the add-on that started playback reports to itself (and so must not be reported to again) """
    owners = EXTERNAL_OWNERS.get(addon_id)
    if not owners:
        return set()
    try:
        from xbmcaddon import Addon
        addon = Addon(addon_id)
    except Exception:
        return set()

    def setting(key):
        try:
            return addon.getSetting(key)
        except Exception:
            return ''

    return {service for service, reports in owners.items() if reports(setting)}


class ReloadGate:
    """ Joins the list and widget reloads of one stop of external playback into one. The services post from separate threads (Trakt's
    refresh also syncs first), and each used to reload when it finished, so the open list and the widgets loaded up to three times.
    Every such thread holds the gate while it runs; a reload asked for while anything is held is kept (the last one asked for wins)
    and runs once, when the last hold is released. A hold older than STALE seconds is dropped, so a hung thread cannot block reloads. """
    STALE = 180

    def __init__(self):
        from threading import Lock
        self._lock = Lock()
        self._holds = {}
        self._count = 0
        self._wanted = None

    def _drop_stale(self):
        from time import monotonic
        now = monotonic()
        for token in [t for t, at in self._holds.items() if now - at > self.STALE]:
            del self._holds[token]

    def busy(self):
        """ True while a stop is still being reported (a hold) or a reload is waiting for the last hold to be released """
        with self._lock:
            self._drop_stale()
            return bool(self._holds) or bool(self._wanted)

    def hold(self):
        from time import monotonic
        with self._lock:
            self._drop_stale()
            self._count += 1
            self._holds[self._count] = monotonic()
            return self._count

    def release(self, token):
        with self._lock:
            self._holds.pop(token, None)
            self._drop_stale()
            wanted = None if self._holds else self._wanted
            if wanted:
                self._wanted = None
        if wanted:
            try:  # may run on Kodi's player-callback thread: an error here must not leave scrobbler_stop
                wanted[0](wanted[1])
            except Exception as exc:
                kodi_log(f'Post-stop refresh failed - {type(exc).__name__}: {exc}', 1)

    def defer(self, reload, note=''):
        """ True when something is held: the reload is kept for the last release. False: nothing is held, reload now """
        with self._lock:
            self._drop_stale()
            if not self._holds:
                self._wanted = None  # a reload left from a hold that went stale must not fire later as an extra one
                return False
            self._wanted = (reload, note)
            return True


RELOAD_GATE = ReloadGate()

# 7.5.177: titles of the stops waiting for their reload (the gate keeps only the last reload asked for); None in it = one is not known
_RELOAD_TITLES, _RELOAD_TITLES_LOCK = set(), RLock()


def _add_reload_title(titles):
    with _RELOAD_TITLES_LOCK:
        _RELOAD_TITLES.update(titles if titles else (None,))


def _take_reload_titles():
    with _RELOAD_TITLES_LOCK:
        taken = None if not _RELOAD_TITLES or None in _RELOAD_TITLES else tuple(sorted(_RELOAD_TITLES))
        _RELOAD_TITLES.clear()
    return taken


def _stop_window_guard(stop_at, play_at, label='', shows=None):
    """ 7.5.131: a stop that no service reloads after (no watch service signed in, an external add-on that reported nothing) still owes the season
    list shown from the saved copy inside the stop window one rebuild. Waits for the gate to be idle; when no reload ran since the stop, drops the
    saved lists, closes the window and (only if an older copy was shown and the list is still open) rebuilds the list once. """
    try:
        from time import monotonic
        from xbmc import Monitor, executebuiltin
        from tmdbhelper.lib.items import widget_cache as wc
        monitor = Monitor()
        end = monotonic() + wc.STOP_GRACE
        while RELOAD_GATE.busy() and monotonic() < end:
            if monitor.waitForAbort(0.5):
                return
        if monitor.waitForAbort(1.0):  # a reload thread that was just released has set RELOADED by now
            return
        if wc._home_float(wc.RELOADED) >= stop_at:
            return
        stale = wc.stale_served_since(play_at)  # the Back can come before the stop is noted: since the start of the video
        wc.note_post_stop_reload(shows)
        paramstring = wc.open_seasons_paramstring() if stale else ''
        if paramstring:
            wc.rebuild_seasons_list(paramstring)
            executebuiltin('Container.Refresh')
        kodi_log(f'Post-stop refresh {label}: no service reload, saved season lists dropped' + (', open season list rebuilt' if paramstring else ''), 1)
    except Exception as exc:
        kodi_log(f'Post-stop guard failed - {type(exc).__name__}: {exc}', 1)


class PlayerScrobbler():
    external = False  # True when another add-on started playback and this scrobbler only observes it (see PlayerMonitor.get_external_playerstrings)
    service_name = 'Trakt'
    _baseline = None
    _baseline_thread = None
    _own_stamps = {}  # {service:media type: watched stamp left by our own last watched post}, shared so back-to-back episodes do not mistake it for another add-on's

    notice_key = 'trakt'  # this service in the scrobble notice
    notice_sink = None  # set by the monitor: takes (service, outcome)
    notice_muted = False  # a re-post after a skip says nothing

    @property
    def _notice_login(self):
        return self._watched_ready

    @property
    def notice_ready(self):
        """ This service is in use for this video (signed in, scrobbling on, video identified) """
        return bool(self.tmdb_type and self.tmdb_id and self.total_time
                    and (self.tmdb_type == 'movie' or (self.season and self.episode)) and self._notice_login)

    def _notice(self, action, response, matched=None):
        """ Hand the service's answer to the scrobble notice. Runs inside the posting code: it must never raise """
        try:
            if not self.notice_sink or self.notice_muted:
                return
            if self.notice_key == 'simkl' and action == 'watched' and matched is None:
                return  # not the final answer yet: the retry by other ids follows
            from tmdbhelper.lib.addon import outbox
            status = getattr(response, 'status_code', None)
            if status is None and self.notice_key != 'wetrakr':  # these three answer None for every refusal
                status = getattr(self, f'{self.notice_key}_api').last_status()
            if status == 'locked' or (self.notice_key == 'trakt' and action == 'pause' and (status == 422 or self.progress >= 80)):
                return  # expected refusals
            taken = status == 409 or (status is not None and 200 <= status < 300)  # 409: already scrobbled
            if matched is not None:
                taken = matched
            elif taken and action == 'watched' and SimklScrobbler._not_found(response):
                taken = False
            queued = not taken and outbox.saved_recently(self.notice_key, 15)
            self.notice_sink(self.notice_key, 'ok' if taken else 'queued' if queued else 'failed')
        except Exception as exc:
            kodi_log(f'ScrobbleNotice: {self.service_name} - {type(exc).__name__}: {exc}', 1)

    def __init__(self, trakt_api, total_time, playerstring=None):
        if playerstring is not None:  # Identity handed in by the monitor: {} makes the scrobbler inert
            self._playerstring = playerstring
            self.external = bool(playerstring)
        self.trakt_api = trakt_api
        self.current_time = 0
        self.total_time = total_time
        self.tvdb_id = self.playerstring.get('tvdb_id')
        self.imdb_id = self.playerstring.get('imdb_id')
        self.tmdb_id = self.playerstring.get('tmdb_id')
        self.tmdb_type = self.get_playerstring_tmdb_type()
        self.season = int(self.playerstring.get('season') or 0)
        self.episode = int(self.playerstring.get('episode') or 0)
        self.stopped = False
        self.started = False

    def get_playerstring_tmdb_type(self):
        tmdb_type = self.playerstring.get('tmdb_type')
        if tmdb_type in ('movie', ):
            return 'movie'
        if tmdb_type in ('season', 'episode', 'tv'):
            return 'tv'
        return ''

    def is_trakt_authorized(func):
        """ decorator to check that trakt is authorized  """

        def wrapper(self, *args, **kwargs):
            if not boolean(get_property('TraktIsAuth')):
                return
            if not get_setting('trakt_scrobbling'):
                return
            if not self.trakt_api.authorization:
                return
            if not self.trakt_item:
                return
            return func(self, *args, **kwargs)

        return wrapper

    def is_scrobbling(func):
        """ decorator to check if available item should be scrobbled """

        def wrapper(self, *args, **kwargs):
            if self.stopped:
                return
            if not self.tmdb_type:
                return
            if not self.tmdb_id:
                return
            if not self.total_time:
                return
            return func(self, *args, **kwargs)

        return wrapper

    @property
    def progress(self):
        return ((self.current_time / self.total_time) * 100)

    @property
    def playerstring(self):
        try:
            return self._playerstring
        except AttributeError:
            self._playerstring = self.get_playerstring()
            return self._playerstring

    @staticmethod
    def get_playerstring():
        playerstring = get_property('PlayerInfoString')
        if not playerstring:
            return {}
        try:
            playerstring = loads(playerstring)
        except ValueError:
            return {}
        return playerstring if isinstance(playerstring, dict) else {}

    def is_match(self, tmdb_type, tmdb_id):
        if self.external:
            # The identity was fixed from the info tag when this item started and the scrobblers are rebuilt for every new
            # item; the monitor's own tmdb_id can differ (it reads a show's id under 'tmdb' as an episode id), so compare the type only
            return f'{self.tmdb_type}' == f'{tmdb_type}'
        if f'{self.tmdb_id}' != f'{tmdb_id}':
            return False
        if f'{self.tmdb_type}' != f'{tmdb_type}':
            return False
        return True

    @is_scrobbling
    def update_time(self, tmdb_type, tmdb_id, current_time):
        if not self.is_match(tmdb_type, tmdb_id):
            return
        self.current_time = current_time
        if self._trakt_start_pending:
            self._post_trakt_start()

    @property
    def trakt_item(self):
        try:
            return self._trakt_item
        except AttributeError:
            self._trakt_item = self.get_trakt_item() or {}
            return self._trakt_item

    @is_scrobbling
    def get_trakt_item(self):
        if self.tmdb_type == 'tv':
            if not self.season or not self.episode:
                return
            return {
                'show': {'ids': {'tmdb': self.tmdb_id}},
                'episode': {'season': self.season, 'number': self.episode},
                'progress': self.progress
            }

        if self.tmdb_type == 'movie':
            return {
                'movie': {'ids': {'tmdb': self.tmdb_id}},
                'progress': self.progress
            }

    @property
    def _item_label(self):
        return f'{self.tmdb_type} {self.tmdb_id}' + (f' S{self.season}E{self.episode}' if self.tmdb_type == 'tv' else '')

    def _log_scrobble(self, action, response):
        """ One log line per post to a service: what was sent and whether it was accepted (a refused or dropped post is otherwise silent) """
        result = f'HTTP {response.status_code}' if response is not None else 'not accepted - no usable response (see the log lines before this)'
        kodi_log(f'Scrobble {self.service_name} {action} {self._item_label} at {self.progress:.1f}%: {result}', 1)
        self._notice(action, response)

    MIN_PROGRESS_SENT = 1.0      # percent: below this no resume point is saved on any service
    _start_confirmed = False     # the service accepted a start: only then is there anything to remove below 1%
    _starts_out = 0              # starts sent and not refused: the service may be showing the item as playing
    _trakt_start_pending = False
    _seek_repost = False         # the owed start is a skip re-post: no notice

    def _owe_seek_start(self):
        """ Skipped back under 1%: post the new position once 1% is played again """
        if not self._trakt_start_pending:
            self._trakt_start_pending = self._seek_repost = True

    @property
    def _too_early(self):
        """ True while no playing time is measured or under 1% is played. A start sent then opens "now playing" and
        replaces the resume point the service holds, so it stays owed until 1%: a play stopped before that sends nothing """
        return not self.current_time or self.progress < self.MIN_PROGRESS_SENT

    @property
    def _rewound_to_start(self):
        """ Stopping under 1% after the service accepted a start (played on, then back to the beginning). The older resume
        point went with that start, so the one the stop leaves is taken off again """
        return bool(self._start_confirmed and not self.external and self.current_time and self.progress < self.MIN_PROGRESS_SENT)

    def _start_sending(self):
        """ Call just before a start goes out: a stop can overtake its answer, and one never answered may still have arrived """
        self._starts_out += 1

    def _note_start(self, response, api=None):
        """ api: the client that sent it, asked for the status behind an empty answer (a 4xx refusal opened nothing) """
        status = getattr(response, 'status_code', 200) if response is not None else getattr(api, 'last_status', lambda: None)()
        if status is None:
            return
        if response is not None and status < 300:
            self._start_confirmed = True
        elif status == 'locked' or 400 <= status < 500:   # 'locked': Simkl's 20 s one-at-a-time lock, this start was dropped
            self._starts_out -= 1

    def _nothing_played(self, action):
        """ True (and logged) while no playing time has been measured. Kodi reports a pause as playback starts, and a pause or stop
        sent then would put 0% over the progress the service already holds for the item (MDBList and Simkl accept it) """
        if not self.current_time:
            kodi_log(f'Scrobble {self.service_name} {action} {self._item_label}: skipped - no playing time measured yet', 1)
            return True
        if self.progress < self.MIN_PROGRESS_SENT and not self._starts_out:
            kodi_log(f'Scrobble {self.service_name} {action} {self._item_label}: skipped - under 1% played', 1)
            return True
        return False

    @is_trakt_authorized
    def _trakt_scrobble_post(self, method):
        if method == 'start':
            if self._too_early:
                return
        elif self._nothing_played(method):
            return
        progress = self.progress
        # Trakt refuses a stop under 1% and would keep showing the item as being watched
        self.trakt_item['progress'] = max(progress, self.MIN_PROGRESS_SENT) if method == 'stop' else progress
        if method == 'start':
            self._start_sending()
        response = self.trakt_api.get_api_request(
            f'https://api.trakt.tv/scrobble/{method}',
            postdata=self.trakt_item,
            headers=self.trakt_api.headers,
            method='json'
        )
        if method == 'start':
            self._note_start(response, self.trakt_api)
        self._log_scrobble(method, response)

    @is_scrobbling
    def trakt_scrobbling(self, method):
        if method not in ('start', 'pause', 'stop'):
            return
        self._trakt_scrobble_post(method)

    def _post_trakt_start(self):
        """ Send Trakt's owed start once 1% is played (see _too_early). Serialised with pause, stop and the skip re-post """
        with self._seek_lock:
            if not self._trakt_start_pending or self.stopped or self._stopping:
                return
            if self._too_early:
                return  # still owed: the next position update retries
            self._trakt_start_pending = False
            self.notice_muted, self._seek_repost = self._seek_repost, False
            try:
                self.trakt_scrobbling('start')
            finally:
                self.notice_muted = False

    @property
    def _watched_ready(self):
        """ True when a watched mark would actually be sent: service signed in and its scrobbling setting on """
        return bool(boolean(get_property('TraktIsAuth')) and self.trakt_api.authorization and get_setting('trakt_scrobbling'))

    @property
    def _resume_ready(self):
        return self._watched_ready

    def external_report(self):
        """ What external playback will send to this service, for the log """
        sends = [name for name, ready in (('resume points', self._resume_ready), ('watched', self._watched_ready)) if ready]
        return 'reports ' + ' + '.join(sends) if sends else 'skipped (not signed in or its scrobbling settings are off)'

    def _watched_stamp(self):
        """ Newest watched-activity stamp of the service for this media type, None if it cannot be read """
        try:
            data = self.trakt_api.get_api_request('https://api.trakt.tv/sync/last_activities', headers=self.trakt_api.headers).json()
            return data['movies' if self.tmdb_type == 'movie' else 'episodes']['watched_at'] or ''
        except Exception:
            return None

    def _start_baseline(self):
        """ External playback only: note the service's watched stamp as playback starts (read off the monitor thread) """
        if not self.external or self._baseline_thread or not self._watched_ready:
            return

        def _read():
            self._baseline = self._watched_stamp()

        self._baseline_thread = SafeThread(target=_read)
        self._baseline_thread.start()

    def _report_watched(self, action):
        """ Run the post that marks the item watched.
        For playback started by another add-on that add-on may already have reported the same viewing, so wait a moment
        and post only if the service's watched activity has not moved since playback started.
        """
        if not self.external:
            return action()
        if not self._watched_ready:
            return
        self._start_held(self._report_watched_guarded, action)

    def _report_watched_guarded(self, action):
        from xbmc import Monitor
        label = f'External playback {self.tmdb_type} {self.tmdb_id} S{self.season}E{self.episode} ({self.service_name})'
        own_key = f'{self.service_name}:{self.tmdb_type}'
        if self._baseline_thread:
            self._baseline_thread.join()
        if Monitor().waitForAbort(EXTERNAL_GUARD_DELAY):
            return
        after = self._watched_stamp()
        if self._baseline is None or after is None:
            return kodi_log(f'{label}: not marked watched - the service\'s watched activity could not be read', 1)
        if after not in (self._baseline, PlayerScrobbler._own_stamps.get(own_key)):
            kodi_log(f'{label}: not marked watched - the playing add-on already reported it', 1)
            return self._refresh_after_stop()  # the service has the viewing now, so lists and widgets still need to catch up
        action()
        kodi_log(f'{label}: watched mark sent', 1)
        PlayerScrobbler._own_stamps[own_key] = self._watched_stamp()
        if not self._refreshes_on_report:
            self._refresh_after_stop()

    _refreshes_on_report = False  # True when the watched post already reloads the lists itself (MDBList, Simkl)

    def refresh_after_stop(self):
        """ Bring lists and widgets up to date once the posts for a stop are done (in the background: Trakt's sync can download the whole watched list) """
        self._start_held(self._refresh_after_stop)

    def _refresh_after_stop(self):
        """ Trakt: drop the cached last activities and sync the item's watched and resume data now, then reload the visible list and the widgets.
        Syncing first matters: a list that renders before the sync reads the old data, and the widgets are only rebuilt on a reload """
        synced = 'skipped - not signed in'
        try:
            if boolean(get_property('TraktIsAuth')) and self.trakt_api.authorization:
                from tmdbhelper.lib.api.trakt.sync.datasync import SyncData
                syncdata = SyncData(self.trakt_api)
                syncdata.reset_lastactivities()
                syncdata.sync('movie' if self.tmdb_type == 'movie' else 'show', ('plays', 'last_watched_at', 'playback_progress'))
                synced = 'done'
        except Exception as exc:
            synced = f'failed - {type(exc).__name__}: {exc}'
        self._reload_lists(f'Trakt sync {synced}')

    def _reload_after_mark(self, item):
        """ Reload after a watched mark has been written locally. External playback has no other reload after its posts, so it asks for one here
        (kept until the other services of the same stop are done, see ReloadGate). Playback started by TMDb Helper reloads once for all services
        in PlayerMonitor.scrobbler_stop (after Trakt's sync): a reload here as well made the open list and the widgets load two or three times """
        if self.external:
            self._reload_lists('watched mark')

    def _start_held(self, target, *args):
        """ Run target in the background; reloads asked for meanwhile wait until every such thread of the same stop has finished """
        token = RELOAD_GATE.hold()

        def run():
            try:
                target(*args)
            finally:
                RELOAD_GATE.release(token)

        SafeThread(target=run).start()

    def _reload_lists(self, note=''):
        try:
            from tmdbhelper.lib.items.widget_cache import title_scope
            _add_reload_title(title_scope([(self.tmdb_type, self.tmdb_id)]))
        except Exception:
            _add_reload_title(None)
        if not RELOAD_GATE.defer(self._reload_now, note):
            self._reload_now(note)

    def _reload_now(self, note=''):
        """ After a stop drops every saved list now (this also closes the stop window; mid-play it leaves the season lists), then reloads in a thread: the season list shown is first built here, in the
        service, and saved, so the Container.Refresh is one quick cache hit instead of a second slow load (7.5.131) """
        after_stop = False
        try:
            from tmdbhelper.lib.items.widget_cache import note_reload
            from tmdbhelper.lib.items.widget_cache import lists_scope
            after_stop = note_reload(shows=lists_scope([(self.tmdb_type, self.tmdb_id, getattr(self, 'season', None))]))
        except Exception as exc:
            kodi_log(f'EpList: reload not noted: {exc}', 1)
        label = self._item_label
        SafeThread(target=self._reload_open_list, args=(note, label, after_stop, _take_reload_titles())).start()

    @staticmethod
    def _reload_open_list(note, label, after_stop=True, titles=None):
        from tmdbhelper.lib.script.method.kodi_utils import reload_widgets
        from xbmc import executebuiltin
        prebuilt = False
        try:
            from tmdbhelper.lib.items.widget_cache import open_seasons_paramstring, rebuild_seasons_list
            paramstring = open_seasons_paramstring() if after_stop else ''
            prebuilt = bool(paramstring) and rebuild_seasons_list(paramstring)
        except Exception as exc:
            kodi_log(f'EpList: season list not rebuilt: {exc}', 1)
        reload_widgets(keep_lists=True, titles=titles)  # first: the refreshed season list then takes the new reload stamp
        executebuiltin('Container.Refresh')
        kodi_log(f'Post-stop refresh {label}: {note + ", " if note else ""}list and widgets reloaded{" (season list prebuilt)" if prebuilt else ""}', 1)

    @is_scrobbling
    def start(self, tmdb_type, tmdb_id):
        if not self.is_match(tmdb_type, tmdb_id):
            return self.stop(tmdb_type, tmdb_id)
        self._start_baseline()
        self._trakt_start_pending = True
        self._post_trakt_start()
        self.started = True

    @is_scrobbling
    def pause(self, tmdb_type, tmdb_id):
        if not self.is_match(tmdb_type, tmdb_id):
            return self.stop(tmdb_type, tmdb_id)
        with self._seek_lock:
            self._trakt_start_pending = False  # paused before the start went out: no start may follow for a paused item
            self.trakt_scrobbling('pause')

    _seek_stamp = 0.0
    _seek_thread = None
    _seek_lock = RLock()  # held while a skip re-post is checked and sent, and while a stop is started (one play at a time)
    _stopping = False  # set when a stop begins; `stopped` only follows once its posts are done

    @is_scrobbling
    def seek(self, tmdb_type, tmdb_id, current_time):
        """ Kodi jumped to another position. Trakt works out the "watching" end time from the last start or pause it received, so a skip left
        its playing time stale. Once the skipping has settled, post start again with the new position (MDBList and Simkl
        get their own start when playback begins and when it resumes from a pause, never on a seek - Simkl's docs forbid a start on a seek event). A burst of seeks (repeated skip presses) sends one post. Kodi's fast-forward and rewind buttons change the speed instead and are not handled here. """
        if not self.started or not self.is_match(tmdb_type, tmdb_id):
            return
        self.current_time = current_time
        from time import monotonic
        self._seek_stamp = monotonic()
        if self._seek_thread and self._seek_thread.is_alive():
            return
        self._seek_thread = SafeThread(target=self._seek_post)
        self._seek_thread.start()

    def _seek_post(self):
        from time import monotonic
        from xbmc import Monitor
        monitor = Monitor()
        while True:
            stamp = self._seek_stamp
            while True:
                wait = stamp + SEEK_SETTLE_DELAY - monotonic()
                if wait <= 0:
                    break
                if monitor.waitForAbort(wait):
                    return
            if self._seek_stamp != stamp:
                continue  # another seek arrived while waiting
            with self._seek_lock:  # a stop that begins now waits for this post, one that began already is seen here
                if self.stopped or self._stopping or get_condvisibility('Player.Paused'):
                    return  # a pause post already holds the position; resuming posts start; after a stop no start must follow
                if self._trakt_start_pending:
                    self._post_trakt_start()  # the first start: its notice is news
                elif self._too_early:
                    self._owe_seek_start()
                else:
                    self.notice_muted = True
                    try:
                        self.trakt_scrobbling('start')
                    finally:
                        self.notice_muted = False
            if self._seek_stamp == stamp:
                return

    @is_scrobbling
    def stop(self, tmdb_type, tmdb_id):
        if not self.started:
            return
        self._stopping = True  # a skip re-post not sent yet is dropped (see _seek_post)
        self._trakt_start_pending = False
        locked = self._seek_lock.acquire(timeout=SEEK_LOCK_WAIT)  # a re-post being sent goes first, the stop follows it
        try:
            self._stop(tmdb_type, tmdb_id)
        finally:
            if locked:
                self._seek_lock.release()

    def _stop(self, tmdb_type, tmdb_id):
        if self.external:
            # Kodi marks its own library and refreshes the widgets itself; only Trakt's stop (which logs the play from 80%) is guarded
            if self.progress >= 75:
                self._report_watched(lambda: self._trakt_scrobble_post('stop'))
            else:
                self.trakt_scrobbling('stop')
                if self._watched_ready:
                    self.refresh_after_stop()
            self.stopped = True
            return
        self.trakt_scrobbling('stop')
        self.set_kodi_watched()
        self.update_stats()
        # TODO: Decide if we allow further scrobbling of item if restarted after stopped
        # if self.is_match(tmdb_type, tmdb_id):
        #     return
        self.stopped = True

    @is_scrobbling
    @is_trakt_authorized
    def update_stats(self):
        from tmdbhelper.lib.script.method.trakt import get_stats
        from tmdbhelper.lib.addon.consts import LASTACTIVITIES_DATA
        get_property(LASTACTIVITIES_DATA, clear_property=True)
        get_stats()  # the list and widget reload follows once every service has posted (PlayerMonitor.scrobbler_stop)

    @is_scrobbling
    def set_kodi_watched(self):
        if not self.current_time:
            return

        # Only update if progress is 75% or more
        if self.progress < 75:
            return

        import tmdbhelper.lib.api.kodi.rpc as rpc

        if self.tmdb_type == 'tv':
            tvshowid = rpc.KodiLibrary('tvshow').get_info(
                info='dbid',
                imdb_id=self.imdb_id,
                tmdb_id=self.tmdb_id,
                tvdb_id=self.tvdb_id)
            if not tvshowid:
                return
            dbid = rpc.KodiLibrary('episode', tvshowid).get_info(
                info='dbid',
                season=self.season,
                episode=self.episode)
            if not dbid:
                return
            rpc.set_watched(dbid=dbid, dbtype='episode')
            return

        if self.tmdb_type == 'movie':
            dbid = rpc.KodiLibrary('movie').get_info(
                info='dbid',
                imdb_id=self.imdb_id,
                tmdb_id=self.tmdb_id,
                tvdb_id=self.tvdb_id)
            if not dbid:
                return
            rpc.set_watched(dbid=dbid, dbtype='movie')
            return


class MDbListScrobbler(PlayerScrobbler):
    """MDBList scrobbler — runs alongside PlayerScrobbler (Trakt) during playback.

    Endpoint refs (POV mdblist_api.py confirmed):
        pause:   POST /scrobble/pause  {'movie': {'ids': {'tmdb': id}}, 'progress': float}
                                        episode: {'show': {'ids': {'tmdb': id}, 'season': {'number': sn, 'episode': {'number': ep}}}, 'progress': float}
        watched: POST /sync/watched    {'movies': [{'tmdb': id}]} / {'shows': [{'tmdb': id, 'seasons': [...]}]}

    Lifecycle:
        start  — sets started=True and owes a POST /scrobble/start (the "now watching" state), sent once a playing time is measured (see _post_start).
                 Live probe 2026-11-15: a start, even at 40%, REMOVES the item's paused row from /sync/playback; only a later pause or stop saves
                 it again. So a start is sent only when that later post will certainly follow (see _post_start).
        pause  — POST /scrobble/pause (gated on service_mdblist + mdblist_playprogress).
        stop ≥75% — POST /sync/watched + direct DB write via ItemMDbListWatched + reload_widgets.
        stop <75% — POST /scrobble/pause (server-only resume save; no local DB write in v1).
    """

    service_name = 'MDBList'
    _refreshes_on_report = True  # _mark_watched reloads the lists itself
    _start_pending = False  # a start is owed: posted once a playing time is measured (see _post_start)
    _session_open = False  # a start went out and no pause after it (see _close_session)

    notice_key = 'mdblist'

    def _refresh_after_stop(self):
        self._reload_lists()  # MDBList's lists read the server live and the resume row was written locally by the pause post

    def __init__(self, mdblist_api, total_time, playerstring=None):
        # Mirrors PlayerScrobbler.__init__ but stores mdblist_api instead of trakt_api.
        if playerstring is not None:
            self._playerstring = playerstring
            self.external = bool(playerstring)
        self.mdblist_api = mdblist_api
        self._service_lock = RLock()  # orders this service's start / pause / stop posts: a start must never land after a pause or stop
        self.current_time = 0
        self.total_time = total_time
        ps = self.playerstring
        self.tvdb_id = ps.get('tvdb_id')
        self.imdb_id = ps.get('imdb_id')
        self.tmdb_id = ps.get('tmdb_id')
        self.tmdb_type = self.get_playerstring_tmdb_type()
        self.season = int(ps.get('season') or 0)
        self.episode = int(ps.get('episode') or 0)
        self.stopped = False
        self.started = False

    @property
    def _is_authorized(self):
        return bool(self.mdblist_api and (self.mdblist_api.user_token.value or self.mdblist_api.api_key))

    @property
    def _resume_ready(self):
        return bool(get_setting('service_mdblist') and get_setting('mdblist_playprogress') and self._is_authorized)

    @property
    def _watched_ready(self):
        return bool(get_setting('service_mdblist') and get_setting('mdblist_scrobbling') and self._is_authorized)

    @property
    def _api_progress(self):
        """MDBList rejects (HTTP 400, which the request layer drops silently) any progress with more than 2 decimals.
        Never 100: a pause at its min_progress (100 at most) marks the item watched."""
        return round(min(max(self.progress, 0), 99.99), 2)

    def _pause_payload(self):
        """Build /scrobble/pause payload (POV-confirmed format with 'ids' wrapper)."""
        if self.tmdb_type == 'movie':
            return {'movie': {'ids': {'tmdb': self.tmdb_id}}, 'progress': self._api_progress}
        if self.tmdb_type == 'tv' and self.season and self.episode:
            return {
                'show': {'ids': {'tmdb': self.tmdb_id},
                         'season': {'number': self.season, 'episode': {'number': self.episode}}},
                'progress': self._api_progress
            }

    @staticmethod
    def _unmarked(payload):
        """Query parameters of a pause. MDBList marks the item watched when one arrives at 80% or more, unless min_progress is above the
        position (a query parameter; in the body it is ignored). Only stop() decides what is watched here. Below 80% nothing is added."""
        return {'min_progress': 100} if payload['progress'] >= 80 else {}

    def _update_progress_in_db(self, progress):
        """Write pause progress directly to MDbListSync.db.
        Mirrors update_watched_in_db() pattern — direct SQL, bypasses sync pipeline.
        """
        try:
            from datetime import datetime, timezone
            db_type = self.tmdb_type
            tmdb_id = int(self.tmdb_id)
            season = self.season or None
            episode = self.episode or None
            item_type_str = 'episode' if (self.tmdb_type == 'tv' and season and episode) else \
                            'show' if self.tmdb_type == 'tv' else 'movie'
            syncdata = self.mdblist_api.mdblist_syncdata
            item_id = syncdata.get_name(db_type, tmdb_id, season, episode)
            ts = datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%S.000Z')
            cache = syncdata.cache
            cache.execute_sql(
                cache.statement_insert_or_ignore('simplecache', ('id',)),
                (item_id,))
            cache.execute_sql(
                'UPDATE simplecache SET paused_progress=?, paused_at=?,'
                ' item_type=?, tmdb_type=?, tmdb_id=?,'
                ' season_number=?, episode_number=? WHERE id=?',
                (int(progress), ts, item_type_str, db_type, tmdb_id, season, episode, item_id))
        except Exception:
            pass

    def _clear_progress_in_db(self):
        """Clear pause progress after marking item as watched.
        Also calls /scrobble/clear with the stored paused_id to remove the entry
        from the server's /sync/playback — otherwise the item stays in In-Progress.
        """
        paused_id = None
        try:
            db_type = self.tmdb_type
            tmdb_id = int(self.tmdb_id)
            season = self.season or None
            episode = self.episode or None
            syncdata = self.mdblist_api.mdblist_syncdata
            item_id = syncdata.get_name(db_type, tmdb_id, season, episode)
            cache = syncdata.cache
            # Read paused_id before clearing — needed for server-side clear
            rows = cache.get_values(item_id=item_id, keys=('paused_id',))
            paused_id = rows[0] if rows else None
            # Clear local DB
            cache.execute_sql(
                'UPDATE simplecache SET paused_progress=0, paused_at=NULL, paused_id=NULL WHERE id=?',
                (item_id,))
        except Exception:
            pass
        # Clear the server-side entries so the item leaves /sync/playback (In-Progress list); runs even if the local clear failed
        try:
            self._clear_server_progress(paused_id)
        except Exception as exc:
            kodi_log(f'Scrobble MDBList clear {self._item_label}: failed - {type(exc).__name__}: {exc}', 1)

    def _clear_server_progress(self, paused_id=None):
        """ MDBList keeps an item's /sync/playback entry when the item is marked watched, and its pause reply carries no id.
        The local paused_id only arrives with a playback sync, so an entry saved by a pause in this session has none: the entries
        are looked up live by TMDb ids (as Reset resume position does) and cleared together with the stored id """
        from tmdbhelper.lib.script.sync.mdblist_sync import ItemMDbListClearProgress
        found = ItemMDbListClearProgress(self.tmdb_type, self.tmdb_id, self.season or None, self.episode or None).get_playback_ids()
        ids = list(dict.fromkeys([*(found or []), *([paused_id] if paused_id else [])]))
        url = self.mdblist_api.get_request_url('scrobble', 'clear')
        cleared = sum(
            self.mdblist_api.get_api_request(url, postdata={'id': i}, method='json', headers=self.mdblist_api.auth_headers) is not None
            for i in ids)
        kodi_log(f'Scrobble MDBList clear {self._item_label}: {cleared} of {len(ids)} resume entries cleared'
                 + ('' if found is not None else ' (the server list could not be read)'), 1)

    def _post_pause(self):
        if not get_setting('service_mdblist'):
            return
        if not get_setting('mdblist_playprogress'):
            return
        if not self._is_authorized:
            return
        payload = self._pause_payload()
        if not payload or self._nothing_played('pause'):
            return
        url = self.mdblist_api.get_request_url('scrobble', 'pause', **self._unmarked(payload))
        response = self.mdblist_api.get_api_request(url, postdata=payload, method='json', headers=self.mdblist_api.auth_headers)
        if response is None:
            kodi_log(f'MDBList scrobble/pause was not accepted: {payload}', 1)
        else:
            self._session_open = False
        self._log_scrobble('pause', response)
        self._update_progress_in_db(self.progress)

    def _close_session(self):
        """End the session a start opened, just before the watched mark goes out (after it MDBList ignores a pause). sync/watched does not
        end a session, so the finished title stays "now playing" until the session runs out. The pause marks nothing (_unmarked); the row
        it leaves is taken off In Progress by the mark and by _clear_progress_in_db. No notice, no local resume row, and a failure never
        holds the mark back."""
        if not self._session_open:
            return
        self._session_open = False
        try:
            payload = self._pause_payload()
            if not payload:
                return
            url = self.mdblist_api.get_request_url('scrobble', 'pause', **self._unmarked(payload))
            response = self.mdblist_api.get_api_request(url, postdata=payload, method='json', headers=self.mdblist_api.auth_headers)
            kodi_log(f'Scrobble MDBList close session {self._item_label} at {self.progress:.1f}%: '
                     + ('sent' if response is not None else 'not accepted'), 1)
        except Exception as exc:
            kodi_log(f'Scrobble MDBList close session {self._item_label}: failed - {type(exc).__name__}: {exc}', 1)

    def _drop_new_point(self):
        """ Remove the resume point a stop under 1% has just left (see _rewound_to_start) """
        try:
            payload = self._pause_payload()
            if payload:
                payload.pop('progress', None)
                url = self.mdblist_api.get_request_url('scrobble', 'clear')
                self.mdblist_api.get_api_request(url, postdata=payload, method='json', headers=self.mdblist_api.auth_headers)
            self._clear_progress_in_db()
        except Exception as exc:
            kodi_log(f'Scrobble MDBList remove resume point {self._item_label}: failed - {type(exc).__name__}', 1)

    def _mark_watched(self):
        if not get_setting('service_mdblist'):
            return
        if not get_setting('mdblist_scrobbling'):
            return
        if not self._is_authorized:
            return
        from tmdbhelper.lib.script.sync.mdblist_sync import ItemMDbListWatched
        season = self.season or None
        episode = self.episode or None
        item = ItemMDbListWatched(self.tmdb_type, self.tmdb_id, season, episode)
        # Make the API call directly — avoid BusyDialog (scrobbler operates silently)
        payload = item.build_payload()
        if not payload:
            return
        self._close_session()
        url = self.mdblist_api.get_request_url('sync', 'watched')
        response = self.mdblist_api.get_api_request(url, postdata=payload, method='json', headers=self.mdblist_api.auth_headers)
        self._log_scrobble('watched', response)
        # Proven direct-write path for badge + hub refresh (same as v6.0.42 context menu fix)
        item.update_watched_in_db(True, force=True)
        self._clear_progress_in_db()  # item no longer in-progress
        self._reload_after_mark(item)

    def _watched_stamp(self):
        try:
            url = self.mdblist_api.get_request_url('sync', 'last_activities')
            data = self.mdblist_api.get_api_request(url, headers=self.mdblist_api.auth_headers).json()
            return data['watched_at' if self.tmdb_type == 'movie' else 'episode_watched_at'] or ''
        except Exception:
            return None

    def _post_start(self):
        """POST /scrobble/start once a playing time is measured. Three rules keep the user's resume point safe, because the service
        deletes the item's paused row on a start and only a later pause or stop post writes it back:
          - only while resume points are posted at all (mdblist_playprogress): with that off nothing would ever save it again;
          - never before a playing time is measured: a stop without one posts nothing (see _nothing_played), so a start sent then
            followed by a quick stop would leave the item with no resume point;
          - never for playback another add-on started: that add-on reports its own start and pause, and two add-ons' posts cannot be ordered;
          - never at 75% or later (see below).
        Serialised with pause and stop (_service_lock) so a start never lands after them. Sent once per start / resume; a failure is not retried."""
        with self._service_lock:
            if not self._start_pending or self.stopped:
                return
            if self.external or not self._resume_ready:
                self._start_pending = False
                return
            if self._too_early:
                return  # still owed until 1% is played: the next position update retries
            self._start_pending = False
            if self.progress >= 75:
                return  # at the watched point: MDBList marks on a start at 80%, and stop() would only have to close this session again
            payload = self._pause_payload()  # same body as a pause: the item and its progress
            if not payload:
                return
            url = self.mdblist_api.get_request_url('scrobble', 'start')
            self._session_open = True  # before the post: one that times out may still have reached the service
            self._start_sending()
            response = self.mdblist_api.get_api_request(url, postdata=payload, method='json', headers=self.mdblist_api.auth_headers)
            self._note_start(response, self.mdblist_api)
            self._log_scrobble('start', response)

    @PlayerScrobbler.is_scrobbling
    def start(self, tmdb_type, tmdb_id):
        if not self.is_match(tmdb_type, tmdb_id):
            return self.stop(tmdb_type, tmdb_id)
        self._start_baseline()
        self.started = True
        self._start_pending = True
        self._post_start()

    def update_time(self, tmdb_type, tmdb_id, current_time):
        super().update_time(tmdb_type, tmdb_id, current_time)
        if self._start_pending and self.current_time:
            self._post_start()

    @PlayerScrobbler.is_scrobbling
    def pause(self, tmdb_type, tmdb_id):
        if not self.is_match(tmdb_type, tmdb_id):
            return self.stop(tmdb_type, tmdb_id)
        with self._service_lock:
            self._start_pending = False  # paused before the start went out: a later position update must not start a paused item
            self._post_pause()

    @PlayerScrobbler.is_scrobbling
    def stop(self, tmdb_type, tmdb_id):
        if not self.started:
            return
        self._start_pending = False  # no start may follow from here on
        locked = self._service_lock.acquire(timeout=SEEK_LOCK_WAIT)  # a start being sent goes first, the stop follows it
        try:
            if self.progress >= 75:
                self._report_watched(self._mark_watched)
            else:
                self._post_pause()
                if self._rewound_to_start:
                    self._drop_new_point()
                if self.external and self._resume_ready:
                    self.refresh_after_stop()
            self.stopped = True
        finally:
            if locked:
                self._service_lock.release()


class SimklScrobbler(PlayerScrobbler):
    """Simkl scrobbler — runs alongside Trakt and MDBList scrobblers during playback.

    Pause:       POST /scrobble/pause  with TMDb IDs (201, returns resume id)
    Mark watched (≥75%): POST /sync/history (movie/episode) or /sync/add-to-list
                         with "to":"completed" (show)
    Clear resume: DELETE /sync/playback/{id}  (204) — /sync/history does NOT auto-clear.
    Start:       POST /scrobble/start (the "now watching" state), sent once a playing time is measured, same rules as MDBList (see _post_start).
                 Live probe 2026-11-15: a start, even at 40%, REMOVES the item's paused row from /sync/playback; only a later pause or stop saves it again.

    Resume reading: local-only (SimklSync.db written on pause). Progress from
    simkl.com or other devices not synced in this phase.
    Episode numbers use TMDb numbering, which Simkl places by TVDB season — wrong or refused for many anime. An anime episode that
    resolves to its entry (cour) is therefore sent as that entry first: AniList / MAL ids and the number inside the entry
    (_anime_entry); the TMDb numbers are the fallback when Simkl does not take it, and the only request for other titles.
    """

    BASE_URL = 'https://api.simkl.com'

    service_name = 'Simkl'
    _anime_target = None  # (ids, number inside the entry) / False once resolved; see _anime_entry
    _start_pending = False  # a start is owed: posted once a playing time is measured (see _post_start)
    _refreshes_on_report = True  # _mark_watched reloads the lists itself

    notice_key = 'simkl'

    def _refresh_after_stop(self):
        self._reload_lists()  # Simkl's lists read the server live and the resume row was written locally by the pause post

    def __init__(self, simkl_api, total_time, playerstring=None):
        if playerstring is not None:
            self._playerstring = playerstring
            self.external = bool(playerstring)
        self.simkl_api = simkl_api
        self._service_lock = RLock()  # orders this service's start / pause / stop posts: a start must never land after a pause or stop
        self.current_time = 0
        self.total_time = total_time
        ps = self.playerstring
        self.tvdb_id = ps.get('tvdb_id')
        self.imdb_id = ps.get('imdb_id')
        self.tmdb_id = ps.get('tmdb_id')
        self.tmdb_type = self.get_playerstring_tmdb_type()
        self.season = int(ps.get('season') or 0)
        self.episode = int(ps.get('episode') or 0)
        self.stopped = False
        self.started = False

    @property
    def _is_authorized(self):
        return bool(self.simkl_api and self.simkl_api.user_token.value)

    @property
    def _resume_ready(self):
        return bool(get_setting('service_simkl') and get_setting('simkl_playprogress') and self._is_authorized)

    @property
    def _watched_ready(self):
        return bool(get_setting('service_simkl') and get_setting('simkl_scrobbling') and self._is_authorized)

    def _pause_payload(self):
        if self.tmdb_type == 'movie':
            return {'progress': self.progress, 'movie': {'ids': {'tmdb': self.tmdb_id}}}
        if self.tmdb_type == 'tv' and self.season and self.episode:
            return {
                'progress': self.progress,
                'show': {'ids': {'tmdb': self.tmdb_id}},
                'episode': {'season': self.season, 'number': self.episode}
            }

    def _update_progress_in_db(self, progress, paused_id):
        try:
            from datetime import datetime, timezone
            db_type = self.tmdb_type
            tmdb_id = int(self.tmdb_id)
            season = self.season or None
            episode = self.episode or None
            item_type_str = ('episode' if (self.tmdb_type == 'tv' and season and episode)
                             else 'show' if self.tmdb_type == 'tv' else 'movie')
            syncdata = self.simkl_api.simkl_syncdata
            item_id = syncdata.get_name(db_type, tmdb_id, season, episode)
            ts = datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%S.000Z')
            cache = syncdata.cache
            cache.execute_sql(
                cache.statement_insert_or_ignore('simplecache', ('id',)), (item_id,))
            cache.execute_sql(
                'UPDATE simplecache SET paused_progress=?, paused_at=?, paused_id=?,'
                ' item_type=?, tmdb_type=?, tmdb_id=?,'
                ' season_number=?, episode_number=? WHERE id=?',
                (int(progress), ts, paused_id,
                 item_type_str, db_type, tmdb_id, season, episode, item_id))
        except Exception:
            pass

    def _clear_progress_in_db(self):
        try:
            db_type = self.tmdb_type
            tmdb_id = int(self.tmdb_id)
            season = self.season or None
            episode = self.episode or None
            syncdata = self.simkl_api.simkl_syncdata
            item_id = syncdata.get_name(db_type, tmdb_id, season, episode)
            cache = syncdata.cache
            rows = cache.get_values(item_id=item_id, keys=('paused_id',))
            paused_id = rows[0] if rows else None
            cache.execute_sql(
                'UPDATE simplecache SET paused_progress=0, paused_at=NULL, paused_id=NULL WHERE id=?',
                (item_id,))
            if paused_id:
                url = (f'{self.BASE_URL}/sync/playback/{paused_id}'
                       f'?client_id={self.simkl_api.client_id}')
                self.simkl_api.get_api_request(
                    url, method='delete', headers=self.simkl_api.auth_headers)
        except Exception:
            pass

    def _post_pause(self):
        if not get_setting('service_simkl'):
            return
        if not get_setting('simkl_playprogress'):
            return
        if not self._is_authorized:
            return
        payload = self._pause_payload()
        if not payload or self._nothing_played('pause'):
            return
        url = f'{self.BASE_URL}/scrobble/pause?client_id={self.simkl_api.client_id}'
        response = None
        target = self._anime_entry()
        if target:  # an anime episode that resolves goes out as its entry first (the TMDb numbers can land in the wrong cour with a success answer)
            response = self.simkl_api.get_api_request(
                url, postdata=self._anime_pause_payload(target), method='json', headers=self.simkl_api.auth_headers)
            kodi_log(f'Scrobble Simkl pause {self._item_label}: sent as anime {target[0]} episode {target[1]}: '
                     f'{"accepted" if response is not None else "not accepted, sending the TMDb numbers"}', 1)
        if response is None:
            response = self.simkl_api.get_api_request(
                url, postdata=payload, method='json', headers=self.simkl_api.auth_headers)
        paused_id = None
        if response is not None:
            try:
                paused_id = response.json().get('id')
            except Exception:
                pass
        self._log_scrobble('pause', response)
        self._update_progress_in_db(self.progress, paused_id)

    def _mark_watched(self):
        if not get_setting('service_simkl'):
            return
        if not get_setting('simkl_scrobbling'):
            return
        if not self._is_authorized:
            return
        from tmdbhelper.lib.script.sync.simkl_sync import ItemSimklWatched
        from datetime import datetime, timezone
        season = self.season or None
        episode = self.episode or None
        item = ItemSimklWatched(self.tmdb_type, self.tmdb_id, season, episode)
        # Build payload and call API directly — no BusyDialog in scrobbler
        ts = datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')
        tmdb_id = int(self.tmdb_id)
        if self.tmdb_type == 'movie':
            payload = {'movies': [{'watched_at': ts, 'ids': {'tmdb': tmdb_id}}]}
            url = f'{self.BASE_URL}/sync/history?client_id={self.simkl_api.client_id}'
        elif self.tmdb_type == 'tv' and season and episode:
            payload = {'shows': [{'seasons': [{'episodes': [{'number': episode}], 'number': season}],
                                  'ids': {'tmdb': tmdb_id}}]}
            url = f'{self.BASE_URL}/sync/history?client_id={self.simkl_api.client_id}'
        else:
            return
        from tmdbhelper.lib.addon import outbox
        # the anime entry, the TMDb numbers and the IMDb / TVDB retry are one play: if a request limit stops them, one saved mark is kept (addon/outbox.py)
        with outbox.logical(self.tmdb_type, tmdb_id, season, episode):
            response, matched = None, False
            target = self._anime_entry()
            if target:  # an anime episode that resolves goes out as its entry first (the TMDb numbers can land in the wrong cour with a success answer)
                response = self.simkl_api.get_api_request(
                    url, postdata=self._anime_watched_payload(target), method='json', headers=self.simkl_api.auth_headers)
                matched = response is not None and not self._not_found(response)
                kodi_log(f'Scrobble Simkl watched {self._item_label}: sent as anime {target[0]} episode {target[1]}: '
                         f'{"accepted" if matched else "not accepted, sending the TMDb numbers"} - {self._response_text(response)}', 1)
            if not matched:  # not an anime that resolves, or Simkl did not take the entry: the TMDb numbers
                response = self.simkl_api.get_api_request(
                    url, postdata=payload, method='json', headers=self.simkl_api.auth_headers)
                self._log_scrobble('watched', response)
                # a title that resolved to an entry does not count a refused mark (None) as marked; other titles keep the old rule
                matched = (response is not None and not self._not_found(response)) if target else not self._not_found(response)
            if not matched:
                response = self._retry_watched_by_other_ids(url, payload)
                matched = response is not None and not self._not_found(response)
        self._notice('watched', response, matched)
        if matched:  # a mark Simkl did not take must not show as watched in the lists
            item.update_watched_in_db(True, force=True)
        self._clear_progress_in_db()
        self._reload_after_mark(item)

    def _anime_entry(self):
        """({'anilist': id, 'mal': id}, episode number inside the entry) of the anime entry (cour) a TMDb episode belongs to, or
        None. Simkl keeps each cour as its own entry numbered from 1 and places TMDb-style season / episode numbers by TVDB
        coordinates, so a merged TMDb season (Apothecary Diaries S01E49 = episode 1 of its third cour) is not found that way;
        the AniList / MAL ids of the entry with the number inside it are the form Simkl documents for anime. The entry comes
        from the Fribb index with its offset confirmed by the episode's air date (api/anilist/episodes.entry_for_episode); the
        entry's Simkl id is not sent (Fribb's is wrong for some entries and Simkl tries it first). Resolved once per playback."""
        if self._anime_target is None:
            self._anime_target = False
            try:
                self._anime_target = self._resolve_anime_entry() or False
            except Exception as exc:
                kodi_log(f'Scrobble Simkl {self._item_label}: anime entry lookup failed - {type(exc).__name__}: {exc}', 1)
        return self._anime_target or None

    def _resolve_anime_entry(self):
        if self.tmdb_type != 'tv' or not (self.tmdb_id and self.season and self.episode):
            return None
        from tmdbhelper.lib.api.anilist import episodes, fribb
        if not fribb.tv_entries(self.tmdb_id):  # not an anime the offline index knows: no network call
            return None
        from tmdbhelper.lib.api.tmdb.api import TMDb
        season = TMDb().get_request_sc('tv', self.tmdb_id, 'season', self.season) or {}
        airdate = next((e.get('air_date') for e in season.get('episodes') or [] if e.get('episode_number') == self.episode), None)
        found = episodes.entry_for_episode(self.tmdb_id, self.season, self.episode, airdate)
        if not found:   # one long TMDb season with a later entry filed under a season TMDb does not have
            from tmdbhelper.lib.api.anilist.entry_map import long_season_entry
            state, entry = long_season_entry(self.tmdb_id, self.season, self.episode, TMDb())
            if state != 'ok':
                return None
            found = entry['anilist'], entry['number']
        anilist_id, number = found
        ids = {'anilist': anilist_id}
        mal_id = next((r.get('m') for r in fribb.score_records(self.tmdb_id) or [] if r.get('a') == anilist_id and r.get('m')), None)
        if mal_id:
            ids['mal'] = mal_id
        return ids, number

    def _anime_pause_payload(self, target):
        ids, number = target
        return {'progress': self.progress, 'anime': {'ids': ids}, 'episode': {'number': number}}

    @staticmethod
    def _anime_watched_payload(target):
        ids, number = target
        return {'anime': [{'ids': ids, 'episodes': [{'number': number}]}]}

    @staticmethod
    def _response_text(response):
        """ Short text of a Simkl answer for the log (the shape of an anime answer is not documented in full) """
        if response is None:
            return 'no answer'
        try:
            from json import dumps
            return dumps(response.json())[:300]
        except Exception:
            return f'HTTP {getattr(response, "status_code", "?")}'

    @staticmethod
    def _not_found(response):
        """ True when Simkl answered but matched nothing: it replies HTTP 201 with 'added' at 0 and the item under 'not_found' """
        try:
            not_found = response.json().get('not_found') or {}
        except Exception:
            return False
        return any(not_found.get(k) for k in ('movies', 'shows', 'episodes', 'anime'))

    def _retry_watched_by_other_ids(self, url, payload):
        """ Simkl did not know the TMDb id: send the watched mark again with the item's IMDb and TVDB ids from TMDb """
        key = 'movies' if self.tmdb_type == 'movie' else 'shows'
        try:
            from tmdbhelper.lib.api.tmdb.api import TMDb
            external = (TMDb().get_request_sc(self.tmdb_type, self.tmdb_id, append_to_response='external_ids') or {}).get('external_ids') or {}
        except Exception as exc:
            external = {}
            kodi_log(f'Scrobble Simkl watched {self._item_label}: external ids could not be read - {exc}', 1)
        ids = {k: v for k, v in (('imdb', external.get('imdb_id')), ('tvdb', external.get('tvdb_id'))) if v}
        if not ids:
            kodi_log(f'Scrobble Simkl watched {self._item_label}: Simkl did not know the TMDb id and TMDb has no IMDb or TVDB id to try - not marked on Simkl', 1)
            return None
        retry = {key: [{**payload[key][0], 'ids': ids}]}
        response = self.simkl_api.get_api_request(url, postdata=retry, method='json', headers=self.simkl_api.auth_headers)
        found = response is not None and not self._not_found(response)
        kodi_log(f'Scrobble Simkl watched {self._item_label}: Simkl did not know the TMDb id, retried with {"/".join(ids)}: '
                 f'{"Simkl recognised it" if found else "still not recognised by Simkl"}', 1)
        return response

    def _watched_stamp(self):
        try:
            url = f'{self.BASE_URL}/sync/activities?client_id={self.simkl_api.client_id}'
            data = self.simkl_api.get_api_request(url, headers=self.simkl_api.auth_headers).json()
            if self.tmdb_type == 'movie':
                return data['movies']['completed'] or ''
            shows, anime = data['tv_shows'], data.get('anime') or {}   # an anime mark moves Simkl's anime section, not tv_shows
            return f"{shows['watching'] or ''}|{shows['completed'] or ''}|{anime.get('watching') or ''}|{anime.get('completed') or ''}"
        except Exception:
            return None

    def _post_start(self):
        """POST /scrobble/start once a playing time is measured; the rules and the reasons are those of MDbListScrobbler._post_start
        (the service deletes the paused row on a start, so it is sent only when a later pause or stop will certainly save it again).
        An anime episode that resolves to its entry goes out as that entry first, exactly like a pause, with the TMDb numbers as the fallback."""
        with self._service_lock:
            if not self._start_pending or self.stopped:
                return
            if self.external or not self._resume_ready:
                self._start_pending = False
                return
            if self._too_early:
                return  # still owed until 1% is played: the next position update retries
            self._start_pending = False
            payload = self._pause_payload()  # same body as a pause: the item and its progress
            if not payload:
                return
            url = f'{self.BASE_URL}/scrobble/start?client_id={self.simkl_api.client_id}'
            response = None
            target = self._anime_entry()
            if target:
                self._start_sending()
                response = self.simkl_api.get_api_request(
                    url, postdata=self._anime_pause_payload(target), method='json', headers=self.simkl_api.auth_headers)
                self._note_start(response, self.simkl_api)
                kodi_log(f'Scrobble Simkl start {self._item_label}: sent as anime {target[0]} episode {target[1]}: '
                         f'{"accepted" if response is not None else "not accepted, sending the TMDb numbers"}', 1)
            if response is None:
                self._start_sending()
                response = self.simkl_api.get_api_request(
                    url, postdata=payload, method='json', headers=self.simkl_api.auth_headers)
                self._note_start(response, self.simkl_api)
            self._log_scrobble('start', response)

    @PlayerScrobbler.is_scrobbling
    def start(self, tmdb_type, tmdb_id):
        if not self.is_match(tmdb_type, tmdb_id):
            return self.stop(tmdb_type, tmdb_id)
        self._start_baseline()
        self.started = True
        self._start_pending = True
        self._post_start()

    def update_time(self, tmdb_type, tmdb_id, current_time):
        super().update_time(tmdb_type, tmdb_id, current_time)
        if self._start_pending and self.current_time:
            self._post_start()

    @PlayerScrobbler.is_scrobbling
    def pause(self, tmdb_type, tmdb_id):
        if not self.is_match(tmdb_type, tmdb_id):
            return self.stop(tmdb_type, tmdb_id)
        with self._service_lock:
            self._start_pending = False  # paused before the start went out: a later position update must not start a paused item
            self._post_pause()

    @PlayerScrobbler.is_scrobbling
    def stop(self, tmdb_type, tmdb_id):
        if not self.started:
            return
        self._start_pending = False  # no start may follow from here on
        locked = self._service_lock.acquire(timeout=SEEK_LOCK_WAIT)  # a start being sent goes first, the stop follows it
        try:
            if self.progress >= 75:
                self._report_watched(self._mark_watched)
            else:
                self._post_pause()
                if self._rewound_to_start:
                    self._clear_progress_in_db()  # deletes the row the pause just made (its id is stored with it)
                if self.external and self._resume_ready:
                    self.refresh_after_stop()
            self.stopped = True
        finally:
            if locked:
                self._service_lock.release()


def official_wetrakr_scrobbles():
    """ Why the official script.wetrakr add-on already reports the playing item to WeTrakr ('' when it does not). That add-on scrobbles every
    play, plugin:// streams included, unless its scrobble_library_only is on (then only Kodi library files). A second report from TMDb Helper
    would reach WeTrakr twice, from two clients. Not covered when it is missing, disabled, signed out, has its tokens rejected (auth_invalid)
    or has both of its scrobbling switches off. """
    try:
        from xbmc import getCondVisibility
        if not getCondVisibility('System.AddonIsEnabled(script.wetrakr)'):
            return ''
        from xbmcaddon import Addon
        official = Addon('script.wetrakr')
        if not official.getSetting('api_token') or official.getSetting('auth_invalid') == 'true':
            return ''
        if official.getSetting('track_watched') == 'false' and official.getSetting('track_playing') == 'false':
            return ''
        if official.getSetting('scrobble_library_only') != 'true':
            return 'script.wetrakr scrobbles every play'
        try:
            library_item = int(get_infolabel('VideoPlayer.DBID') or 0) > 0
        except (TypeError, ValueError):
            library_item = False
        return 'script.wetrakr scrobbles Kodi library files' if library_item else ''
    except Exception as exc:
        kodi_log(f'WeTrakr: script.wetrakr check failed - {type(exc).__name__}', 1)
        return ''


class WeTrakrScrobbler(PlayerScrobbler):
    """WeTrakr scrobbler — runs alongside the Trakt, MDBList and Simkl scrobblers during playback. Watched marks and resume points are read back
    from WeTrakr by api/wetrakr/sync (7.5.1) when their settings are on; a post WeTrakr accepted drops the saved last_activities, so the
    list reloaded after the stop reads the new data.

    Posts (verified live 2026-11-21, see TMDb_Helper_Report.md):
        POST /scrobble/start?min_progress=75  {'movie': {'ids': {'tmdb': id}}, 'progress': p}
                                               episode: {'show': {'ids': {'tmdb': id}}, 'episode': {'season': s, 'number': e}, 'progress': p}
        POST /scrobble/pause                   same body
        POST /scrobble/stop?min_progress=75    same body. WeTrakr decides: at or above the threshold it logs the play (201), below it keeps a pause (200).
    A start on an item that is already playing only moves the position, so a seek is reported with one more start (the inherited seek handling,
    which calls trakt_scrobbling('start'), is routed to WeTrakr below). A play of the same title within 24 hours is not logged twice by WeTrakr.

    Only for playback started by TMDb Helper: playback started by another add-on gets an inert scrobbler (get_external_playerstrings).
    Inert as well while the official script.wetrakr add-on reports the same play (official_wetrakr_scrobbles).
    """

    service_name = 'WeTrakr'
    MIN_PROGRESS = 75  # same watched threshold as TMDb Helper's other services
    _start_pending = False  # a start is owed: posted once a playing time is measured (see _post_start)

    notice_key = 'wetrakr'

    @property
    def _notice_login(self):
        return self._ready

    def __init__(self, wetrakr_api, total_time, playerstring=None):
        # Mirrors PlayerScrobbler.__init__ but stores wetrakr_api instead of trakt_api.
        if playerstring is not None:
            self._playerstring = playerstring
            self.external = bool(playerstring)
        self.wetrakr_api = wetrakr_api
        self._service_lock = RLock()  # orders this service's start / pause / stop posts: a start must never land after a pause or stop
        self.current_time = 0
        self.total_time = total_time
        ps = self.playerstring
        self.tvdb_id = ps.get('tvdb_id')
        self.imdb_id = ps.get('imdb_id')
        self.tmdb_id = ps.get('tmdb_id')
        self.tmdb_type = self.get_playerstring_tmdb_type()
        self.season = int(ps.get('season') or 0)
        self.episode = int(ps.get('episode') or 0)
        self.stopped = False
        self.started = False
        self._blocked_reason = None  # why nothing is sent: read once per playback

    @property
    def _is_authorized(self):
        return bool(self.wetrakr_api and self.wetrakr_api.is_authorized)

    @property
    def _inert_reason(self):
        """ '' when posts will be sent, else the reason they are not (also the line in the playback plan log) """
        if self._blocked_reason is None:
            if not get_setting('service_wetrakr'):
                self._blocked_reason = 'skipped (WeTrakr is switched off)'
            elif not get_setting('wetrakr_scrobbling'):
                self._blocked_reason = 'skipped (its scrobbling setting is off)'
            elif not self._is_authorized:
                self._blocked_reason = 'skipped (not signed in or no app key)'
            else:
                official = official_wetrakr_scrobbles()
                self._blocked_reason = f'skipped ({official})' if official else ''
        return self._blocked_reason

    @property
    def _ready(self):
        return not self._inert_reason

    @property
    def _resume_ready(self):
        """ Only read by PlayerMonitor's reload decision: True when a post changes something the lists show, i.e. the resume points are read back """
        return bool(self._ready and get_setting('wetrakr_playprogress'))

    @property
    def _watched_ready(self):
        """ As _resume_ready, for the watched marks """
        return bool(self._ready and get_setting('wetrakr_watchedindicators'))

    def external_report(self):
        return self._inert_reason or 'reports start / pause / stop'

    def _forget_last_activities(self, response):
        """ A post WeTrakr accepted changes what its last_activities say: drop the saved answer, so the next list that reads WeTrakr's data asks again
        (the stored stamp then differs and the data is read once more). Only while a read-back setting is on. """
        if response is None or not (200 <= response.status_code < 300):
            return
        if not (get_setting('wetrakr_watchedindicators') or get_setting('wetrakr_playprogress')):
            return
        try:
            self.wetrakr_api.wetrakr_syncdata.reset_lastactivities()
        except Exception as exc:
            kodi_log(f'WeTrakr: last activities not reset - {type(exc).__name__}', 1)

    def _payload(self):
        progress = round(min(max(self.progress, 0), 100), 2)
        try:
            tmdb_id = int(self.tmdb_id)
        except (TypeError, ValueError):
            return None
        if self.tmdb_type == 'movie':
            return {'movie': {'ids': {'tmdb': tmdb_id}}, 'progress': progress}
        if self.tmdb_type == 'tv' and self.season and self.episode:
            return {'show': {'ids': {'tmdb': tmdb_id}}, 'episode': {'season': self.season, 'number': self.episode}, 'progress': progress}
        return None

    def _post(self, action):
        """ Send one scrobble post (the caller holds _service_lock and has checked _ready) """
        payload = self._payload()
        if not payload:
            return
        params = {'min_progress': self.MIN_PROGRESS} if action in ('start', 'stop') else None
        if action == 'start':
            self._start_sending()
        response = self.wetrakr_api.scrobble(action, payload, params)
        if action == 'start':
            self._note_start(response)
        self._log_scrobble(action, response)
        if action in ('pause', 'stop'):
            self._forget_last_activities(response)

    def _drop_new_point(self):
        """ Remove the resume point a stop under 1% has just left (see _rewound_to_start) """
        try:
            payload = dict(self._payload() or {})
            payload.pop('progress', None)
            if payload:
                response = self.wetrakr_api.user_request('DELETE', '/scrobble/playing', body=payload)
                kodi_log(f'Scrobble WeTrakr remove resume point {self._item_label}: HTTP {getattr(response, "status_code", "no answer")}', 1)
        except Exception as exc:
            kodi_log(f'Scrobble WeTrakr remove resume point {self._item_label}: failed - {type(exc).__name__}', 1)

    def _owe_seek_start(self):
        if not self._start_pending:
            self._start_pending = self._seek_repost = True

    def _post_start(self):
        """ POST /scrobble/start once a playing time is measured. WeTrakr takes a start on a paused item as "playing at this position", so a
        start at 0% sent before the real position is known would overwrite the item's resume point, and a quick stop with no playing time
        posts nothing (see _nothing_played). Serialised with pause and stop (_service_lock) so a start never lands after them. A failure is not retried. """
        with self._service_lock:
            if not self._start_pending or self.stopped:
                return
            if not self._ready:
                self._start_pending = False
                return
            if self._too_early:
                return  # still owed until 1% is played: the next position update retries
            self._start_pending = False
            self.notice_muted, self._seek_repost = self._seek_repost, False
            try:
                self._post('start')
            finally:
                self.notice_muted = False

    @PlayerScrobbler.is_scrobbling
    def trakt_scrobbling(self, method):
        """ The inherited seek handling re-posts a start through this name once skipping has settled; here it goes to WeTrakr """
        if method != 'start':
            return
        with self._service_lock:
            if self.stopped or not self._ready or self._too_early:
                return
            self._post('start')

    @PlayerScrobbler.is_scrobbling
    def start(self, tmdb_type, tmdb_id):
        if not self.is_match(tmdb_type, tmdb_id):
            return self.stop(tmdb_type, tmdb_id)
        self.started = True
        self._start_pending = True
        self._post_start()

    def update_time(self, tmdb_type, tmdb_id, current_time):
        super().update_time(tmdb_type, tmdb_id, current_time)
        if self._start_pending and self.current_time:
            self._post_start()

    @PlayerScrobbler.is_scrobbling
    def pause(self, tmdb_type, tmdb_id):
        if not self.is_match(tmdb_type, tmdb_id):
            return self.stop(tmdb_type, tmdb_id)
        with self._service_lock:
            self._start_pending = False  # paused before the start went out: a later position update must not start a paused item
            if self._ready and not self._nothing_played('pause'):
                self._post('pause')

    @PlayerScrobbler.is_scrobbling
    def stop(self, tmdb_type, tmdb_id):
        if not self.started:
            return
        self._stopping = True  # a skip re-post not sent yet is dropped (see PlayerScrobbler._seek_post)
        self._start_pending = False  # no start may follow from here on
        seek_locked = self._seek_lock.acquire(timeout=SEEK_LOCK_WAIT)  # a skip re-post being sent goes first, the stop follows it
        locked = self._service_lock.acquire(timeout=SEEK_LOCK_WAIT)
        try:
            if self._ready and not self._nothing_played('stop'):
                self._post('stop')  # WeTrakr itself logs the play at or above MIN_PROGRESS and keeps a pause below it
                if self._rewound_to_start:
                    self._drop_new_point()
            self.stopped = True
        finally:
            if locked:
                self._service_lock.release()
            if seek_locked:
                self._seek_lock.release()

    # Nothing of the Trakt-specific follow-up applies: no Kodi library mark (Trakt's scrobbler does it), no stats, no list refresh in this phase
    def update_stats(self):
        return

    def set_kodi_watched(self):
        return

    def refresh_after_stop(self):
        return


class PlayerItem():
    def __init__(self, parent):
        self._parent = parent

    @property
    def baseitem(self):
        try:
            return self._baseitem
        except AttributeError:
            self._baseitem = self.get_baseitem()
            return self._baseitem

    def get_baseitem(self):
        if not self._parent.isPlayingVideo():
            return
        return self._parent.ib.get_item(
            self._parent.tmdb_type,
            self._parent.tmdb_id,
            self._parent.season,
            self._parent.episode)

    @property
    def details(self):
        try:
            return self._details
        except AttributeError:
            self._details = self.get_baseitem_details()
            return self._details

    def get_baseitem_details(self):
        if not self.baseitem:
            return {}
        return self.baseitem['listitem']

    @property
    def artwork(self):
        try:
            return self._artwork
        except AttributeError:
            self._artwork = self.get_baseitem_artwork()
            return self._artwork

    def get_baseitem_artwork(self):
        if not self.baseitem:
            return {}
        return self.baseitem['artwork']

    @property
    def meta(self):
        try:
            return self._meta
        except AttributeError:
            self._meta = self.get_meta()
            return self._meta

    def get_meta(self):
        info_tag = self.get_player_info_tag()

        if not info_tag:
            return {}

        meta = {}
        meta['DbId'] = info_tag.getDbId()
        meta['MediaType'] = info_tag.getMediaType()
        meta['Title'] = info_tag.getTitle()
        meta['Year'] = info_tag.getYear()

        if self._parent.isPlayingVideo():
            meta['IMDBNumber'] = info_tag.getIMDBNumber()
            meta['TVShowTitle'] = info_tag.getTVShowTitle()
            meta['Season'] = info_tag.getSeason()
            meta['Episode'] = info_tag.getEpisode()
            meta['UniqueID.tvshow.tmdb'] = info_tag.getUniqueID('tvshow.tmdb')
            meta['UniqueID.tvshow.imdb'] = info_tag.getUniqueID('tvshow.imdb')
            meta['UniqueID.tmdb'] = info_tag.getUniqueID('tmdb')
            meta['UniqueID.imdb'] = info_tag.getUniqueID('imdb')

        return meta

    def get_player_info_tag(self):
        if self._parent.isPlayingVideo():
            return self._parent.getVideoInfoTag()
        if self._parent.isPlayingAudio():
            return self._parent.getMusicInfoTag()

    @property
    def dbtype(self):
        return self.meta.get('MediaType')

    @property
    def dbid(self):
        return self.meta.get('DbId')

    @property
    def imdb_id(self):
        if self.dbtype != 'movie':
            return
        return self.meta.get('IMDBNumber')

    @property
    def query(self):
        if self.dbtype == 'episode':
            return self.meta.get('TVShowTitle')
        return self.meta.get('Title')

    @property
    def year(self):
        if self.dbtype == 'episode':
            return
        return self.meta.get('Year')

    @property
    def epyear(self):
        if self.dbtype != 'episode':
            return
        return self.meta.get('Year')

    @property
    def season(self):
        if self.dbtype != 'episode':
            return
        return self.meta.get('Season')

    @property
    def episode(self):
        if self.dbtype != 'episode':
            return
        return self.meta.get('Episode')

    @property
    def tmdb_type(self):
        if self.dbtype == 'movie':
            return 'movie'
        if self.dbtype == 'episode':
            return 'tv'
        return ''

    @property
    def tmdb_id(self):
        try:
            return self._tmdb_id
        except AttributeError:
            self._tmdb_id = self.get_tmdb_id()
            return self._tmdb_id

    def get_tmdb_id_parent(self):
        valid_id = self._parent.valid_tmdb_id  # Other add-ons can set a non-integer value: that counts as missing

        if self.dbtype != 'episode':
            return valid_id(self.meta.get('UniqueID.tmdb'))

        tmdb_id = valid_id(self.meta.get('UniqueID.tvshow.tmdb'))

        return tmdb_id or self._parent.get_tmdb_id_parent(
            tmdb_id=valid_id(self.meta.get('UniqueID.tmdb')),
            trakt_type='episode',
            season_episode_check=(
                self.season,
                self.episode,
            )
        )

    def get_tmdb_id(self):
        if self.dbtype not in ('episode', 'movie'):
            return

        tmdb_id = self.get_tmdb_id_parent()

        return tmdb_id or self._parent.get_tmdb_id(
            self.tmdb_type,
            self.imdb_id,
            self.query,
            self.year,
            self.epyear
        )

    def get_ratings(self):
        if not self.details:
            return {}
        if get_condvisibility("Skin.HasSetting(TMDbHelper.DisableRatings)"):
            return {}
        try:
            trakt_type = {'movie': 'movie', 'tv': 'show'}[self.tmdb_type]
        except KeyError:
            trakt_type = None
        if not trakt_type:
            return {}
        details = self.details

        # All rating functions write to non-overlapping keys in details['infoproperties']
        # so they are safe to run in parallel under CPython's GIL.
        threads = [
            SafeThread(target=self._parent.get_omdb_ratings, args=(details,)),
            SafeThread(target=self._parent.get_imdb_top250_rank, args=(details,), kwargs={'trakt_type': trakt_type}),
            SafeThread(target=self._parent.get_tvdb_awards, args=(details, self.tmdb_type, self.tmdb_id)),
            SafeThread(target=self._parent.get_trakt_ratings, args=(details, trakt_type), kwargs={'season': self.season, 'episode': self.episode}),
            SafeThread(target=self._parent.get_mdblist_ratings, args=(details, trakt_type), kwargs={'tmdb_id': self.tmdb_id}),
        ]
        if self.tmdb_type == 'movie':  # these never count for an episode; focused=False = saved scores only
            threads += [
                SafeThread(target=self._parent.get_anime_ratings, args=(details, self.tmdb_type, self.tmdb_id)),
                SafeThread(target=self._parent.get_asian_ratings, args=(details, self.tmdb_type, self.tmdb_id), kwargs={'focused': False}),
            ]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        if self.episode not in (None, ''):
            keep_episode_imdb(details['infoproperties'])
        details['infoproperties'].pop('average_rating', None)
        average = get_average_rating(details['infoproperties'], self.season if self.tmdb_type == 'tv' else None)
        if average:
            details['infoproperties']['average_rating'] = average

        return details.get('infoproperties', {})

    def get_artwork(self):
        if get_condvisibility("Skin.HasSetting(TMDbHelper.DisableArtwork)"):
            return {}
        if not self.artwork:
            return {}
        self.details['art'] = self._parent.ib.get_item_artwork(self.artwork, is_season=True if self.season else False)
        return self.details['art']


class PlayerMonitor(Player, CommonMonitorFunctions):
    def __init__(self):
        Player.__init__(self)
        CommonMonitorFunctions.__init__(self)
        self.property_prefix = 'Player'
        # PlayerInfoString outlives the play that wrote it. These survive stops (so not in reset_properties):
        self._own_nonce = None  # nonce of the marker last bound to a playing item
        self._own_item = None  # (tmdb type, tmdb id, season, episode) it was bound to
        self._av_started = bool(self.isPlaying())  # the service can start during a video
        self.rate_watch = self._new_rate_watch()
        self._notices = self._new_notices()
        self._notice_info = {}
        self.reset_properties()

    @staticmethod
    def _new_rate_watch():
        try:
            from tmdbhelper.lib.monitor.rate_watch import RateWatch
            return RateWatch()
        except Exception as exc:
            kodi_log(f'RatePopup: not available - {type(exc).__name__}: {exc}', 1)

    def _rate(self, step, *args):
        """Rating popup: a fault there never reaches scrobbling."""
        watch = getattr(self, 'rate_watch', None)
        if not watch:
            return
        try:
            getattr(watch, step)(*args)
        except Exception as exc:
            kodi_log(f'RatePopup: {step} failed - {type(exc).__name__}: {exc}', 1)

    def onAVStarted(self):
        self._av_started = True
        self._hold_started()
        self._open_stop_window()
        self.get_playingitem()

    def onAVChange(self):
        self.get_playingitem()

    def onPlayBackEnded(self):
        self._rate('stopped', True)
        self._hold_quiet()
        self._stop_and_reset()

    def onPlayBackStopped(self):
        self._rate('stopped', False)
        self._hold_quiet()
        self._stop_and_reset()

    def onPlayBackError(self):
        self._rate('discard')
        self._hold_quiet()

    def _hold_started(self):
        """Cross-Service Sync: the video is up, so its "starting" hold ends (a short trailer does not end it)."""
        from tmdbhelper.lib.monitor import bridge_hold
        self._hold_real_item = bridge_hold.is_real_item(self)
        self._lists_real_item = self._hold_real_item  # kept for the stop: _hold_quiet resets the other one first
        if self._hold_real_item:
            bridge_hold.clear_hold('TMDbHelper.Start', force=True)  # set by the script that started the play

    def _hold_quiet(self):
        """Cross-Service Sync waits a moment after a video stops."""
        from tmdbhelper.lib.monitor import bridge_hold
        if getattr(self, '_hold_real_item', True):
            bridge_hold.set_hold('TMDbHelper.Quiet', bridge_hold.QUIET)
        self._hold_real_item = True

    def _played_shows(self):
        """lists_scope of what is playing, from the scrobblers' identities (not self.tmdb_id, an episode id for some external plays)."""
        try:
            from tmdbhelper.lib.items.widget_cache import lists_scope
            pairs = [(getattr(s, 'tmdb_type', ''), getattr(s, 'tmdb_id', None), getattr(s, 'season', None)) for s in (
                getattr(self, 'scrobbler', None), getattr(self, 'mdb_scrobbler', None),
                getattr(self, 'simkl_scrobbler', None), getattr(self, 'wetrakr_scrobbler', None)) if s]
            identity = getattr(self, '_lists_identity', None) or {}
            pairs.append((identity.get('tmdb_type'), identity.get('tmdb_id'), identity.get('season')))
            return lists_scope(pairs, getattr(self, '_lists_real_item', True))
        except Exception as exc:
            kodi_log(f'EpList: played show not known: {exc}', 1)
            return None

    @staticmethod
    def _drop_episode_lists(shows=None):
        """Saved episode lists (widget_cache) hold watched marks and resume points: none from before this moment is shown.
        The saved season lists stay while the stop window is open (7.5.131): the reload after the watch services synced (or the guard) drops them."""
        from tmdbhelper.lib.items.widget_cache import drop_played, stop_window_open
        drop_played(shows, keep_seasons=stop_window_open())

    @staticmethod
    def _open_stop_window():
        try:
            from tmdbhelper.lib.items.widget_cache import note_play_start
            note_play_start()
        except Exception as exc:
            kodi_log(f'EpList: stop window not opened: {exc}', 1)

    def _stop_and_reset(self):
        started, self._av_started = self._av_started, bool(self.isPlaying())  # True again when the next video is already up (late stop of the last one)
        if not started and not self.scrobbler:  # 7.5.181: nothing was played, so nothing changed
            kodi_log('EpList: the video never started, saved lists kept', 1)
            self.reset_properties()
            return
        try:
            from tmdbhelper.lib.items.widget_cache import note_play_stop, STOP_AT, PLAY_AT, _home_float
            kept = note_play_stop()
            stop_at, play_at = _home_float(STOP_AT), _home_float(PLAY_AT)
        except Exception as exc:
            kept, stop_at, play_at = False, 0.0, 0.0
            kodi_log(f'EpList: stop window not noted: {exc}', 1)
        shows = self._played_shows()
        self._drop_episode_lists(shows)
        try:
            self.scrobbler_stop()
        finally:
            self._drop_episode_lists(shows)  # again: a list built while the stop was being reported
        label = getattr(getattr(self, 'scrobbler', None), '_item_label', '')
        self.reset_properties()
        if kept and stop_at:
            from tmdbhelper.lib.addon.thread import SafeThread
            SafeThread(target=_stop_window_guard, args=(stop_at, play_at, label, shows)).start()

    def onPlayBackPaused(self):
        self.scrobbler_pause()

    def onPlayBackResumed(self):
        self.scrobbler_start()

    def onPlayBackSeek(self, time, seekOffset):
        self.scrobbler_seek(time / 1000)  # Kodi gives the new position in milliseconds

    def onPlayBackSeekChapter(self, chapter):
        self.scrobbler_seek(self.getTime())

    def reset_player_item(self):
        self.player_item = PlayerItem(self)

    def reset_properties(self):
        self.clear_properties()
        self.clear_artwork()
        self.previous_item = None
        self.current_item = None
        self.playerstring = None
        self._lists_identity = None  # 7.5.181: a later play that fails must not count as this one
        self.scrobbler = None
        self.mdb_scrobbler = None
        self.simkl_scrobbler = None
        self.wetrakr_scrobbler = None

    def scrobbler_start(self):
        if not self.scrobbler:
            return
        self.scrobbler.start(self.tmdb_type, self.tmdb_id)
        if self.mdb_scrobbler:
            self.mdb_scrobbler.start(self.tmdb_type, self.tmdb_id)
        if self.simkl_scrobbler:
            self.simkl_scrobbler.start(self.tmdb_type, self.tmdb_id)
        if self.wetrakr_scrobbler:
            self.wetrakr_scrobbler.start(self.tmdb_type, self.tmdb_id)

    def scrobbler_pause(self):
        if not self.scrobbler:
            return
        self.scrobbler.pause(self.tmdb_type, self.tmdb_id)
        if self.mdb_scrobbler:
            self.mdb_scrobbler.pause(self.tmdb_type, self.tmdb_id)
        if self.simkl_scrobbler:
            self.simkl_scrobbler.pause(self.tmdb_type, self.tmdb_id)
        if self.wetrakr_scrobbler:
            self.wetrakr_scrobbler.pause(self.tmdb_type, self.tmdb_id)

    def scrobbler_seek(self, current_time):
        if not self.scrobbler:
            return
        for s in (self.mdb_scrobbler, self.simkl_scrobbler):
            if s:
                s.update_time(self.tmdb_type, self.tmdb_id, current_time)  # their pause and stop post this position
        self.scrobbler.seek(self.tmdb_type, self.tmdb_id, current_time)
        if self.wetrakr_scrobbler:
            self.wetrakr_scrobbler.seek(self.tmdb_type, self.tmdb_id, current_time)  # WeTrakr moves the playing position with one more start

    def scrobbler_stop(self):
        if not self.scrobbler:
            return
        scrobblers = [s for s in (self.scrobbler, self.mdb_scrobbler, self.simkl_scrobbler, self.wetrakr_scrobbler) if s]
        # External playback: the services post and reload from their own threads. Holding the gate from here keeps a quick thread's
        # reload from running before a slower service has started, so the list and the widgets reload once, after the last one.
        token = RELOAD_GATE.hold() if any(s.external for s in scrobblers) else None
        try:
            self._stop_scrobblers(scrobblers)
        finally:
            if token:
                RELOAD_GATE.release(token)

    def _new_notices(self):
        try:
            from tmdbhelper.lib.monitor import scrobble_notice
            return scrobble_notice.Collector(self._notice_show)
        except Exception:
            return None

    def _notice_started(self, own):
        """ Scrobble notice: give this video's scrobblers their own title (the next item's stop arrives after self.query changed) """
        try:
            from functools import partial
            import time
            from tmdbhelper.lib.monitor import scrobble_notice
            if not self._notices or not get_setting('scrobble_notice'):
                return
            scrobblers = [s for s in (self.scrobbler, self.mdb_scrobbler, self.simkl_scrobbler, self.wetrakr_scrobbler) if s]
            used = [s.notice_key for s in scrobblers if s.notice_ready]
            if not used:
                return
            title = f'{self.query or ""}'
            # the Trakt scrobbler is empty for a Seren play (Seren does Trakt itself), so take the numbers from any that has them
            ep = next((s for s in scrobblers if s.tmdb_type == 'tv' and s.season and s.episode), None)
            if ep:
                title = f'{title} {int(ep.season)}x{int(ep.episode):02d}'.strip()
            if time.time() - self._notice_info.get('last', ('', 0))[1] > scrobble_notice.REPEAT:
                self._notice_info = {}  # a new play: a failure that goes on is said again, a double start still is not
            info = self._notice_context(title)
            info.setdefault('used', set()).update(used)  # Seren's post comes first: it must not count as the only service
            for s in scrobblers:
                s.notice_sink = partial(self._notices.add, context=info, used=used)
        except Exception as exc:  # the notice must never reach scrobbling
            kodi_log(f'ScrobbleNotice: start - {type(exc).__name__}: {exc}', 1)

    def _notice_context(self, title):
        """ One per title, so that Seren's results and ours for the same play end up in one notice """
        if self._notice_info.get('title') != title:
            self._notice_info = {'title': title}
        return self._notice_info

    def notice_from_player(self, data):
        """ Seren hands over its own scrobble results while our notice is on: one notice then speaks for both """
        try:
            if self._notices and data.get('service') in ('trakt', 'mdblist', 'simkl', 'wetrakr') and data.get('outcome') in ('ok', 'queued', 'failed'):
                self._notices.add(data['service'], data['outcome'], self._notice_context(f'{data.get("title") or ""}'), data.get('used') or [])
        except Exception as exc:
            kodi_log(f'ScrobbleNotice: handover - {type(exc).__name__}: {exc}', 1)

    def _notice_show(self, info, results, used):
        try:
            from tmdbhelper.lib.monitor import scrobble_notice
            from tmdbhelper.lib.addon.plugin import get_localized, ADDONPATH
            text = scrobble_notice.message(results, used, [get_localized(n) for n in (32884, 32885, 32886, 32887)])
            if not text:
                return
            if scrobble_notice.repeated(info, text, results):
                kodi_log(f'ScrobbleNotice: {info["title"]} {results} -> not repeated', 1)
                return
            if scrobble_notice.over_limit(results):
                kodi_log(f'ScrobbleNotice: {info["title"]} {results} -> failure limit reached', 1)
                return
            kodi_log(f'ScrobbleNotice: {info["title"]} {results} -> {text}', 1)
            scrobble_notice.show(info['title'] or 'TMDb Helper', text, f'{ADDONPATH}/icon.png')
        except Exception as exc:
            kodi_log(f'ScrobbleNotice: show - {type(exc).__name__}: {exc}', 1)

    def _stop_scrobblers(self, scrobblers):
        was_stopped = [s.stopped for s in scrobblers]
        self.scrobbler.stop(self.tmdb_type, self.tmdb_id)
        if self.mdb_scrobbler:
            self.mdb_scrobbler.stop(self.tmdb_type, self.tmdb_id)
        if self.simkl_scrobbler:
            self.simkl_scrobbler.stop(self.tmdb_type, self.tmdb_id)
        if self.wetrakr_scrobbler:
            self.wetrakr_scrobbler.stop(self.tmdb_type, self.tmdb_id)  # before the reload below: the lists must find WeTrakr's changed activity stamp
        # One reload after all the posts, not one per service: a reload that runs before the last post renders the old data.
        # External playback reloads from its own scrobblers (they post later, in a background thread).
        if any(s.external for s in scrobblers) or not any(s.stopped and not before for s, before in zip(scrobblers, was_stopped)):
            return  # an inert scrobbler (no identity for its service) is not external, so every scrobbler is asked
        if any(s._resume_ready or s._watched_ready for s in scrobblers):  # nothing was posted to any service: nothing changed to show
            self.scrobbler.refresh_after_stop()

    def update_time(self):
        self._rate('tick', self)
        if not self.scrobbler:
            return
        try:
            current_time = self.getTime()
        except RuntimeError:  # Kodi is not playing any file: the video ended between the poll and this call
            return
        self.scrobbler.update_time(self.tmdb_type, self.tmdb_id, current_time)
        if self.mdb_scrobbler:
            self.mdb_scrobbler.update_time(self.tmdb_type, self.tmdb_id, current_time)
        if self.simkl_scrobbler:
            self.simkl_scrobbler.update_time(self.tmdb_type, self.tmdb_id, current_time)
        if self.wetrakr_scrobbler:
            self.wetrakr_scrobbler.update_time(self.tmdb_type, self.tmdb_id, current_time)

    def get_external_show_tmdb_id(self, meta):
        """ TMDb id of a playing episode's show from the show's IMDb id in the info tag, for add-ons that tag an episode with
        the IMDb id only (Elementum). The lookup is TMDb's cached /find by id, never a title search; an episode's own tt id has
        no tv result, so it yields nothing rather than a wrong show """
        for key in ('UniqueID.tvshow.imdb', 'UniqueID.imdb', 'IMDBNumber'):
            imdb_id = f'{meta.get(key) or ""}'
            if not imdb_id.startswith('tt'):
                continue
            try:
                tmdb_id = self.get_tmdb_id('tv', imdb_id=imdb_id)
            except Exception as exc:
                kodi_log(f'External playback: TMDb lookup for {imdb_id} failed - {exc}', 1)
                continue
            if f'{tmdb_id or ""}'.isdigit():
                return tmdb_id

    def get_external_identity(self):
        """ Identity of the playing item from the explicit ids in Kodi's info tag - never a title search.
        {} unless the tag has a TMDb id (plus season and episode for an episode) """
        meta = self.player_item.meta
        if self.dbtype == 'movie':
            tmdb_id, season, episode = meta.get('UniqueID.tmdb'), 0, 0
        else:
            tmdb_id, season, episode = meta.get('UniqueID.tvshow.tmdb'), meta.get('Season'), meta.get('Episode')
            if not f'{tmdb_id or ""}'.isdigit():
                # Seren stores the SHOW's id under plain 'tmdb' on an episode, which is indistinguishable from an episode id
                # (Elementum): accept it only when Seren's handshake names this very show, season and episode
                shows_id = meta.get('UniqueID.tmdb')
                if f'{shows_id or ""}'.isdigit() and get_external_handshake_origin(
                        {'tmdb_type': 'episode', 'tmdb_id': f'{shows_id}', 'season': season or 0, 'episode': episode or 0}):
                    tmdb_id = shows_id
            if not f'{tmdb_id or ""}'.isdigit() and (season or 0) > 0 and (episode or 0) > 0:
                tmdb_id = self.get_external_show_tmdb_id(meta)
        if not f'{tmdb_id or ""}'.isdigit() or not int(tmdb_id):
            return {}
        if self.dbtype == 'episode' and not ((season or 0) > 0 and (episode or 0) > 0):
            return {}
        identity = {'tmdb_type': self.dbtype, 'tmdb_id': f'{tmdb_id}'}
        if self.dbtype == 'movie':
            imdb_id = meta.get('IMDBNumber')
            if imdb_id and f'{imdb_id}'.startswith('tt'):
                identity['imdb_id'] = imdb_id
        else:
            identity['season'], identity['episode'] = season, episode
        return identity

    def get_external_origin(self, identity=None):
        """ Id of the add-on that started the playing item, '' if it is not visible: the plugin:// path Kodi shows for a
        resolved item, else a Home-property handshake from an add-on that plays a stream URL (needs the item's identity) """
        for path in self.get_external_paths():
            if path and f'{path}'.startswith('plugin://'):
                return f'{path}'[len('plugin://'):].split('/', 1)[0]
        return get_external_handshake_origin(identity) if identity else ''

    def get_external_paths(self):
        """ Paths Kodi shows for the playing item: its info tag, the file being played and the folder it came from """
        paths = [get_infolabel('Player.Filenameandpath'), get_infolabel('Player.Folderpath')]
        try:
            paths.insert(0, self.getVideoInfoTag().getFilenameAndPath())
        except Exception:
            pass
        return paths

    def is_kodi_library_item(self):
        """ True for a movie or episode played from the Kodi library (it has a library id). A .strm library item is not one: its file
        holds the add-on's URL, so an add-on (Elementum, Seren) is playing it """
        try:
            if int(self.dbid or 0) <= 0:
                return False
        except (TypeError, ValueError):
            return False
        return not any(f'{path}'.lower().endswith('.strm') for path in self.get_external_paths() if path)

    def is_own_playback(self):
        """ True when TMDb Helper's own player started the playing item. The PlayerInfoString it wrote stays after that play,
        so the show or movie id alone is not enough: another add-on's next episode of the same show would be taken for it.
        A marker belongs to the episode that first turned up with it: the same one starting again (a player retrying another
        source) is still own, a different one is not. The marker's own numbers are only compared when it has no nonce: a player
        may number its stream differently from the episode asked for. """
        own = PlayerScrobbler.get_playerstring()
        if self.dbtype not in ('movie', 'episode'):
            return bool(own)  # the item says nothing about itself: the marker is all there is, as before
        own_type = 'movie' if own.get('tmdb_type') == 'movie' else 'tv' if own.get('tmdb_type') in ('season', 'episode', 'tv') else ''
        if not own.get('tmdb_id') or f'{own["tmdb_id"]}' != f'{self.tmdb_id}' or own_type != self.tmdb_type:
            return False

        def number(value):
            try:
                return max(int(value), 0)  # Kodi gives -1 when unset
            except (TypeError, ValueError):
                return 0

        season, episode = (number(self.season), number(self.episode)) if self.tmdb_type == 'tv' else (0, 0)
        item = (self.tmdb_type, f'{self.tmdb_id}', season, episode)
        nonce = own.get('nonce')
        if nonce:
            changed = nonce == self._own_nonce and self._own_item != item
            if changed and self.tmdb_type == 'tv':  # numbers filled in late for the same item are not a different item
                changed = all((season, episode, self._own_item[2], self._own_item[3]))
            if not changed:
                self._own_nonce, self._own_item = nonce, item
                return True
        else:  # written before 7.5.116
            own_numbers = (number(own.get('season')), number(own.get('episode')))
            if self.tmdb_type != 'tv' or not all((season, episode) + own_numbers) or (season, episode) == own_numbers:
                return True

        kodi_log(f'Playback marker of an earlier TMDb Helper play (S{own.get("season")}E{own.get("episode")}) does not belong to '
                 f'this item ({self.tmdb_type} {self.tmdb_id} S{season}E{episode}) - treated as another add-on\'s playback', 1)
        return False

    def get_external_playerstrings(self, own=False):
        """ Observer (setting scrobble_external_playback, on by default) for playback started by another add-on.
        Returns the identity each scrobbler is built with, {} per service to leave it inert, or {} overall when TMDb Helper's
        own player started the item (the scrobblers then read its marker). Never {} overall otherwise: the marker is stale.
        - Identity comes from the info tag only. No TMDb id there means nothing is reported.
        - A Kodi library item that no add-on is playing (no plugin origin, has a library id) is not reported.
        - A service the playing add-on reports to itself is left alone. Trakt is also off unless scrobble_external_trakt is on.
        """
        self._external_log = None
        self._lists_identity = None
        if own:
            return {}  # Started by TMDb Helper's own player: the normal scrobblers cover it
        if not get_setting('scrobble_external_playback') or self.dbtype not in ('movie', 'episode'):
            return {'trakt': {}, 'mdblist': {}, 'simkl': {}, 'wetrakr': {}}  # not ours: never let a scrobbler read the marker

        identity = self.get_external_identity()
        origin = self.get_external_origin(identity)
        if not identity:
            kodi_log(f'External playback ({origin or "origin unknown"}): no TMDb id in the info tag - nothing reported', 1)
            return {'trakt': {}, 'mdblist': {}, 'simkl': {}, 'wetrakr': {}}

        if not origin and self.is_kodi_library_item():
            kodi_log('External playback (Kodi library item): not reported - only plays started by add-ons are observed', 1)
            return {'trakt': {}, 'mdblist': {}, 'simkl': {}, 'wetrakr': {}}

        self._lists_identity = identity  # 7.5.165: which show's saved lists a stop touches, also when no service is told
        owned = get_external_owned_services(origin)
        plan = {
            'trakt': identity if get_setting('scrobble_external_trakt') and 'trakt' not in owned else {},
            'mdblist': {} if 'mdblist' in owned else identity,
            'simkl': {} if 'simkl' in owned else identity,
            'wetrakr': {},  # phase 2: only playback started by TMDb Helper is scrobbled to WeTrakr
        }
        skipped = {key: 'skipped (reported by the add-on)' if key in owned else 'skipped (off)' for key in plan if not plan[key]}
        skipped['wetrakr'] = 'skipped (add-on playback is not reported to WeTrakr yet)'
        self._external_log = (origin, identity, skipped)  # Logged by log_external_plan once the scrobblers say what they will send
        return plan

    def log_external_plan(self):
        if not self._external_log:
            return
        origin, identity, skipped = self._external_log
        self._external_log = None
        scrobblers = {'trakt': self.scrobbler, 'mdblist': self.mdb_scrobbler, 'simkl': self.simkl_scrobbler, 'wetrakr': self.wetrakr_scrobbler}
        summary = ', '.join(
            f'{name} {skipped.get(key) or scrobblers[key].external_report()}'
            for key, name in (('trakt', 'Trakt'), ('mdblist', 'MDBList'), ('simkl', 'Simkl'), ('wetrakr', 'WeTrakr')))
        kodi_log(f'External playback ({origin or "origin unknown"}) {identity}: {summary}', 1)

    def log_scrobble_plan(self):
        """ Own playback (started by TMDb Helper's player): what each service will be sent. External playback logs its own line """
        scrobblers = (self.scrobbler, self.mdb_scrobbler, self.simkl_scrobbler, self.wetrakr_scrobbler)
        if self.scrobbler.external or not self.scrobbler.tmdb_id:
            return
        item = f'{self.scrobbler.tmdb_type} {self.scrobbler.tmdb_id}' + (
            f' S{self.scrobbler.season}E{self.scrobbler.episode}' if self.scrobbler.tmdb_type == 'tv' else '')
        if not self.scrobbler.total_time:
            return kodi_log(f'Scrobbling {item}: Kodi gave no duration for this video, so nothing will be reported to Trakt, MDBList, Simkl or WeTrakr', 1)
        kodi_log(f'Scrobbling {item} ({self.scrobbler.total_time:.0f}s): ' + ', '.join(
            f'{s.service_name} {s.external_report()}' for s in scrobblers), 1)

    @property
    def details(self):
        return self.player_item.details

    @property
    def artwork(self):
        return self.player_item.artwork

    @property
    def dbtype(self):
        return self.player_item.dbtype

    @property
    def dbid(self):
        return self.player_item.dbid

    @property
    def imdb_id(self):
        return self.player_item.imdb_id

    @property
    def query(self):
        return self.player_item.query

    @property
    def year(self):
        return self.player_item.year

    @property
    def epyear(self):
        return self.player_item.epyear

    @property
    def season(self):
        return self.player_item.season

    @property
    def episode(self):
        return self.player_item.episode

    @property
    def tmdb_type(self):
        return self.player_item.tmdb_type

    @property
    def tmdb_id(self):
        return self.player_item.tmdb_id

    def update_crop(self):
        if get_condvisibility("!Skin.HasSetting(TMDbHelper.EnableCrop)"):
            return

        art = self.details.get('art') or {}

        clearlogo = (
            get_infolabel('Player.Art(clearlogo)')
            or get_infolabel('Player.Art(artist.clearlogo)')
            or get_infolabel('Player.Art(tvshow.clearlogo)')
            or art.get('clearlogo')
            or art.get('tvshow.clearlogo'))

        if clearlogo != self.previous_clearlogo:
            ImageFunctions(method='crop', is_thread=False, prefix='Player', artwork=clearlogo).run()
            self.previous_clearlogo = clearlogo

    def update_blur(self):
        if get_condvisibility("!Skin.HasSetting(TMDbHelper.EnableBlur)"):
            return

        art = self.details.get('art') or {}

        fanart = (
            get_infolabel('Player.Art(fanart)')
            or get_infolabel('Player.Art(artist.fanart)')
            or get_infolabel('Player.Art(tvshow.fanart)')
            or art.get('fanart')
            or art.get('tvshow.fanart'))

        poster = (
            get_infolabel('Player.Art(poster)')
            or get_infolabel('Player.Art(artist.poster)')
            or get_infolabel('Player.Art(tvshow.poster)')
            or get_infolabel('Player.Icon')
            or art.get('poster')
            or art.get('tvshow.poster'))

        if poster != self.previous_poster:
            ImageFunctions(method='blur', is_thread=False, prefix='Player.Poster', artwork=poster).run()
            self.previous_poster = poster

        if fanart != self.previous_fanart:
            ImageFunctions(method='blur', is_thread=False, prefix='Player.Fanart', artwork=fanart).run()
            self.previous_fanart = fanart

    def update_artwork(self):
        self.update_crop()
        self.update_blur()

    def clear_artwork(self):
        self.clear_property('CropImage')
        self.clear_property('CropImage.Original')
        self.clear_property('Poster.BlurImage')
        self.clear_property('Poster.BlurImage.Original')
        self.clear_property('Fanart.BlurImage')
        self.clear_property('Fanart.BlurImage.Original')
        self.previous_clearlogo = None
        self.previous_poster = None
        self.previous_fanart = None

    def get_playingitem(self):
        # Kodi can deliver onAVStarted / onAVChange after playback already ended (a stream that dies while opening):
        # every player call then raises RuntimeError. Stop quietly in that case only; the stop callback cleans up.
        try:
            self._get_playingitem()
        except RuntimeError:
            if self.isPlaying():
                raise
            kodi_log('Player: playback ended before the item could be read', 1)

    def _get_playingitem(self):
        # Check that video other than dummy splash video is playing
        if self.getPlayingFile() and self.getPlayingFile().endswith('dummy.mp4'):
            self.reset_properties()
            return

        # Get fresh info tags etc.
        self.reset_player_item()
        self.current_item = (
            self.dbtype,
            self.dbid,
            self.imdb_id,
            self.query,
            self.year,
            self.epyear,
            self.season,
            self.episode,
        )

        # Avoid resetting the same item
        if self.previous_item and self.current_item == self.previous_item:
            return

        # Update scrobbler
        self.scrobbler_stop()
        own = self.is_own_playback()
        external = self.get_external_playerstrings(own)
        self.scrobbler = PlayerScrobbler(trakt_api=self.trakt_api, total_time=self.getTotalTime(), playerstring=external.get('trakt'))
        self.mdb_scrobbler = MDbListScrobbler(mdblist_api=self.mdblist_scrobble_api, total_time=self.getTotalTime(), playerstring=external.get('mdblist'))
        self.simkl_scrobbler = SimklScrobbler(simkl_api=self.simkl_api, total_time=self.getTotalTime(), playerstring=external.get('simkl'))
        self.wetrakr_scrobbler = WeTrakrScrobbler(wetrakr_api=self.wetrakr_api, total_time=self.getTotalTime(), playerstring=external.get('wetrakr'))
        self.log_external_plan()
        self.log_scrobble_plan()
        self._rate('started', self, own)
        self._notice_started(own)

        # Clear properties and store the last cleared item
        self.previous_item = self.current_item
        self.clear_properties()

        # Extra info only for Movies and Episodes. Exit early and only update monitor art for other types. TODO: Maybe get extra PVR info?
        if self.dbtype not in ('movie', 'episode', ):
            self.update_artwork()
            return

        # Update artwork details
        self.set_iter_properties(self.player_item.get_artwork(), SETMAIN_ARTWORK)

        # Update our artwork manipulation cropped logo
        self.update_artwork()

        # Update ratings _details
        self.set_iter_properties(self.player_item.get_ratings(), SETPROP_RATINGS)

        # Update our properties
        self.set_properties(self.details)

        # Start Trakt trakt_scrobbling
        self.scrobbler_start()
