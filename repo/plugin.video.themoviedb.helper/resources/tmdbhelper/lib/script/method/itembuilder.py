# Module: default
# Author: jurialmunkey
# License: GPL v.3 https://www.gnu.org/copyleft/gpl.html
from tmdbhelper.lib.script.method.decorators import is_in_kwargs, get_tmdb_id


def _tvdb_art_api():
    """ TheTVDB gap-fill for the manual refresh paths, so a refreshed item keeps the clearlogo/fanart TheTVDB supplied (None = setting off) """
    from tmdbhelper.lib.addon.plugin import get_setting
    if not get_setting('tvdb_artwork'):
        return
    from tmdbhelper.lib.api.tvdb.artwork import TVDbArtwork
    return TVDbArtwork()


@is_in_kwargs({'tmdb_type': True})
@get_tmdb_id
def manage_artwork(tmdb_id=None, tmdb_type=None, season=None, **kwargs):
    from tmdbhelper.lib.items.builder import ItemBuilder
    from tmdbhelper.lib.api.tmdb.season_layout import script_layout_season
    ItemBuilder(tvdb_art_api=_tvdb_art_api()).manage_artwork(
        tmdb_id=tmdb_id, tmdb_type=tmdb_type, season=season, layout_season=script_layout_season(tmdb_type, tmdb_id, season, kwargs))


@is_in_kwargs({'tmdb_type': True})
@get_tmdb_id
def select_artwork(tmdb_id=None, tmdb_type=None, season=None, **kwargs):
    from tmdbhelper.lib.items.builder import ItemBuilder
    from tmdbhelper.lib.api.tmdb.season_layout import script_layout_season
    ItemBuilder(tvdb_art_api=_tvdb_art_api()).select_artwork(
        tmdb_id=tmdb_id, tmdb_type=tmdb_type, season=season, layout_season=script_layout_season(tmdb_type, tmdb_id, season, kwargs))


@is_in_kwargs({'tmdb_type': True})
@get_tmdb_id
def refresh_details(tmdb_id=None, tmdb_type=None, season=None, episode=None, confirm=True, **kwargs):
    from xbmcgui import Dialog
    from tmdbhelper.lib.items.builder import ItemBuilder
    from tmdbhelper.lib.addon.dialog import BusyDialog
    from tmdbhelper.lib.addon.plugin import get_localized
    from tmdbhelper.lib.script.method.kodi_utils import container_refresh
    with BusyDialog():
        details = ItemBuilder(tvdb_art_api=_tvdb_art_api()).get_item(tmdb_type, tmdb_id, season, episode, cache_refresh=True) or {}
        details = details.get('listitem')
    if details and confirm:
        Dialog().ok('TMDbHelper', get_localized(32234).format(tmdb_type, tmdb_id))
        from tmdbhelper.lib.items.widget_cache import lists_scope, title_scope  # 7.5.182: only this title's saved lists and rows, not every one
        from tmdbhelper.lib.window.calendar_menu import mark_artwork_changed, calendar_open
        from tmdbhelper.lib.script.method.kodi_utils import reload_widgets
        mark_artwork_changed()  # an open calendar window redraws its page only when this mark (or a watch mark) moved
        scope = {'shows': () if tmdb_type in ('collection', 'person') else lists_scope([(tmdb_type, tmdb_id)]),
                 'titles': title_scope([(tmdb_type, tmdb_id)])}
        # a Container.Refresh would re-run the path under the modal calendar window (as in artselect)
        (reload_widgets if calendar_open() else container_refresh)(**scope)
    return details
