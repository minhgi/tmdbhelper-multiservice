import re
import time
from tmdbhelper.lib.addon.plugin import get_mpaa_prefix, get_language, get_setting
from tmdbhelper.lib.addon.consts import CACHE_SHORT, CACHE_MEDIUM
from tmdbhelper.lib.api.request import RequestAPI
from tmdbhelper.lib.api.tmdb.mapping import ItemMapper
from tmdbhelper.lib.api.tmdb.content import TMDbMethods
from tmdbhelper.lib.api.api_keys.tmdb import API_KEY


API_URL = 'https://api.themoviedb.org/3' if not get_setting('use_alternate_api_url') else 'https://api.tmdb.org/3'


class TMDbAPI(RequestAPI):

    api_key = API_KEY
    api_url = API_URL
    append_to_response = ''
    artlang_fallback = False
    api_name = 'TMDbAPI'
    last_404 = 0.0  # time.monotonic() of the last "not found" TMDb answered: the shared request code returns nothing for it, as for every other failure

    def __init__(
            self,
            api_key=None,
            language=None,
            mpaa_prefix=None,
            page_length=1):
        api_key = api_key or self.api_key
        api_url = self.api_url
        api_name = self.api_name

        super(TMDbAPI, self).__init__(
            req_api_name=api_name,
            req_api_url=api_url,
            req_api_key=f'api_key={api_key}')
        self._language = language  # None = follow the add-on setting live (GitHub issue #9: a default read at import left the service building in the old language)
        self._mpaa_prefix = mpaa_prefix
        self.page_length = max(get_setting('pagemulti_tmdb', 'int'), page_length)
        TMDb.api_key = api_key

    def get_simple_api_request(self, *args, **kwargs):
        response = super().get_simple_api_request(*args, **kwargs)
        if getattr(response, 'status_code', None) == 404:
            self.last_404 = time.monotonic()
        return response

    @property
    def language(self):
        return self._language or get_language()

    @language.setter
    def language(self, value):
        self._language = value

    @property
    def mpaa_prefix(self):
        return get_mpaa_prefix() if self._mpaa_prefix is None else self._mpaa_prefix

    @mpaa_prefix.setter
    def mpaa_prefix(self, value):
        self._mpaa_prefix = value

    @property
    def req_strip(self):
        req_strip_add = [
            (self.append_to_response, ''),
            (self.req_language, f'{self.iso_language}{"_en" if self.artlang_fallback else ""}')
        ]
        try:
            return self._req_strip + req_strip_add
        except AttributeError:
            self._req_strip = [
                (self.req_api_url, self.req_api_name),
                (self.req_api_key, ''),
                ('is_xml=False', ''),
                ('is_xml=True', '')
            ]
            return self._req_strip + req_strip_add

    @req_strip.setter
    def req_strip(self, value):
        self._req_strip = value

    @property
    def req_language(self):
        return f'{self.iso_language}-{self.iso_country}'

    @property
    def iso_language(self):
        return self.language[:2]

    @property
    def iso_country(self):
        return self.language[-2:]

    @property
    def genres(self):
        return

    @property
    def mapper(self):
        key = (self.language, self.mpaa_prefix)
        try:
            if self._mapper_key == key:
                return self._mapper
        except AttributeError:
            pass
        self._mapper = ItemMapper(self.language, self.mpaa_prefix, self.genres)
        self._mapper_key = key  # a long-lived object (the service) must follow a language change
        return self._mapper

    @staticmethod
    def get_url_separator(separator=None):
        if separator == 'AND':
            return '%2C'
        elif separator == 'OR':
            return '%7C'
        elif not separator:
            return '%2C'
        else:
            return False

    @staticmethod
    def get_paginated_items(items, limit=None, page=1, total_pages=None):
        from jurialmunkey.parser import try_int
        if total_pages and try_int(page) < try_int(total_pages):
            items.append({'next_page': try_int(page) + 1})
            return items
        if limit is not None:
            from tmdbhelper.lib.items.pages import PaginatedItems
            paginated_items = PaginatedItems(items, page=page, limit=limit)
            return paginated_items.items + paginated_items.next_page
        return items

    @property
    def special_cache(self):
        try:
            return self._special_cache
        except AttributeError:
            self._special_cache = {}
            return self._special_cache

    def get_special_cache(self, filename):
        try:
            return self.special_cache[filename]
        except KeyError:
            from tmdbhelper.lib.files.bcache import BasicCache
            self.special_cache[filename] = BasicCache(filename=filename)
            return self.special_cache[filename]

    def configure_request_kwargs(self, kwargs):
        kwargs['language'] = self.req_language
        return kwargs

    def get_response_json(self, *args, postdata=None, headers=None, method=None, **kwargs):
        kwargs = self.configure_request_kwargs(kwargs)
        return self.get_api_request_json(self.get_request_url(*args, **kwargs), postdata=postdata, headers=headers, method=method)

    def get_request_sc(self, *args, **kwargs):
        """ Get API request using the short cache """
        kwargs = self.configure_request_kwargs(kwargs)
        kwargs['cache_days'] = CACHE_SHORT
        return self.get_request(*args, **kwargs)

    def get_request_lc(self, *args, **kwargs):
        """ Get API request using the long cache """
        kwargs = self.configure_request_kwargs(kwargs)
        kwargs['cache_days'] = CACHE_MEDIUM
        return self.get_request(*args, **kwargs)


