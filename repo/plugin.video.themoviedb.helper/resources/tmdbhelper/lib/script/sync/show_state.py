"""Is a started show only partly watched?  Used by the "Mark as watched" gates of the Trakt and MDBList options menus.

A show with some watched episodes used to lose "Mark as watched" (its gate was "the show has a last-watched date"), so a partly watched
show could not be marked as watched again as a whole. It is hidden now only when the show is complete: watched episodes >= episodes aired.
Local data only, nothing is requested when a menu opens. A count that is not stored leaves the old rule in force (hidden once started).
"""
from tmdbhelper.lib.addon.logger import kodi_log


def trakt_aired_total(tmdb_id):
    """Episodes aired for a show, as Trakt's local sync data stores them (None when Trakt is off or the count is not stored).
    Read straight from the saved row: no sync is started, no request is made."""
    try:
        from tmdbhelper.lib.addon.plugin import get_setting
        if not get_setting('service_trakt'):
            return None
        from tmdbhelper.lib.api.trakt.sync.database import SyncDataBase
        values = SyncDataBase(filename='TraktSync_v2.db').get_values(item_id=f'tv.{int(tmdb_id)}', keys=('aired_episodes', ))
        return int(values[0]) if values and values[0] else None
    except Exception as exc:
        kodi_log(f'show_state: Trakt aired count not read: {exc}', 2)
        return None


def is_partly_watched(watched, total):
    """True when some, but not all, of the episodes are watched. watched / total: the stored counts (None = unknown -> False).
    The whole-show mark (9999) is more than any total, so it counts as complete."""
    try:
        watched, total = int(watched), int(total)
    except (TypeError, ValueError):
        return False
    return total > 0 and 0 < watched < total
