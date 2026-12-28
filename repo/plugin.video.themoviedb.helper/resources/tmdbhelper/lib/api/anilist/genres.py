"""Genre on the anime lists: what can be picked. Every pick is one AniList genre or tag, sent with the list's own query, so AniList
does the filtering and pages stay full. Two tags in one query would mean "has both", so no pick stands for two. The names are
AniList's genres plus the MyAnimeList, MDBList and Simkl groups AniList has a tag for. No adult titles (the queries send isAdult false).
"""

# key: (label, 'genres' or 'tags' in the query, AniList's name). The keys are never in listgenre.GENRES.
GENRES = {
    'anime-action': ('Action', 'genres', 'Action'),
    'anime-adventure': ('Adventure', 'genres', 'Adventure'),
    'anime-comedy': ('Comedy', 'genres', 'Comedy'),
    'anime-drama': ('Drama', 'genres', 'Drama'),
    'anime-ecchi': ('Ecchi', 'genres', 'Ecchi'),
    'anime-fantasy': ('Fantasy', 'genres', 'Fantasy'),
    'anime-horror': ('Horror', 'genres', 'Horror'),
    'anime-mahou-shoujo': ('Mahou Shoujo', 'genres', 'Mahou Shoujo'),
    'anime-mecha': ('Mecha', 'genres', 'Mecha'),
    'anime-music': ('Music', 'genres', 'Music'),
    'anime-mystery': ('Mystery', 'genres', 'Mystery'),
    'anime-psychological': ('Psychological', 'genres', 'Psychological'),
    'anime-romance': ('Romance', 'genres', 'Romance'),
    'anime-sci-fi': ('Sci-Fi', 'genres', 'Sci-Fi'),
    'anime-slice-of-life': ('Slice of Life', 'genres', 'Slice of Life'),
    'anime-sports': ('Sports', 'genres', 'Sports'),
    'anime-supernatural': ('Supernatural', 'genres', 'Supernatural'),
    'anime-thriller': ('Thriller', 'genres', 'Thriller'),
    'anime-shounen': ('Shounen', 'tags', 'Shounen'),
    'anime-shoujo': ('Shoujo', 'tags', 'Shoujo'),
    'anime-seinen': ('Seinen', 'tags', 'Seinen'),
    'anime-josei': ('Josei', 'tags', 'Josei'),
    'anime-kids': ('Kids', 'tags', 'Kids'),
    'anime-isekai': ('Isekai', 'tags', 'Isekai'),
    'anime-school': ('School', 'tags', 'School'),
    'anime-historical': ('Historical', 'tags', 'Historical'),
    'anime-military': ('Military', 'tags', 'Military'),
    'anime-martial-arts': ('Martial Arts', 'tags', 'Martial Arts'),
    'anime-samurai': ('Samurai', 'tags', 'Samurai'),
    'anime-space': ('Space', 'tags', 'Space'),
    'anime-super-power': ('Super Power', 'tags', 'Super Power'),
    'anime-magic': ('Magic', 'tags', 'Magic'),
    'anime-mythology': ('Mythology', 'tags', 'Mythology'),
    'anime-vampire': ('Vampire', 'tags', 'Vampire'),
    'anime-reincarnation': ('Reincarnation', 'tags', 'Reincarnation'),
    'anime-survival': ('Survival', 'tags', 'Survival'),
    'anime-detective': ('Detective', 'tags', 'Detective'),
    'anime-parody': ('Parody', 'tags', 'Parody'),
    'anime-iyashikei': ('Iyashikei', 'tags', 'Iyashikei'),
    'anime-yuri': ('Yuri', 'tags', 'Yuri'),
    'anime-gore': ('Gore', 'tags', 'Gore'),
    'anime-urban-fantasy': ('Urban Fantasy', 'tags', 'Urban Fantasy'),
    'anime-otaku-culture': ('Otaku Culture', 'tags', 'Otaku Culture'),
    'anime-crossdressing': ('Crossdressing', 'tags', 'Crossdressing'),
    'anime-delinquents': ('Delinquents', 'tags', 'Delinquents'),
    'anime-educational': ('Educational', 'tags', 'Educational'),
    'anime-villainess': ('Villainess', 'tags', 'Villainess'),
    'anime-love-triangle': ('Love Triangle', 'tags', 'Love Triangle'),
    'anime-gender-bending': ('Gender Bending', 'tags', 'Gender Bending'),
    'anime-idols': ('Idols', 'tags', 'Idol'),
    'anime-boys-love': ("Boys' Love", 'tags', "Boys' Love"),
    'anime-time-travel': ('Time Travel', 'tags', 'Time Manipulation'),
    'anime-harem': ('Harem', 'tags', 'Female Harem'),
    'anime-reverse-harem': ('Reverse Harem', 'tags', 'Male Harem'),
    'anime-gourmet': ('Gourmet', 'tags', 'Food'),
    'anime-video-game': ('Video Game', 'tags', 'Video Games'),
    'anime-workplace': ('Workplace', 'tags', 'Work'),
    'anime-medical': ('Medical', 'tags', 'Medicine'),
    'anime-anthropomorphic': ('Anthropomorphic', 'tags', 'Anthropomorphism'),
    'anime-adult-cast': ('Adult Cast', 'tags', 'Primarily Adult Cast'),
    'anime-high-stakes-game': ('High Stakes Game', 'tags', 'Death Game'),
    'anime-cute-girls-doing-cute-things': ('Cute Girls Doing Cute Things', 'tags', 'Cute Girls Doing Cute Things'),
}


