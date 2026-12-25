import os
import re
import threading

from xbmc import getCondVisibility, Monitor
from xbmcgui import Dialog

from jurialmunkey.parser import try_int
from jurialmunkey.window import get_property
from jurialmunkey.tmdate import get_timestamp, set_timestamp
from jurialmunkey.plugin import KodiPlugin
from jurialmunkey.bcache import BasicCache

KODIPLUGIN = KodiPlugin('script.module.jurialmunkey')
get_localized = KODIPLUGIN.get_localized

CACHE_SHORT, CACHE_MEDIUM, CACHE_LONG, CACHE_EXTENDED = 1, 7, 14, 90

BEARER_TOKEN = re.compile(r"""(\bBearer\s+)[^\s'",;}\]&]+""", re.IGNORECASE)
TOKEN_FIELD = re.compile(
    r"""(\b(?:(?:access|refresh|request)_)?token["']?\s*[:=]\s*)"""
    r"""(?:"(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*'|(?:Bearer\s+)?[^\s&;,'"}\]]+)""",
    re.IGNORECASE,
)

# Fork addition (0.2.41.1): wider masking of api keys, secrets, passwords and cookies in request logs, on top of upstream's token masking above
REDACT_KEYS = ('authorization', 'api-key', 'api_key', 'apikey', 'token', 'secret', 'password', 'cookie', 'code')
REDACT_TEXT = r'(?i)((?:access_token|refresh_token|client_secret|device_code|password|api_key|apikey|client_key)["\']?\s*[=:]\s*["\']?)[^&"\'\s,}]+'


def redact_for_log(data):
    """ Copy of data that is safe to write to the log: request headers, post data and urls carry tokens, secrets and api keys,
    and a log is often uploaded for support """
    if isinstance(data, dict):
        return {k: '<redacted>' if any(i in f'{k}'.lower() for i in REDACT_KEYS) else redact_for_log(v) for k, v in data.items()}
    if isinstance(data, (list, tuple)):
        return type(data)(redact_for_log(i) for i in data)
    if isinstance(data, (str, bytes)):
        text = data.decode('utf-8', 'replace') if isinstance(data, bytes) else data
        return re.sub(REDACT_TEXT, r'\1<redacted>', text)
    return data


""" Lazyimports
from copy import copy
from json import dumps
import requests
"""


def translate_xml(request):
    """ MiniDOM alternative to ElementTree parsing of XML to dictionary """

    def dictify(r, root=True, parent_dict=None):
        if root:

            r = r.firstChild
            return {r.tagName: dictify(r, False)}

        if parent_dict is None:
            parent_dict = {}

        for c in r.childNodes:
            if c.nodeType == c.TEXT_NODE:
                parent_dict['_text'] = c.nodeValue
                continue

            child_list = parent_dict.setdefault(c.tagName, [])
            child_dict = {k: v for k, v in c.attributes.items()} if c.attributes else {}
            child_list.append(child_dict)

            if c.childNodes:
                dictify(c, False, child_dict)

        return parent_dict

    if not request:
        return

    from xml.dom.minidom import parseString
    from xml.parsers.expat import ExpatError
    try:
        return dictify(parseString(request.text))
    except ExpatError:
        return


_contexts = {}  # {(CA file, its time, its size): SSLContext with that file loaded}
_contexts_lock = threading.Lock()


def _get_context(ca_file):
    """ One verifying SSLContext per CA file: loading the file takes 7-10 ms and requests does it again for every connection """
    info = os.stat(ca_file)
    key = (ca_file, info.st_mtime, info.st_size)
    with _contexts_lock:
        if key not in _contexts:
            from urllib3.util.ssl_ import create_urllib3_context, ALPN_PROTOCOLS
            context = create_urllib3_context()  # what urllib3 makes per connection: CERT_REQUIRED, host name checked, TLS 1.2+
            context.load_verify_locations(ca_file)
            context.set_alpn_protocols(ALPN_PROTOCOLS)
            context.set_alpn_protocols = lambda protocols: None  # urllib3 repeats this per connection: not safe while another thread connects
            context.load_verify_locations = lambda *args, **kwargs: None  # trust is fixed once loaded, for the same reason
            _contexts[key] = context
        return _contexts[key]


