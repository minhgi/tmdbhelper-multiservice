""" Plain average of the site scores, out of 10 (monitor/common.py get_all_ratings). MDBList's own score is a mix already: left out. """

SCALES = {  # property: what a full score is on that site
    'imdb_rating': 10, 'tmdb_rating': 10, 'trakt_rating': 10, 'rottentomatoes_rating': 100, 'rottentomatoes_usermeter': 100,
    'metacritic_rating': 100, 'letterboxd_rating': 5, 'myanimelist_rating': 10, 'anilist_rating': 10,
    'mydramalist_rating': 10, 'viki_rating': 10, 'douban_rating': 10}
# A season or episode page also carries the show's scores: only these belong to the season or episode itself
OWN_SCALES = {'tmdb_rating': 10, 'trakt_rating': 10, 'episode_imdb_rating': 10}
MINIMUM = 2


def keep_episode_imdb(infoproperties):
    """ An episode shows its own IMDb score or none: MDBList answers for the whole show and may finish last """
    for key in ('imdb_rating', 'imdb_votes'):
        infoproperties.pop(key, None)
        if infoproperties.get(f'episode_{key}'):
            infoproperties[key] = infoproperties[f'episode_{key}']


def get_average_rating(infoproperties, season=None):
    """ '7.8', or None with fewer than two scores. season: the page's season number, None for a movie or show """
    scores = []
    for key, full in (SCALES if season in (None, '') else OWN_SCALES).items():
        try:
            score = float(infoproperties.get(key)) * 10 / full
        except (TypeError, ValueError):
            continue
        if 0 < score <= 10:  # unrated is stored as 0.0
            scores.append(score)
    if len(scores) < MINIMUM:
        return
    return f'{int(sum(scores) / len(scores) * 10 + 0.5 + 1e-9) / 10:.1f}'  # half up: 7.25 is 7.3