URL = 'https://graphql.anilist.co'
QUERY = 'query($ids:[Int]){Page(perPage:50){media(id_in:$ids,type:ANIME){id genres tags{name rank}}}}'
MAX_REQUESTS = 5  # a build; AniList allows 30 a minute
TAG_RANK = 18


def _saved_ids():
    """{(tmdb_type, tmdb_id): AniList id} from the table the Anime lists save."""
    from tmdbhelper.lib.api.anilist.idmap import _read
    out = {}
    for anilist_id, entry in sorted(_read().items(), key=lambda i: (len(i[0]), i[0])):
        try:
            out.setdefault(('movie' if entry['t'] == 'movie' else 'tv', str(entry['id'])), int(anilist_id))
        except (KeyError, TypeError, ValueError):
            continue
    return out


def _anilist_ids(titles):
    """{(tmdb_type, tmdb_id): AniList id} for the titles that have one: the local Fribb index, then the saved table."""
    from tmdbhelper.lib.api.anilist.fribb import score_records
    from tmdbhelper.lib.api.anilist.scores import pick
    found, saved = {}, None
    for title in titles:
        best = pick(score_records(title[1]) or [], title[0])
        anilist_id = best[1] if best else None
        if not anilist_id:
            saved = _saved_ids() if saved is None else saved
            anilist_id = saved.get((title[0], str(title[1])))
        if anilist_id:
            found[title] = anilist_id
    return found


def of_titles(titles, failed=None):
    """{(tmdb_type, tmdb_id): the genre and tag names of GENRES it has}, asked of AniList by id, 50 a request. A title with no
    AniList id, or one not answered, is left out. failed: a list that gets True when a request failed."""
    from tmdbhelper.lib.addon.logger import kodi_log
    ids = _anilist_ids(titles)
    wanted = sorted(set(ids.values()))
    names = {v[2] for v in GENRES.values()}
    answered, sent = {}, 0
    for x in range(0, min(len(wanted), 50 * MAX_REQUESTS), 50):
        try:
            import requests
            response = requests.post(URL, timeout=8, headers={'User-Agent': 'TMDbHelper'}, json={'query': QUERY, 'variables': {'ids': wanted[x:x + 50]}})
            sent += 1
            if response.status_code != 200:
                kodi_log(f'Anime genre: AniList answered {response.status_code}', 1)
                failed is not None and failed.append(True)
                break
            media = response.json()['data']['Page']['media']
        except Exception as exc:
            kodi_log(f'Anime genre: AniList request failed: {type(exc).__name__}', 1)
            failed is not None and failed.append(True)
            break
        for item in media:
            have = set(item.get('genres') or []) | {t.get('name') for t in item.get('tags') or [] if (t.get('rank') or 0) >= TAG_RANK}
            answered[item.get('id')] = sorted(have & names)
    kodi_log(f'Anime genre: {len(titles)} titles, {len(titles) - len(ids)} without an AniList id, {sent} AniList requests', 1)
    return {title: answered[i] for title, i in ids.items() if i in answered}


def apply(variables, key):
    """The list's query with the pick added."""
    _, kind, name = GENRES[key]
    have = list(variables.get(kind) or [])
    return dict(variables, **{kind: have if name in have else have + [name]})