def get_adapter(requests, **kwargs):
    """ HTTPAdapter that gives the plain case (verify against a CA file, no client certificate, no proxy) the shared context.
    requests decides everything first; any other case, or any failure here, stays exactly as requests left it. """

    class SharedContextAdapter(requests.adapters.HTTPAdapter):
        def cert_verify(self, conn, url, verify, cert):
            super().cert_verify(conn, url, verify, cert)
            try:
                if (
                        url.lower().startswith('https') and verify and not cert and conn.cert_reqs == 'CERT_REQUIRED'
                        and conn.ca_certs and not conn.ca_cert_dir and conn.proxy is None):
                    context = _get_context(conn.ca_certs)
                    if context.check_hostname:
                        conn.conn_kw['ssl_context'] = context  # first the context, then no file: never a moment without either
                        conn.ca_certs = None
                        return
            except Exception:
                pass
            kw = getattr(conn, 'conn_kw', {})  # take back only our own context, never one that requests put there
            if any(kw.get('ssl_context') is c for c in list(_contexts.values())):
                kw.pop('ssl_context', None)

    return SharedContextAdapter(**kwargs)


def json_loads(obj):
    from json import loads
    return loads(obj)


class MaxRetries():

    def __init__(self, connect=0, backoff_factor=0.1, expiry_timeout=120):
        self.expiry_timeout = expiry_timeout  # Discard previous exceptions after seconds
        self.backoff_factor = backoff_factor  # Backoff to wait for retry after x seconds
        self.connect = self.create_dict(connect)

    def create_dict(self, max_retries):
        return {'max_retries': max_retries, 'previous_exceptions': {}, 'expiry': 0}

    @staticmethod
    def _reset_exceptions(attr, req):
        attr['previous_exceptions'][req] = []

    def get_exceptions(self, key, req, reset=False):
        attr = getattr(self, key)

        previous_exceptions = attr['previous_exceptions'].get(req) or []
        self._reset_exceptions(attr, req) if reset else None  # Reset exception history for this request (useful when logging after retry failure and will want to reset retries after cooldown)

        return previous_exceptions

    def allow_retry(self, key, req, exc):
        attr = getattr(self, key)

        if not get_timestamp(attr['expiry']):
            attr['previous_exceptions'] = {}  # Havent had this exception type in a while so discard previous history

        attr['expiry'] = set_timestamp(self.expiry_timeout)
        attr['previous_exceptions'].setdefault(req, []).append(exc)

        if not attr['max_retries']:
            return False
        if len(attr['previous_exceptions'][req]) > attr['max_retries']:
            return False

        Monitor().waitForAbort(self.backoff_factor)
        return True