# public lists that may be shown a little old while a new copy is fetched (never account lists, never what is on now or coming)
OLD_LIST_PATHS = re.compile(r'^(movie|tv)/(popular|top_rated)$|^trending/\w+/(day|week)$|^(movie|tv)/\d+/(recommendations|similar)$|^discover/\w+\?sort_by=(vote_count|revenue)\.desc$')
OLD_LIST_MAX = 2 * 86400  # past the list's own day


class TMDb(TMDbAPI, TMDbMethods):
    append_to_response = 'credits,images,release_dates,content_ratings,external_ids,movie_credits,tv_credits,keywords,reviews,videos,watch/providers'
    api_name = 'TMDb'

    show_old_lists = False  # set around one list build by the list that will refresh afterwards

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.old_requests = []  # this object's own: list pages answered with an old copy

    def get_list_page(self, path, **kwargs):
        if not self.show_old_lists or not OLD_LIST_PATHS.match(path):
            return self.get_request_sc(path, **kwargs)
        with self._cache.allow_old(OLD_LIST_MAX) as old:
            response = self.get_request_sc(path, **kwargs)
        if old['used']:
            self.old_requests.append((path, dict(kwargs)))
        return response

    def refresh_old_lists(self, limit=5):
        """ Fetch again what was shown old. A request that fails leaves the stored copy. """
        requests, self.old_requests = self.old_requests[:limit], []
        with self._cache.keep_on_failure():
            for path, kwargs in requests:
                self.get_request_sc(path, cache_refresh=True, **kwargs)
        return len(requests)

    @property
    def artlang_fallback(self):
        return True if get_setting('fanarttv_enfallback') else False  # live, not at import: the item cache name and the TMDb request both depend on it

    @property
    def genres(self):
        cache_name = f'GenreLookup.{self.language}'
        try:
            if self._genres_name == cache_name:
                return self._genres
        except AttributeError:
            pass
        self._genres = self.get_special_cache('TMDbGenres.db').use_cache(self.get_genres, cache_name=cache_name)
        self._genres_name = cache_name  # per language, like the cache entry itself
        return self._genres

    @property
    def iso_region(self):
        if not self.setting_ignore_regionreleasefilter:
            return self.iso_country

    @property
    def setting_ignore_regionreleasefilter(self):
        try:
            return self._setting_ignore_regionreleasefilter
        except AttributeError:
            self._setting_ignore_regionreleasefilter = get_setting('ignore_regionreleasefilter')
            return self._setting_ignore_regionreleasefilter

    @property
    def include_image_language(self):
        return f'{self.iso_language},null{",en" if self.artlang_fallback else ""}'

    @property
    def include_video_language(self):
        return f'{self.iso_language},null,en'

    def configure_request_kwargs(self, kwargs):
        kwargs['region'] = self.iso_region
        kwargs['language'] = self.req_language
        kwargs['include_image_language'] = self.include_image_language
        kwargs['include_video_language'] = self.include_video_language
        return kwargs
