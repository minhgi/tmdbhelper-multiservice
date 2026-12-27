# -*- coding: utf-8 -*-
"""Rating popup after watching, TMDb Helper's half: which video is playing, how far it got, and what the popup shows.
Lives in the service (PlayerMonitor). The queue and the dialog are in rate_popup.py, the sending in script/sync/rate_send.py."""
from tmdbhelper.lib.addon.logger import kodi_log
from tmdbhelper.lib.addon.plugin import get_localized, get_setting, ADDONPATH
from tmdbhelper.lib.monitor import rate_popup


def log(text):
    kodi_log(text, 1)


class RateWatch:
    def __init__(self):
        from tmdbhelper.lib.script.sync import rate_send
        self.runner = rate_popup.RateRunner(self.ask, rate_send.rated, rate_send.send, log,
                                            lambda: get_setting('rate_rerate'), rate_send.notice)
        self.item = None

    def ask(self, item, subline, during):
        heading = get_localized(32874 if item['kind'] == 'movie' else 32881)
        line = '   '.join(p for p in (item['title'], subline) if p)
        current = next(iter(item.get('rated', {}).values()), 0)
        return rate_popup.show_dialog(ADDONPATH, 'default', heading, line, during, current, get_localized(32892))

    def started(self, monitor, own):
        if self.item:
            self.stopped(True)  # the next video is up without a stop event in between
        if not get_setting('rate_after_watching') or monitor.dbtype not in ('movie', 'episode'):
            return
        total = monitor.getTotalTime()
        if total < rate_popup.MIN_LENGTH:
            return
        identity = self.identity(monitor, own)
        kind = monitor.dbtype
        key = rate_popup.item_key(kind, identity.get('tmdb_id'), identity.get('season'), identity.get('episode'))
        if not key:
            return
        from tmdbhelper.lib.script.sync import rate_send
        if not rate_send.services(kind, identity.get('tmdb_id')):
            return
        rate_popup.add_claims([key, self.seren_key()])  # Seren stays silent: TMDb Helper asks about this one
        tag = monitor.getVideoInfoTag()
        show = tag.getTVShowTitle() if kind == 'episode' else ''
        self.item = {
            'key': key, 'kind': kind, 'tmdb_id': f'{identity["tmdb_id"]}',
            'season': int(identity['season']) if kind == 'episode' else None,
            'episode': int(identity['episode']) if kind == 'episode' else None,
            'title': show or tag.getTitle(), 'name': tag.getTitle(), 'year': tag.getYear(), 'total': total, 'position': 0, 'next': False}
        if kind == 'episode':
            number = f'{self.item["season"]}x{self.item["episode"]:02d}'
            self.item['subline'] = f'{number}  {tag.getTitle()}' if show else number
        log(f'RatePopup: watching {key}')

    @staticmethod
    def identity(monitor, own):
        if own:
            from tmdbhelper.lib.monitor.player import PlayerScrobbler
            marker = PlayerScrobbler.get_playerstring()
            return {k: marker.get(k) for k in ('tmdb_id', 'season', 'episode')}
        if monitor.is_kodi_library_item() and not monitor.get_external_origin():
            return {}  # a library video no add-on started (same rule as external scrobbling)
        return getattr(monitor, '_lists_identity', None) or monitor.get_external_identity()

    @staticmethod
    def seren_key():
        """Seren's own identity of the same play: a player may number an episode differently."""
        from json import loads
        import xbmcgui
        try:
            data = loads(xbmcgui.Window(10000).getProperty('seren.playback') or '{}')
            return rate_popup.item_key(data.get('mediatype'), data.get('tmdb_id'), data.get('season'), data.get('episode'))
        except (ValueError, TypeError, AttributeError):
            return ''

    def tick(self, monitor):
        if not self.item:
            return
        try:
            position = monitor.getTime()
        except RuntimeError:
            return
        self.item['position'] = position
        self.item['next'] = rate_popup.next_in_playlist()  # at the end Kodi may already have moved the playlist on

    def stopped(self, ended):
        item, self.item = self.item, None
        if not item:
            return
        percent = 100 * item['position'] / item['total'] if item['total'] else 0
        eligible = item if percent >= (get_setting('rate_after_minimum', 'int') or 80) else None
        if not eligible:
            log(f'RatePopup: {item["key"]} skipped: {percent:.0f}% watched')
        elif rate_popup.trakt_addon_asks(item['kind'], percent):
            eligible = None
            log(f'RatePopup: {item["key"]} skipped: the Trakt add-on asks')
        else:
            log(f'RatePopup: {item["key"]} queued ({percent:.0f}%, next queued {item["next"]})')
        self.runner.stopped(eligible, ended, item['next'], not get_setting('rate_hold_until_stop'))

    def discard(self):
        self.item = None

    def close(self):
        self.runner.close()
