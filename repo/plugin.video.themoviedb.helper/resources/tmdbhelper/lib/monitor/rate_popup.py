# -*- coding: utf-8 -*-
"""Rating popup after watching: the queue, the "is Kodi quiet" test and the dialog.

Identical in TMDb Helper (lib/monitor/rate_popup.py) and Seren (lib/modules/ratePopup.py). Only the two add-on services use it: nothing
here runs in a player callback or in the path of the next play."""
import json
import threading
import time

import xbmc
import xbmcaddon
import xbmcgui

CLAIM = 'TMDbHelper.RatePopup.Claims'  # Home property: JSON [[key, time], ...]
DRYRUN = 'RatePopup.DryRun'  # Home property, tests only: a rating is logged, not sent
SETTLE, SETTLE_SKIP, SETTLE_NEXT = 4, 15, 60  # quiet seconds before asking: nothing queued / stopped with a next item / ran out with one
MAX_ITEMS, EXPIRE, MIN_LENGTH, SHOW_FOR = 5, 1800, 300, 15
NEXT_SETTLE, NEXT_WAIT = 3, 300  # "while the next one starts": seconds into the next video / how long it may take to appear
HOLDS = ('CrossSync.Hold.TMDbHelper.Start', 'CrossSync.Hold.Seren.Start')
BLOCKERS = ('busydialog', 'busydialognocancel', 'progressdialog', 'selectdialog', 'yesnodialog', 'okdialog', 'virtualkeyboard',
            'numericinput', 'contextmenu')
CLAIM_LIFE = 43200
WORDS = ('Weak Sauce :(', 'Terrible', 'Bad', 'Poor', 'Meh', 'Fair', 'Good', 'Great', 'Superb', 'Totally Ninja!')  # as the Trakt add-on


def item_key(kind, tmdb_id, season=None, episode=None):
    try:
        if not int(tmdb_id):
            return ''
        if kind == 'movie':
            return f'movie:{int(tmdb_id)}'
        if kind != 'episode' or not int(season) > 0 or not int(episode) > 0:
            return ''
        return f'episode:{int(tmdb_id)}:{int(season)}:{int(episode)}'
    except (TypeError, ValueError):
        return ''


class RateQueue:
    """The videos still to be asked about, in memory only. No Kodi calls: time and state are passed in."""

    def __init__(self):
        self.items = []  # oldest first
        self.lock = threading.Lock()
        self.wait = SETTLE
        self.quiet_since = None
        self.last_active = 0
        self.offer_until = 0  # a popup is owed to the next video
        self.playing_since = None
        self.parked = False  # nobody answered at the end: ask again only after another video

    def stopped(self, now, item, ended, next_queued, offer_next=False):
        """A video of real length stopped. item None = not to be asked about (too little watched, claimed, ...)."""
        with self.lock:
            if item:
                self.items = [i for i in self.items if i['key'] != item['key']] + [item]
                del self.items[:-MAX_ITEMS]
            self.wait = (SETTLE_NEXT if ended else SETTLE_SKIP) if next_queued else SETTLE
            self.quiet_since = self.last_active = now
            self.playing_since = None
            self.parked = False
            self.offer_until = now + NEXT_WAIT if self.items and next_queued and offer_next else 0

    def step(self, now, busy, watching=False):
        """busy: something is playing, starting or on screen. watching: a video of real length is playing with nothing in the way.
        Returns (mode, items newest first): ('next', ...) a copy, the items stay queued; ('end', ...) taken off the queue; ('', [])."""
        with self.lock:
            if not self.items:
                return '', []
            if busy:
                self.quiet_since, self.last_active = None, now
                if self.offer_until and watching and now <= self.offer_until:
                    if self.playing_since is None:
                        self.playing_since = now
                    elif now - self.playing_since >= NEXT_SETTLE:
                        self.offer_until, self.playing_since = 0, None
                        return 'next', self.items[::-1]
                else:
                    self.playing_since = None
                return '', []
            if now - self.last_active > EXPIRE:
                self.items = []
                return '', []
            if self.quiet_since is None:
                self.quiet_since = now
            if self.parked or now - self.quiet_since < self.wait:
                return '', []
            out, self.items, self.offer_until = self.items[::-1], [], 0
            return 'end', out

    def remove(self, item):
        with self.lock:
            self.items = [i for i in self.items if i['key'] != item['key']]

    def put_back(self, items, now, park=False):
        """items newest first, as step() gave them"""
        with self.lock:
            keys = {i['key'] for i in self.items}
            self.items = [i for i in items[::-1] if i['key'] not in keys] + self.items
            del self.items[:-MAX_ITEMS]
            self.last_active = now
            self.parked = park

    def __len__(self):
        return len(self.items)


