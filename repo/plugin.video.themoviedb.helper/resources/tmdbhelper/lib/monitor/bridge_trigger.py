"""When the Cross-Service Sync bridge runs, besides its fixed interval (setting cross_sync_interval, the slow safety net).

Setting cross_sync_dynamic (default off since 7.5.52) adds two triggers, checked every few seconds by the service's CronJobMonitor:

  - after a change made in Kodi: a mark (watched / unwatched, lists, playback ended) calls request_run() from its own
    script process (a window property); the bridge runs once the requests have been quiet for _DEBOUNCE seconds, so
    marking five episodes in a row gives one run.
  - when a service reports new activity: each service's cheap last-activities stamp is read fresh (never the cached copy
    the syncs use, which would hide the change) every few minutes and compared with the last stamp this trigger saw;
    a change made on the website or in an app starts a run. The first read after start only sets the baseline.

A run that leaves removals waiting for their second confirmation (see BridgeSync._removals) is followed by another run
after _FOLLOWUP_DELAY seconds, up to _MAX_FOLLOWUPS times, so an unwatch is carried over within minutes rather than at
the next interval. The confirmation itself still needs the removal to have been missing for _REMOVE_CONFIRM_SECONDS,
so two reads made seconds apart can never confirm each other.

Never while a video is playing, nor while Kodi is busy starting one (monitor/bridge_hold.py, at most MAX_DELAY); the request
stays and is served afterwards. Nothing is read from the services until then, so a change made meanwhile is not lost.
"""
import json
import time

REQUEST_PROP = 'TMDbHelper.BridgeSync.Requested'   # set by request_run(), read here; cleared when a run starts
_RUNNING_PROP = 'TMDbHelper.BridgeSync.Running'

_DEBOUNCE = 20            # seconds the requests must have been quiet
_MIN_GAP = 30             # seconds between two triggered runs
_POLL_SECONDS = {'trakt': 120, 'simkl': 120, 'mdblist': 300, 'wetrakr': 1800}   # MDBList and WeTrakr have the smallest daily request budgets
_FOLLOWUP_DELAY = 190     # a little after BridgeSync's _REMOVE_CONFIRM_SECONDS
_MAX_FOLLOWUPS = 3


def request_run():
    """Ask the service to run the bridge soon. Safe to call from any process; does nothing harmful when the setting is off."""
    try:
        from jurialmunkey.window import get_property
        get_property(REQUEST_PROP, set_property=str(time.time()))
    except Exception:
        pass


