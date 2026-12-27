# -*- coding: utf-8 -*-
"""Sends a rating picked in the popup: to the first signed-in service, then on to the others with the cross-sync mirrors (as the
"Add rating" menu items do, without their dialogs and list refreshes)."""
from xbmcgui import Dialog, Window

from tmdbhelper.lib.addon.logger import kodi_log
from tmdbhelper.lib.addon.plugin import get_localized, get_setting, ADDONPATH
from tmdbhelper.lib.monitor import rate_popup
from tmdbhelper.lib.script.sync import cross_sync

_NAMES = {'trakt': 'Trakt', 'mdblist': 'MDBList', 'wetrakr': 'WeTrakr', 'simkl': 'Simkl'}


def _args(item):
    return ('movie' if item['kind'] == 'movie' else 'tv'), item['tmdb_id'], item['season'], item['episode']


def _authorized(service):
    if service == 'trakt':
        return cross_sync._trakt_is_authorized(cross_sync._trakt_api())
    if service == 'mdblist':
        return cross_sync._mdb_is_authorized(cross_sync._mdb_api())
    if service == 'simkl':
        return cross_sync._simkl_is_authorized(cross_sync._simkl_api())
    from tmdbhelper.lib.api.wetrakr.api import WeTrakrAPI
    return bool(WeTrakrAPI().is_authorized)


def _menu_item(service, item):
    tmdb_type, tmdb_id, season, episode = _args(item)
    if service == 'trakt':
        from tmdbhelper.lib.script.sync.rating import ItemRating as cls
    elif service == 'mdblist':
        from tmdbhelper.lib.script.sync.mdblist_sync import ItemMDbListRating as cls
    elif service == 'simkl':
        from tmdbhelper.lib.script.sync.simkl_sync import ItemSimklRating as cls
    else:
        from tmdbhelper.lib.script.sync.wetrakr_sync import ItemWeTrakrRating as cls
    return cls(tmdb_type, tmdb_id, season, episode)


def services(kind, tmdb_id=None):
    """Switched on and signed in. Simkl takes movie ratings only."""
    found = []
    for service in _NAMES:
        try:
            if service == 'simkl' and kind != 'movie':
                continue
            if get_setting(f'service_{service}') and _authorized(service):
                found.append(service)
        except Exception as exc:
            kodi_log(f'RatePopup: {_NAMES[service]} not asked - {type(exc).__name__}', 1)
    return found


def _primary(item):
    for service in services(item['kind'], item['tmdb_id']):
        if service == 'simkl' and not _menu_item(service, item).get_self():
            continue  # Simkl only where its own menu offers a rating (a movie it lists as watched)
        return service


def rated(item):
    """{service: 1-10} from each signed-in service's saved copy, in services() order. A failed read is left out."""
    found = {}
    for service in services(item['kind'], item['tmdb_id']):
        try:
            menu = _menu_item(service, item)
            value = int(float((menu.trakt_sync_value if service == 'trakt' else menu.current_rating) or 0) + 0.5)
            if value >= 1:
                found[service] = min(value, 10)
        except Exception as exc:
            kodi_log(f'RatePopup: rating on {_NAMES[service]} not read - {type(exc).__name__}: {exc}', 1)
    return found


def notice(item, kind, service):
    """The Trakt add-on's rating notices, with the service that applies."""
    if kind == 'problem':
        from tmdbhelper.lib.addon import outbox
        if service and outbox.saved_recently(service):  # the request limit notice already said so
            return
    number = {'sent': 32875, 'problem': 32876, 'already': 32888, 'same': 32889}[kind]
    header = get_localized(number).format(_NAMES.get(service, 'TMDb Helper'))
    Dialog().notification(header, rate_popup.item_name(item), icon=f'{ADDONPATH}/icon.png', time=5000)


def _taken(data):
    """A sync endpoint answers success with the item listed under not_found when it did not take it."""
    try:
        return not any((data.get('not_found') or {}).values())
    except AttributeError:
        return False