_last_stop = 0  # when the last video stopped, for this add-on's popup


def start_held():
    """TMDb Helper or Seren says it is searching for or starting a video ("<expiry>|<time it was set>"). A hold set before the last
    video stopped belongs to that video (a short one keeps its hold for 3 minutes) and is ignored."""
    home, now = xbmcgui.Window(10000), time.time()
    for name in HOLDS:
        try:
            expiry, held_at = (float(v) for v in home.getProperty(name).split('|')[:2])
        except ValueError:
            continue
        if now < expiry <= now + 900 and held_at > _last_stop:
            return True
    return False


def blocked():
    return start_held() or any(xbmc.getCondVisibility(f'Window.IsActive({w})') for w in BLOCKERS)


def kodi_busy():
    return xbmc.Player().isPlaying() or blocked() or xbmc.getCondVisibility('System.ScreenSaverActive')


def watching():
    """A video of real length is up (not a dummy or a trailer) and nothing is in the way."""
    try:
        player = xbmc.Player()
        return player.isPlayingVideo() and player.getTotalTime() >= MIN_LENGTH and not blocked()
    except RuntimeError:
        return False


def next_in_playlist():
    playlist = xbmc.PlayList(xbmc.PLAYLIST_VIDEO)
    return 0 <= playlist.getposition() < playlist.size() - 1


def _claims():
    try:
        now = time.time()
        return [c for c in json.loads(xbmcgui.Window(10000).getProperty(CLAIM) or '[]') if now - c[1] < CLAIM_LIFE]
    except (ValueError, TypeError, IndexError):
        return []


def add_claims(keys):
    keys = [k for k in keys if k]
    claims = [c for c in _claims() if c[0] not in keys] + [[k, time.time()] for k in keys]
    xbmcgui.Window(10000).setProperty(CLAIM, json.dumps(claims[-20:]))


def is_claimed(key):
    return any(c[0] == key for c in _claims())


def trakt_addon_asks(kind, percent):
    """True when the Trakt add-on's own rating popup will ask about this one."""
    try:
        addon = xbmcaddon.Addon('script.trakt')
        if addon.getSetting('rate_movie' if kind == 'movie' else 'rate_episode') != 'true':
            return False
        return percent >= float(addon.getSetting('rate_min_view_time') or 75)
    except Exception:  # not installed or disabled
        return False


class RateDialog(xbmcgui.WindowXMLDialog):
    """self.result: 1-10, 'back', 'timeout' or 'interrupted'"""

    def onInit(self):
        try:
            self.getControl(3001).setLabel(self.heading)
            self.getControl(3002).setLabel(self.subline)
            self.opened = self.last_key = time.time()
            self.getControl(3004).setImage(xbmcaddon.Addon().getAddonInfo('icon'))
            self.onFocus(3107)
            threading.Thread(target=self._timer, daemon=True).start()
        except Exception as exc:  # Kodi swallows what a window callback raises: close, or the dialog stays up
            xbmc.log(f'RatePopup: dialog failed - {type(exc).__name__}: {exc}', xbmc.LOGERROR)
            self._finish('back')

    def _timer(self):
        monitor = xbmc.Monitor()
        while not self.done.is_set():
            if monitor.waitForAbort(0.2):
                return self._finish('interrupted')
            if self.during:  # shown over the next video: it goes when that video does
                gone = not xbmc.Player().isPlaying()
            else:  # nothing may be playing or starting under it
                gone = xbmc.Player().isPlaying() or start_held()
            if gone:
                return self._finish('interrupted')
            if time.time() - self.last_key >= SHOW_FOR:
                return self._finish('timeout')

    def _finish(self, result):
        if self.done.is_set():
            return
        self.result = result
        self.done.set()
        self.close()

    def onAction(self, action):
        if action.getId() in (10, 92):  # Esc, Back / Backspace
            return self._finish('back')
        if action.getId() == 13:  # Stop only closes it: not answered
            return self._finish('timeout')
        self.last_key = time.time()

    def onFocus(self, control_id):
        if 3101 <= control_id <= 3110:
            self.getControl(3003).setLabel(f'{control_id - 3100} - {WORDS[control_id - 3101]}')

    def onClick(self, control_id):
        if 3101 <= control_id <= 3110 and time.time() - self.opened >= 1:  # a stray OK as it opens must not rate
            self._finish(control_id - 3100)


