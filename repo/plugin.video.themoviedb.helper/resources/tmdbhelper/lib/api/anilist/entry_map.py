"""Simkl anime entries -> TMDb season / episode numbers (the reverse of episodes.entry_for_episode).

Simkl keeps every anime cour as its own entry with episodes numbered from 1. The Fribb index says which TMDb show and season an
entry belongs to and how many TMDb episodes come before it (`ep_offset`), so episode N of an entry is TMDb episode `offset + N`.
A Fribb offset is wrong about one time in seven (see episodes.py), so an entry that needs an offset, or that shares its TMDb season
with another entry, is only taken for episodes whose air date AniZip and TMDb agree on (the same check a played episode goes through).
An episode that cannot be confirmed is left out, never guessed: it is simply not bridged.

Two cases where the index is wrong are repaired here (the bridge only; the episode overlay in episodes.py is untouched), each only
for an episode whose AniZip and TMDb air dates agree: an entry the index puts in a season TMDb does not have (TMDb keeps the cours
in season 1: the entry starts after `TMDb's episode count - the entry's episode count` episodes of the last season TMDb has, and it
must be the only such entry of the show), and an entry whose offset runs past the end of its TMDb season (the offset becomes
`season's episode count - the entry's episode count`).
"""
from datetime import date

DATE_TOLERANCE = 3    # days between the TMDb and the AniZip air date of the same episode (as in episodes.py)
from tmdbhelper.lib.addon.logger import kodi_log


def _int(value):
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _airdates(tmdb_api, cache, tmdb_id, season):
    """{episode number: air date} of one TMDb season, or None when TMDb could not be asked (the episodes are then unconfirmed)."""
    key = (tmdb_id, season)
    if key not in cache:
        try:
            data = tmdb_api.get_request_sc('tv', tmdb_id, 'season', season) if tmdb_api else None
        except Exception as exc:
            kodi_log(f'Anime entry map: TMDb season {tmdb_id} S{season} failed - {type(exc).__name__}', 1)
            data = None
        cache[key] = {e.get('episode_number'): e.get('air_date') for e in (data or {}).get('episodes') or []} if data else None
    return cache[key]


def _season_counts(tmdb_api, cache, tmdb_id):
    """{season number: episode count (None when TMDb does not say)} of a TMDb show, or None when TMDb could not be asked."""
    key = (tmdb_id, 'counts')
    if key not in cache:
        try:
            data = tmdb_api.get_request_sc('tv', tmdb_id) if tmdb_api else None
        except Exception as exc:
            kodi_log(f'Anime entry map: TMDb show {tmdb_id} failed - {type(exc).__name__}', 1)
            data = None
        seasons = (data or {}).get('seasons') if isinstance(data, dict) else None
        cache[key] = {s.get('season_number'): s.get('episode_count') for s in seasons} if seasons else None
    return cache[key]


def _season_missing(tmdb_api, cache, tmdb_id, season):
    """True only when TMDb answered for the show and its season list does not hold `season` (the index says season 2 but TMDb keeps
    the cours merged in season 1): Trakt and MDBList would refuse every episode, and the bridge would send them again every cycle.
    A failed request never counts as 'missing'."""
    counts = _season_counts(tmdb_api, cache, tmdb_id)
    return counts is not None and season not in counts


def _entry_episodes(anilist_id):
    """AniZip's {number: dict} for an entry, or None when it could not be had right now."""
    try:
        from tmdbhelper.lib.api.anilist import episodes
        return episodes._entry_episodes(anilist_id)
    except Exception:
        return None


def _to_date(value):
    try:
        return date.fromisoformat(str(value)[:10])
    except ValueError:
        return None


MIN_DATES = 3     # air dates that must agree before an entry is placed by its dates alone