def _post_trakt(item, rating):
    tmdb_type, tmdb_id, season, episode = _args(item)
    trakt = cross_sync._trakt_api()
    items, type_key = cross_sync._get_trakt_sync_item(trakt, tmdb_type, tmdb_id, season, episode)
    if not items or not type_key:
        return False
    for entry in items:
        entry['rating'] = rating
    response = cross_sync._trakt_post(trakt, 'ratings', postdata={type_key: items})
    if getattr(response, 'status_code', None) not in (200, 201) or not _taken(response.json()):
        return False
    trakt.trakt_syncdata.reset_lastactivities()
    from tmdbhelper.lib.api.trakt.methods.lists import mark_lists_changed
    mark_lists_changed()
    for mirror in (cross_sync.mirror_rating_to_mdblist, cross_sync.mirror_rating_to_simkl, cross_sync.mirror_rating_to_wetrakr):
        mirror(tmdb_type, tmdb_id, season, episode, rating)
    return True


def _post_mdblist(item, rating):
    tmdb_type, tmdb_id, season, episode = _args(item)
    mdb = cross_sync._mdb_api()
    payload = _menu_item('mdblist', item).build_rating_payload(rating)
    if not _taken(cross_sync._mdb_post(mdb, payload, 'sync', 'ratings')):
        return False
    cross_sync._update_mdb_rating_db(mdb, tmdb_type, tmdb_id, season, episode, rating)
    for mirror in (cross_sync.mirror_rating_to_trakt, cross_sync.mirror_rating_to_simkl, cross_sync.mirror_rating_to_wetrakr):
        mirror(tmdb_type, tmdb_id, season, episode, rating)
    return True


def _post_wetrakr(item, rating):
    tmdb_type, tmdb_id, season, episode = _args(item)
    from tmdbhelper.lib.api.wetrakr.api import WeTrakrAPI
    from tmdbhelper.lib.script.sync.wetrakr_sync import read_outcome
    api = WeTrakrAPI()
    body = cross_sync._wetrakr_rating_payload(tmdb_type, tmdb_id, season, episode, rating)
    if read_outcome(api.user_request('POST', '/sync/ratings', body=body))[0] == 'failed':
        return False
    api.wetrakr_syncdata.reset_lastactivities()
    cross_sync.mirror_rating_from_wetrakr(tmdb_type, tmdb_id, season, episode, rating)
    return True


def _post_simkl(item, rating):
    tmdb_type, tmdb_id, season, episode = _args(item)
    simkl = cross_sync._simkl_api()
    payload = _menu_item('simkl', item).build_rating_payload(rating)
    response = cross_sync._simkl_post(simkl, payload, 'sync', 'ratings')
    if response is None or cross_sync._simkl_not_found(response):
        return False
    cross_sync._update_simkl_rating_db(simkl, tmdb_type, tmdb_id, rating)
    for mirror in (cross_sync.mirror_rating_to_trakt, cross_sync.mirror_rating_to_mdblist, cross_sync.mirror_rating_to_wetrakr):
        mirror(tmdb_type, tmdb_id, season, episode, rating)
    return True


def send(item, rating):
    service = _primary(item)
    known = item.get('rated') or {}
    if service in known and all(v == rating for v in known.values()):
        kodi_log(f'RatePopup: {item["key"]} already has the rating {rating}', 1)
        notice(item, 'same', service)
        return
    if Window(10000).getProperty(rate_popup.DRYRUN):
        kodi_log(f'RatePopup: DRY RUN - {item["key"]} rating {rating} would go to {service}; signed in: '
                 f'{", ".join(services(item["kind"], item["tmdb_id"]))}', 1)
        done = True
    else:
        post = {'trakt': _post_trakt, 'mdblist': _post_mdblist, 'wetrakr': _post_wetrakr, 'simkl': _post_simkl}.get(service)
        done = bool(post and post(item, rating))
        kodi_log(f'RatePopup: {item["key"]} rating {rating} {"sent" if done else "NOT sent"} ({service})', 1)
    notice(item, 'sent' if done else 'problem', service)
