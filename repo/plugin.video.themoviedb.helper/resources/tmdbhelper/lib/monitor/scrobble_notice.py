# -*- coding: utf-8 -*-
"""Scrobble notice: after each scrobble, which watch services took it. Identical in TMDb Helper (lib/monitor/scrobble_notice.py) and
Seren (lib/modules/scrobbleNotice.py). The add-ons report the answers; nothing here sends anything to a service."""
import threading
import time

import xbmcgui

NAMES = {'trakt': 'Trakt', 'mdblist': 'MDBList', 'simkl': 'Simkl', 'wetrakr': 'WeTrakr'}
FAIL_LIMIT = 3  # failure notices per Kodi session, counted across both add-ons
FAIL_COUNT = 'ScrobbleNotice.Failures'  # home window property: gone when Kodi restarts
REPEAT = 10  # seconds in which the same good news is not said again (a stream start can be posted twice)
RANK = {'ok': 0, 'queued': 1, 'failed': 2}
ALL_IN, WAIT = 1.5, 4.0  # seconds after the last answer: once every service in use has answered / while some have not


def message(results, used, words):
    """results {service: 'ok' | 'failed' | 'queued'}; used = services in use; words (all ok, ok to {0}, failed {0}, saved {0})"""
    names = {o: ', '.join(NAMES[s] for s in NAMES if results.get(s) == o) for o in RANK}
    if names['failed'] or names['queued']:
        return ' - '.join(w.format(n) for w, n in ((words[2], names['failed']), (words[3], names['queued'])) if n)
    if not names['ok']:
        return ''
    if len(used) > 1:
        return words[0]
    return words[1].format(names['ok'])


class Collector:
    """The answers to one scrobble come one service at a time: gather them and speak once."""

    def __init__(self, speak):
        self._speak = speak  # speak(context, results, used)
        self._lock = threading.Lock()
        self._results, self._context, self._used, self._timer = {}, None, set(), None

    def add(self, service, outcome, context, used):
        with self._lock:
            earlier = self._take() if self._results and context['title'] != self._context['title'] else None
            if RANK[outcome] >= RANK.get(self._results.get(service), 0):
                self._results[service] = outcome
            context.setdefault('used', set()).update(used, [service])  # a late second post must not count only itself
            if self._results:
                context['used'].update(self._used)
            self._context, self._used = context, context['used']
            if self._timer:
                self._timer.cancel()
            self._timer = threading.Timer(ALL_IN if self._used <= set(self._results) else WAIT, self.flush)
            self._timer.start()
        if earlier:
            self._speak(*earlier)

    def _take(self):
        if self._timer:
            self._timer.cancel()
        taken = (self._context, self._results, self._used)
        self._results, self._context, self._used, self._timer = {}, None, set(), None
        return taken

    def flush(self):
        with self._lock:
            taken = self._take() if self._results else None
        if taken:
            self._speak(*taken)


def repeated(context, text, results):
    """True when nothing new would be said: a retry of a failed post, or the same success again within a few seconds."""
    good = all(o == 'ok' for o in results.values())
    last, at = context.get('last', ('', 0))
    context['last'] = (text, time.time())
    return text == last and (not good or time.time() - at < REPEAT)


def over_limit(results):
    """Count a failure notice about to be shown; True once this Kodi session has had its share."""
    if 'failed' not in results.values():
        return False
    window = xbmcgui.Window(10000)
    shown = int(window.getProperty(FAIL_COUNT) or 0)
    if shown >= FAIL_LIMIT:
        return True
    window.setProperty(FAIL_COUNT, str(shown + 1))
    return False


def show(title, text, icon):
    xbmcgui.Dialog().notification(title, text, icon, 4000, False)  # no sound: it comes during playback