def _alternative(tmdb_id, anilist_id, season, offset, tmdb_api, cache):
    """Where the index's (season, offset) of an entry is wrong, the placement the episode counts imply:
    ('ok', (season, offset, AniZip episodes of the entry)), ('later', None) when AniZip could not be asked, else ('none', None).
    Never used without an air-date check per episode (_confirm)."""
    counts = _season_counts(tmdb_api, cache, tmdb_id)
    if not counts or season is None or season < 1:
        return 'none', None
    if season in counts:
        total = counts[season]
        if offset <= 0 or not total:
            return 'none', None
        target = season
    else:
        from tmdbhelper.lib.api.anilist import fribb
        if [a for a, s, _o in fribb.tv_entries(tmdb_id) if s is not None and s >= 1 and s not in counts] != [anilist_id]:
            return 'none', None                       # several entries in missing seasons: where each starts is not clear
        bases = [s for s in counts if s is not None and 1 <= s < season]
        total = counts[max(bases)] if bases else None
        if not total:
            return 'none', None
        target = max(bases)
    eps = _entry_episodes(anilist_id)
    if eps is None:
        return 'later', None
    if not eps:
        return 'none', None
    new = total - max(eps)
    if target == season:
        return ('none', None) if new < 0 or new == offset else ('ok', (target, new, eps))
    dates = _airdates(tmdb_api, cache, tmdb_id, target)
    if dates is None:
        return 'later', None
    if new >= 1 and any(_confirm(tmdb_api, cache, tmdb_id, target, new + n, n, eps) for n in eps):
        return 'ok', (target, new, eps)
    return _by_air_dates(tmdb_id, anilist_id, target, eps, dates, tmdb_api, cache)


def _by_air_dates(tmdb_id, anilist_id, target, eps, dates, tmdb_api, cache):
    """The entry does not end the season (Jujutsu Kaisen: it starts after 24 episodes, not 59 - 23): place it by its air dates. At least
    MIN_DATES episodes must agree, and it must not run into another entry the index places in that season."""
    start = _run_start(eps, dates) if dates else None
    if not start or sum(_confirm(tmdb_api, cache, tmdb_id, target, start + n, n, eps) for n in eps) < MIN_DATES:
        return 'none', None
    from tmdbhelper.lib.api.anilist import fribb
    for other, other_season, other_offset in fribb.tv_entries(tmdb_id):
        if other == anilist_id or other_season != target:
            continue
        other_offset = other_offset or 0
        if start <= other_offset < start + max(eps):
            return 'none', None
        if other_offset < start:
            before = _entry_episodes(other)
            if before is None:
                return 'later', None
            if before and other_offset + max(before) > start:
                return 'none', None
    return 'ok', (target, start, eps)


def _confirm(tmdb_api, cache, tmdb_id, season, tmdb_episode, number, eps):
    """True when TMDb's and AniZip's air dates of this episode both exist and agree."""
    dates = _airdates(tmdb_api, cache, tmdb_id, season)
    if not dates:
        return False
    tmdb_date, aired = _to_date(dates.get(tmdb_episode)) if dates.get(tmdb_episode) else None, _to_date((eps.get(number) or {}).get('airdate'))
    return bool(tmdb_date and aired and abs((aired - tmdb_date).days) <= DATE_TOLERANCE)