class BridgeTrigger:

    def __init__(self, trakt_api, monitor):
        self.trakt_api = trakt_api
        self.monitor = monitor
        self._stamps = {}          # {service: last stamp seen}; a service is in here once its baseline is set
        self._last_poll = {}       # {service: time of the last read}
        self._last_run = 0.0
        self._followup_at = 0.0
        self._followups = 0
        self._held_since = 0.0
        self._mdb = None
        self._simkl = None

    # ── Settings ──────────────────────────────────────────────────────────────

    def _enabled(self):
        from tmdbhelper.lib.monitor.bridge_sync import bridge_enabled
        return bridge_enabled(self.trakt_api, dynamic=True)     # cross-sync + 'run when something changes' on, at least two services take part

    # ── Fresh activity stamps (one cheap call each) ────────────────────────────

    def _fingerprint(self, service):
        """The service's latest-activity stamp(s) as a string, or None when it could not be read."""
        from tmdbhelper.lib.addon.plugin import get_current_setting as get_setting
        try:
            if service == 'trakt':
                from tmdbhelper.lib.monitor.bridge_sync import bridge_services
                if 'trakt' not in bridge_services(self.trakt_api):
                    return None            # switched off or not signed in: no request to Trakt (it would also open a login dialog)
                data = self.trakt_api.get_response_json('sync/last_activities')
                return str(data.get('all')) if data and data.get('all') else None
            if service == 'mdblist':
                if not get_setting('service_mdblist'):
                    return None
                if self._mdb is None:
                    from tmdbhelper.lib.api.mdblist.api import MDbList
                    self._mdb = MDbList()
                if not self._mdb.user_token.value:
                    return None
                path = self._mdb.get_request_url('sync', 'last_activities')
                response = self._mdb.get_api_request(path, headers=self._mdb.auth_headers)
                data = response.json() if response is not None else None
            elif service == 'simkl':
                if not get_setting('service_simkl'):
                    return None
                if self._simkl is None:
                    from tmdbhelper.lib.api.simkl.api import SimklAPI
                    self._simkl = SimklAPI()
                if not self._simkl.user_token.value:
                    return None
                url = f'{self._simkl.req_api_url}/sync/activities?client_id={self._simkl.client_id}'
                response = self._simkl.get_api_request(url, headers=self._simkl.auth_headers)
                data = response.json() if response is not None else None
            elif service == 'wetrakr':
                from tmdbhelper.lib.monitor.bridge_sync import bridge_services, wetrakr_stamp
                if 'wetrakr' not in bridge_services(self.trakt_api):
                    return None            # not a member: no request to WeTrakr
                from tmdbhelper.lib.api.wetrakr.api import WeTrakrAPI
                return wetrakr_stamp(WeTrakrAPI().get_json('/sync/last_activities'))     # watched marks only: playback and list changes do not start a run
            else:
                return None
            if not data or not isinstance(data, dict):
                return None
            data = {k: v for k, v in data.items() if k not in ('expiry', 'server_time')}   # server_time is the server's clock, different on every call
            return json.dumps(data, sort_keys=True)
        except Exception:
            return None

    def _poll(self, now):
        """True when a service's stamp changed since the last one this trigger saw."""
        changed = []
        for service, seconds in _POLL_SECONDS.items():
            if now - self._last_poll.get(service, 0) < seconds:
                continue
            self._last_poll[service] = now
            value = self._fingerprint(service)
            if value is None:
                continue                       # unreadable: no conclusion
            if service in self._stamps and self._stamps[service] != value:
                changed.append(service)
            self._stamps[service] = value      # the first read only sets the baseline
        return changed

    def _rebaseline(self, known=None):
        """After a run: take the services' stamps as they are now, so the run's own pushes do not start the next one."""
        now = time.time()
        for service in _POLL_SECONDS:
            value = (known or {}).get(service) or self._fingerprint(service)     # a stamp the run already read is not asked for again
            if value is not None:
                self._stamps[service] = value
            self._last_poll[service] = now

    # ── Loop step ─────────────────────────────────────────────────────────────

    def tick(self):
        try:
            self._tick()
        except Exception as exc:
            from tmdbhelper.lib.addon.logger import kodi_log
            kodi_log(f'BridgeTrigger error: {exc}', 2)

    def _tick(self):
        if not self._enabled():
            return
        from jurialmunkey.window import get_property
        if get_property(_RUNNING_PROP):
            return
        now = time.time()
        # Every gate comes before the services are polled: a poll stores the new stamp, so a change found and then not run was lost
        if now - self._last_run < _MIN_GAP:
            return
        from xbmc import Player
        if Player().isPlayingVideo():
            self._held_since = 0.0     # the longest wait counts one unbroken busy stretch, not one spread over an episode
            return
        from tmdbhelper.lib.monitor import bridge_hold
        if bridge_hold.hold_reason():
            self._held_since = self._held_since or now
            if now - self._held_since < bridge_hold.MAX_DELAY:
                return
        else:
            self._held_since = 0.0
        requested = float(get_property(REQUEST_PROP) or 0)
        reason = None
        if requested and now - requested >= _DEBOUNCE:
            reason = 'a change made in Kodi'
        elif self._followup_at and now >= self._followup_at:
            reason = 'removals waiting for their second check'
        else:
            changed = self._poll(now)
            if changed:
                reason = f'new activity on {", ".join(changed)}'
        if not reason:
            return
        self._held_since = 0.0
        self._run(reason, requested)

    def _run(self, reason, requested):
        from jurialmunkey.window import get_property
        from tmdbhelper.lib.addon.logger import kodi_log
        from tmdbhelper.lib.monitor.bridge_sync import make_bridge
        if requested and float(get_property(REQUEST_PROP) or 0) == requested:
            get_property(REQUEST_PROP, clear_property=True)     # a request made while the run is going starts another
        self._followup_at = 0.0
        kodi_log(f'BridgeTrigger: running the bridge - {reason}', 1)
        bridge = make_bridge(self.trakt_api)
        bridge.run(force=True)
        self._last_run = time.time()
        self._rebaseline({'wetrakr': getattr(bridge, 'wetrakr_last_stamp', None)})
        if bridge.has_pending_removals and self._followups < _MAX_FOLLOWUPS:
            self._followups += 1
            self._followup_at = time.time() + _FOLLOWUP_DELAY
        else:
            self._followups = 0