def show_dialog(addon_path, skin_folder, heading, subline, during):
    dialog = RateDialog('script-ratepopup.xml', addon_path, skin_folder, '1080i')
    dialog.heading, dialog.subline, dialog.during = heading, subline, during
    dialog.result, dialog.done = 'back', threading.Event()
    try:
        dialog.doModal()
        return dialog.result
    finally:
        dialog.done.set()
        del dialog


class RateRunner:
    """One thread while anything is queued. The add-on gives: ask(item, subline, during) -> result, is_rated(item), send(item, rating),
    log(text)."""

    def __init__(self, ask, is_rated, send, log):
        self.queue = RateQueue()
        self.ask, self.is_rated, self.send, self.log = ask, is_rated, send, log
        self.lock = threading.Lock()
        self.thread = None
        self.closed = False

    def stopped(self, item, ended, next_queued, offer_next):
        global _last_stop
        _last_stop = time.time()
        self.queue.stopped(time.time(), item, ended, next_queued, offer_next)
        with self.lock:
            if len(self.queue) and not self.thread and not self.closed:
                self.thread = threading.Thread(target=self._run, daemon=True)
                self.thread.start()

    def close(self):
        self.closed = True

    def _run(self):
        monitor = xbmc.Monitor()
        while not self.closed and not monitor.waitForAbort(0.5):
            try:
                busy = kodi_busy()
                mode, items = self.queue.step(time.time(), busy, busy and watching())
                if items:
                    self._ask_all(mode == 'next', items)
            except Exception as exc:
                self.log(f'RatePopup: {type(exc).__name__}: {exc}')
            with self.lock:
                if not len(self.queue):
                    self.thread = None
                    return

    def _ask_all(self, during, items):
        for n, item in enumerate(items):
            if self.closed:
                return
            try:
                if self.is_rated(item):
                    self.log(f'RatePopup: {item["key"]} skipped: already rated')
                    self.queue.remove(item)
                    continue
                if (not watching()) if during else kodi_busy():  # the check above may have used the network
                    if not during:
                        self.queue.put_back(items[n:], time.time())
                    return
                count = f'{n + 1} / {len(items)}' if len(items) > 1 else ''
                subline = '   '.join(p for p in (item.get('subline'), count) if p)
                self.log(f'RatePopup: asked about {item["key"]}' + (' while the next video plays' if during else ''))
                result = self.ask(item, subline, during)
                if isinstance(result, int):
                    self.queue.remove(item)
                    threading.Thread(target=self._send, args=(item, result), daemon=True).start()
                elif result == 'back':  # Back / Backspace: never asked about this one again
                    self.queue.remove(item)
                    self.log(f'RatePopup: {item["key"]} dismissed')
                    if during:  # no second popup over the video; the others stay queued
                        return
                else:  # not answered
                    self.log(f'RatePopup: {item["key"]} {result}')
                    if not during:  # kept: asked again after the next video (or once it stops interrupting)
                        self.queue.put_back(items[n:], time.time(), park=result == 'timeout')
                    return
            except Exception as exc:
                self.queue.remove(item)
                self.log(f'RatePopup: {item["key"]} {type(exc).__name__}: {exc}')

    def _send(self, item, rating):
        try:
            self.send(item, rating)
        except Exception as exc:
            self.log(f'RatePopup: {item["key"]} rating {rating} not sent - {type(exc).__name__}: {exc}')