def map_entries(entries, tmdb_api=None, season_cache=None, coords=None):
    """entries: {AniList id: {'tmdb': Simkl's TMDb id or None, 'eps': {episode number in the entry: watched_at}}}.

    Returns ({'tmdb:season:episode': watched_at}, stats). Reads only: the Fribb index, the AniZip cache and (for entries that need a
    check) TMDb season lists. `stats` counts what was left out and why, for the log. When `coords` is a dict it is filled with
    {'tmdb:season:episode': (AniList id, number inside the entry)} for every key returned (what un-watches are checked against)."""
    from tmdbhelper.lib.api.anilist import episodes, fribb
    stats = {'entries': 0, 'mapped_entries': 0, 'episodes': 0, 'no_record': 0, 'not_tv': 0, 'tmdb_mismatch': 0,
             'checked_ok': 0, 'unconfirmed': 0, 'rejected': 0, 'no_season': 0}
    out = {}
    ids = {}
    for key in entries:
        anilist_id = _int(key)
        if anilist_id:
            ids[anilist_id] = entries[key]
    records = fribb.records(list(ids)) if ids else {}
    season_cache = {} if season_cache is None else season_cache
    for anilist_id, entry in sorted(ids.items()):
        eps = entry.get('eps') or {}
        stats['entries'] += 1
        stats['episodes'] += len(eps)
        rec = records.get(anilist_id)
        if not rec:
            stats['no_record'] += len(eps)
            continue
        if rec['kind'] != 'tv' or rec['season'] is None:
            stats['not_tv'] += len(eps)
            continue
        simkl_tmdb = _int(entry.get('tmdb'))
        if simkl_tmdb:
            if simkl_tmdb not in rec['ids']:
                stats['tmdb_mismatch'] += len(eps)     # Simkl and Fribb disagree which show this is: never guess
                kodi_log(f'Anime entry map: AniList {anilist_id}: Simkl TMDb {simkl_tmdb} is not Fribb\'s {rec["ids"]} - left out', 1)
                continue
            tmdb_id = simkl_tmdb
        elif len(rec['ids']) == 1:
            tmdb_id = rec['ids'][0]
        else:
            stats['tmdb_mismatch'] += len(eps)
            continue
        season, offset = int(rec['season']), int(rec['offset'] or 0)
        missing = _season_missing(tmdb_api, season_cache, tmdb_id, season)
        shared = sum(1 for _, s, _o in fribb.tv_entries(tmdb_id) if s == season) > 1
        check = offset > 0 or shared
        totals = _season_counts(tmdb_api, season_cache, tmdb_id) or {}
        fixed = None                                   # the repair for this entry, worked out at the first episode the index cannot place
        logged = False
        mapped_here = 0
        for number, stamp in eps.items():
            n = _int(number)
            if not n or n < 1:
                continue
            placed = None
            why = 'rejected'
            if not missing:
                tmdb_episode = offset + n
                if check and totals.get(season) and tmdb_episode > totals[season]:
                    pass                                 # TMDb has no such episode: the index offset cannot be right (a plain entry is trusted: TMDb's count can lag an airing show)
                elif check:
                    dates = _airdates(tmdb_api, season_cache, tmdb_id, season)
                    if dates is None:
                        stats['unconfirmed'] += 1
                        continue
                    found = episodes.entry_for_episode(tmdb_id, season, tmdb_episode, dates.get(tmdb_episode))
                    if found == (anilist_id, n):
                        stats['checked_ok'] += 1
                        placed = (season, tmdb_episode)
                    else:
                        why = 'rejected' if found or dates.get(tmdb_episode) else 'unconfirmed'
                else:
                    placed = (season, tmdb_episode)
            if placed is None:
                if fixed is None:
                    fixed = _alternative(tmdb_id, anilist_id, season, offset, tmdb_api, season_cache)
                if fixed[0] == 'ok':
                    alt_season, alt_offset, alt_eps = fixed[1]
                    alt_episode = alt_offset + n
                    key = f'{tmdb_id}:{alt_season}:{alt_episode}'
                    if (alt_episode <= (totals.get(alt_season) or alt_episode) and key not in out
                            and _confirm(tmdb_api, season_cache, tmdb_id, alt_season, alt_episode, n, alt_eps)):
                        stats['checked_ok'] += 1
                        placed = (alt_season, alt_episode)
                if placed is None:
                    if missing and fixed[0] == 'none':
                        stats['no_season'] += 1
                        if not logged:
                            logged = True
                            kodi_log(f'Anime entry map: AniList {anilist_id}: TMDb {tmdb_id} has no season {season} - left out', 1)
                    else:
                        stats['unconfirmed' if (fixed[0] == 'later' or missing) else why] += 1
                    continue
            out[f'{tmdb_id}:{placed[0]}:{placed[1]}'] = stamp or ''
            if coords is not None:
                coords[f'{tmdb_id}:{placed[0]}:{placed[1]}'] = (anilist_id, n)
            mapped_here += 1
        if mapped_here:
            stats['mapped_entries'] += 1
    return out, stats


def _forward_alternative(tmdb_id, season, episode, tmdb_api, cache):
    """('ok', (AniList id, number)) / ('later', None) / ('none', None) for a TMDb episode the index places nowhere, by the repairs above."""
    from tmdbhelper.lib.api.anilist import fribb
    later = False
    for anilist_id, entry_season, offset in sorted(fribb.tv_entries(tmdb_id), key=lambda e: e[0]):
        if entry_season is None:
            continue
        state, value = _alternative(tmdb_id, anilist_id, entry_season, offset or 0, tmdb_api, cache)
        if state == 'later':
            later = True
            continue
        if state != 'ok' or value[0] != season:
            continue
        target, new, eps = value
        number = episode - new
        if 1 <= number <= max(eps) and _confirm(tmdb_api, cache, tmdb_id, season, episode, number, eps):
            return 'ok', (anilist_id, number)
    return ('later' if later else 'none'), None