class RequestAPI(object):
    error_notification = None
    max_retries = MaxRetries(connect=1)
    _basiccache = BasicCache

    def __init__(self, req_api_url=None, req_api_key=None, req_api_name=None, timeout=None, error_notification=None):
        self.req_api_url = req_api_url or ''
        self.req_api_key = req_api_key or ''
        self.req_api_name = req_api_name or ''
        self.req_timeout_err_prop = f'TimeOutError.{self.req_api_name}'
        self.req_timeout_err = 0  # Only check last timeout on timeout since we only want to suppress when multiple
        self.req_connect_err_prop = f'ConnectionError.{self.req_api_name}'
        self.req_connect_err = get_property(self.req_connect_err_prop, is_type=float) or 0
        self.req_500_err_prop = f'500Error.{self.req_api_name}'
        self.req_500_err = get_property(self.req_500_err_prop)
        self.req_500_err = json_loads(self.req_500_err) if self.req_500_err else {}
        self.req_strip = [(self.req_api_url, self.req_api_name), (self.req_api_key, ''), ('is_xml=False', ''), ('is_xml=True', '')]
        self.headers = None
        self.timeout = timeout or 15
        self._cache = self._basiccache(filename=f'{req_api_name or "requests"}.db')
        self._error_notification = error_notification or self.error_notification
        self.translate_xml = translate_xml

    @property
    def requests(self):
        try:
            return self._requests
        except AttributeError:
            import requests
            self._requests = requests
            return self._requests

    @property
    def session(self):
        try:
            return self._session
        except AttributeError:
            self._session = self.requests.Session()
            self._session.mount(self.req_api_url, get_adapter(self.requests, pool_maxsize=100))
            return self._session

    @staticmethod
    def kodi_log(msg, level=0):
        from jurialmunkey.logger import Logger
        Logger('[script.module.jurialmunkey]\n').kodi_log(msg, level)

    @staticmethod
    def redact_log_tokens(message):
        message = TOKEN_FIELD.sub(r'\1[redacted]', message)
        return BEARER_TOKEN.sub(r'\1[redacted]', message)

    def stripped_kodi_log(self, msg, level=0):
        if isinstance(msg, str):
            msg = [msg]
        msg = [redact_for_log(self.redact_log_tokens(line)) for line in msg]
        for k, v in self.req_strip:
            msg = [i.replace(k, v) for i in msg]
        return self.kodi_log(msg, level)

    def do_error_notification(self, log_msg, note_head, note_body, notification=True):
        self.stripped_kodi_log(log_msg, 1)
        if not self._error_notification or not notification:
            return
        Dialog().notification(note_head, note_body)

    def get_api_request_json(self, request=None, postdata=None, headers=None, is_xml=False, method=None):
        request = self.get_api_request(request=request, postdata=postdata, headers=headers, method=method)
        if not request:
            return {}
        response = self.translate_xml(request) if is_xml else request.json()
        request.close()
        return response

    def nointernet_err(self, err, log_time=900):
        # Check Kodi internet status to confirm network is down
        if getCondVisibility("System.InternetState"):
            return

        # Get the last error timestamp
        err_prop = f'NoInternetError.{self.req_api_name}'
        last_err = get_property(err_prop, is_type=float) or 0

        # Only log error and notify user if it hasn't happened in last {log_time} seconds to avoid log/gui spam
        if not get_timestamp(last_err):
            self.do_error_notification(
                f'ConnectionError: {get_localized(13297)}\n{err}\nSuppressing retries.',
                get_localized(32002).format(self.req_api_name), get_localized(13297))

        # Update our last error timestamp and return it
        return get_property(err_prop, set_timestamp(log_time))

    def connection_error(self, err, wait_time=15, msg_affix='', check_status=False):
        self.req_connect_err = set_timestamp(wait_time)
        get_property(self.req_connect_err_prop, self.req_connect_err)

        if check_status and self.nointernet_err(err):
            return

        self.do_error_notification(
            f'ConnectionError: {msg_affix} {err}\nSuppressing retries for {wait_time} seconds',
            get_localized(32002).format(' '.join([self.req_api_name, msg_affix])),
            get_localized(32001).format(f'{wait_time}'),
            notification='ConnectionResetError' not in f'{err}')

    def fivehundred_error(self, request, wait_time=60):
        from json import dumps
        self.req_500_err[request] = set_timestamp(wait_time)
        get_property(self.req_500_err_prop, dumps(self.req_500_err))
        self.do_error_notification(
            f'ConnectionError: {dumps(self.req_500_err)}\nSuppressing retries for {wait_time} seconds',
            get_localized(32002).format(self.req_api_name),
            get_localized(32001).format(f'{wait_time}'))

    def timeout_error(self, err):
        """ Log timeout error
        If two timeouts occur in x3 the timeout limit then set connection error
        e.g. if timeout limit is 10s then two timeouts within 30s trigger connection error
        """
        self.stripped_kodi_log(f'ConnectionTimeOut: {err}', 1)
        self.req_timeout_err = self.req_timeout_err or get_property(self.req_timeout_err_prop, is_type=float) or 0
        if get_timestamp(self.req_timeout_err):
            self.connection_error(err, msg_affix='timeout')
        self.req_timeout_err = set_timestamp(self.timeout * 3)
        get_property(self.req_timeout_err_prop, self.req_timeout_err)

    def get_simple_api_request(self, request=None, postdata=None, headers=None, method=None):
        try:
            if method == 'delete':
                return self.session.delete(request, data=postdata, headers=headers, timeout=self.timeout)
            if method == 'put':
                return self.session.put(request, data=postdata, headers=headers, timeout=self.timeout)
            if method == 'json':
                return self.session.post(request, json=postdata, headers=headers, timeout=self.timeout)
            if method == 'json_delete':
                return self.session.delete(request, json=postdata, headers=headers, timeout=self.timeout)
            if postdata or method == 'post':  # If pass postdata assume we want to post
                return self.session.post(request, data=postdata, headers=headers, timeout=self.timeout)
            return self.session.get(request, headers=headers, timeout=self.timeout)
        except self.requests.exceptions.ConnectionError as errc:
            if self.max_retries.allow_retry('connect', request, errc):
                return self.get_simple_api_request(request=request, postdata=postdata, headers=headers, method=method)
            self.connection_error(self.max_retries.get_exceptions('connect', request, reset=True), check_status=True)
        except self.requests.exceptions.Timeout as errt:
            self.timeout_error(errt)
        except Exception as err:
            self.stripped_kodi_log(f'RequestError: {err}', 1)

    def get_api_request(self, request=None, postdata=None, headers=None, method=None):
        """
        Make the request to the API by passing a url request string
        """
        # Connection error in last minute for this api so don't keep trying
        if get_timestamp(self.req_connect_err):
            return
        if get_timestamp(self.req_500_err.get(request)):
            return

        # Get response
        response = self.get_simple_api_request(request, postdata, headers, method)
        if response is None or not response.status_code:
            return

        # Some error checking
        if not response.status_code == 200 and try_int(response.status_code) >= 400:  # Error Checking
            # 500 code is server error which usually indicates Trakt is down
            # In this case let's set a connection error and suppress retries for a minute
            if response.status_code == 500:
                self.fivehundred_error(request)
                return
            # 503 code is server error which usually indicates Trakt has database maintenance
            # In this case let's set a connection error and suppress retries for five minutes
            if response.status_code == 503:
                self.connection_error(503, wait_time=300)
                return
            # 429 is too many requests code so suppress retries for a minute
            if response.status_code == 429:
                self.connection_error(429)
                return
            # Don't write 400 Bad Request error to log
            # 401 == OAuth / API key required
            if response.status_code > 400:
                log_level = 2 if response.status_code == 404 else 1
                self.stripped_kodi_log([
                    f'HTTP Error Code: {response.status_code}',
                    f'\nRequest: {redact_for_log(request.replace(self.req_api_key, "")) if request else None}',
                    f'\nPostdata: {redact_for_log(postdata)}' if postdata else '',
                    f'\nHeaders: {redact_for_log(headers)}' if headers else '',
                    f'\nResponse: {response}' if response else ''], log_level)

                return
            return

        # Return our response
        return response

    def get_request_url(self, *args, **kwargs):
        """
        Creates a url request string:
        https://api.themoviedb.org/3/arg1/arg2?api_key=foo&kwparamkey=kwparamvalue
        """
        url = '/'.join((self.req_api_url, '/'.join(map(str, (i for i in args if i is not None)))))
        sep = '&' if '?' in url else '?'
        if self.req_api_key:
            url = sep.join((url, self.req_api_key))
            sep = '&'
        if not kwargs:
            return url
        kws = '&'.join((f'{k}={v}' for k, v in kwargs.items() if v is not None))
        return sep.join((url, kws)) if kws else url

    def get_request_sc(self, *args, **kwargs):
        """ Get API request using the short cache """
        kwargs['cache_days'] = CACHE_SHORT
        return self.get_request(*args, **kwargs)

    def get_request_lc(self, *args, **kwargs):
        """ Get API request using the long cache """
        kwargs['cache_days'] = CACHE_LONG
        return self.get_request(*args, **kwargs)

    def get_request(
            self, *args,
            cache_days=0, cache_name='', cache_only=False, cache_force=False, cache_fallback=False, cache_refresh=False,
            cache_combine_name=False, cache_strip=[], headers=None, postdata=None, is_xml=False,
            **kwargs):
        """ Get API request from cache (or online if no cached version) """
        cache_strip = self.req_strip + cache_strip
        request_url = self.get_request_url(*args, **kwargs)
        return self._cache.use_cache(
            self.get_api_request_json, request_url,
            headers=headers or self.headers,  # Optional override to default headers.
            postdata=postdata,  # Postdata if need to POST to a RESTful API.
            is_xml=is_xml,  # Response needs translating from XML to dict
            cache_refresh=cache_refresh,  # Ignore cached timestamps and retrieve new object.
            cache_days=cache_days,  # Number of days to cache retrieved object if not already in cache.
            cache_name=cache_name,  # Affix to standard cache name.
            cache_only=cache_only,  # Only retrieve object from cache.
            cache_force=cache_force,  # Force retrieved object to be saved in cache. Use int to specify cache_days for fallback object.
            cache_fallback=cache_fallback,  # Object to force cache if no object retrieved.
            cache_combine_name=cache_combine_name,  # Combine given cache_name with auto naming via args/kwargs
            cache_strip=cache_strip)  # Strip out api key and url from cache name