def forward_entry(tmdb_id, season, episode, tmdb_api=None, cache=None):
    """TMDb episode -> the Simkl anime entry it belongs to, for sending a watched mark to Simkl.

    ('ok', {'anilist': id, 'number': n, 'ids': {'anilist': id, 'mal': id}}), ('later', None) when AniZip or TMDb could not be asked
    right now, or ('none', None) when no entry fits. Every 'ok' is round-tripped through map_entries (the same mapping that reads Simkl
    back): what we send must read back as the very episode it came from, or Simkl would hold (entry, n) and the reverse direction would
    copy a DIFFERENT TMDb episode to Trakt."""
    from tmdbhelper.lib.api.anilist import episodes, fribb
    cache = {} if cache is None else cache
    dates = _airdates(tmdb_api, cache, tmdb_id, int(season))
    if dates is None:
        return 'later', None
    status, found = episodes.entry_status(tmdb_id, season, episode, dates.get(int(episode)))
    if status == 'none':
        status, found = _forward_alternative(tmdb_id, int(season), int(episode), tmdb_api, cache)
    unanswered = (any(s and s > int(season) for _a, s, _o in fribb.tv_entries(tmdb_id))
                  and _season_counts(tmdb_api, cache, tmdb_id) is None)
    if status == 'none' and unanswered:
        status = 'later'
    if status != 'ok':
        return status, None
    anilist_id, number = found
    back, _stats = map_entries({anilist_id: {'tmdb': tmdb_id, 'eps': {number: ''}}}, tmdb_api, cache)
    if f'{tmdb_id}:{int(season)}:{int(episode)}' not in back:
        return ('later' if unanswered else 'none'), None
    ids = {'anilist': anilist_id}
    mal_id = next((r.get('m') for r in fribb.score_records(tmdb_id) or [] if r.get('a') == anilist_id and r.get('m')), None)
    if mal_id:
        ids['mal'] = mal_id
    return 'ok', {'anilist': anilist_id, 'number': number, 'ids': ids}


MAX_LONG_ENTRIES = 6


def _run_start(eps, dates):
    """How many episodes of the TMDb season come before this entry: the one position where the entry's AniZip dates and TMDb's agree
    (at least 80 % of the dates that can be compared). None when there is none, or when two positions fit equally well."""
    fits = []
    for start in range(1, max(dates)):
        gaps = []
        for number, data in eps.items():
            aired, tmdb_date = _to_date(data.get('airdate')), _to_date(dates.get(start + number))
            if aired and tmdb_date:
                gaps.append(abs((aired - tmdb_date).days))
        good = [gap for gap in gaps if gap <= DATE_TOLERANCE]
        if good and len(good) * 5 >= len(gaps) * 4:
            fits.append((len(good), -sum(good), start))
    fits.sort(reverse=True)
    if not fits or (len(fits) > 1 and fits[0][:2] == fits[1][:2]):
        return None
    return fits[0][2]


def long_season_entry(tmdb_id, season, episode, tmdb_api=None, cache=None):
    """The entry of an episode of a show TMDb keeps as one long season while the index files a later entry under a season TMDb does not
    have (Jujutsu Kaisen S1E29 = episode 5 of the entry filed under season 2). For the player's Simkl reports only.

    ('ok', {'anilist': id, 'mal': id or None, 'number': n}), ('none', None) when this is no such show or the episode lies before those
    entries, ('unsure', None) when it is such a show but no single entry is confirmed, ('later', None) when TMDb or AniZip gave no answer."""
    from tmdbhelper.lib.api.anilist import episodes, fribb
    episodes._expire_state()   # a reused interpreter keeps the fetch limit for hours
    cache = {} if cache is None else cache
    season, episode = int(season), int(episode)
    later = sorted((s, a) for a, s, offset in fribb.tv_entries(tmdb_id) if s is not None and s > season and not offset)
    if not later:
        return 'none', None                       # offline answer for most titles: no request made
    counts = _season_counts(tmdb_api, cache, tmdb_id)
    if counts is None:
        return 'later', None
    missing = [a for s, a in later if s not in counts][:MAX_LONG_ENTRIES]
    if not missing or season != max((s for s in counts if s), default=0):
        return 'none', None
    dates = _airdates(tmdb_api, cache, tmdb_id, season)
    if not dates:
        return 'later', None
    state, starts, found = 'unsure', [], []
    for anilist_id in missing:
        eps = _entry_episodes(anilist_id)
        if eps is None:
            state = 'later'
            continue
        start = _run_start(eps, dates)
        if start is None:
            continue
        starts.append(start)
        number = episode - start
        if number in eps and _confirm(tmdb_api, cache, tmdb_id, season, episode, number, eps):
            found.append((anilist_id, number))
    if len(found) == 1:
        anilist_id, number = found[0]
        return 'ok', {'anilist': anilist_id, 'mal': next((r.get('m') for r in fribb.score_records(tmdb_id) or [] if r.get('a') == anilist_id and r.get('m')), None), 'number': number}
    if not found and len(starts) == len(missing) and episode <= min(starts):
        return 'none', None
    return state, None
