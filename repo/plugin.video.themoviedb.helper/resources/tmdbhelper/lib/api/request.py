import threading
import jurialmunkey.reqapi
from jurialmunkey.window import get_property
from jurialmunkey.tmdate import set_timestamp
from tmdbhelper.lib.addon.plugin import get_setting
from tmdbhelper.lib.addon.logger import kodi_log
from tmdbhelper.lib.addon import api_limit, read_hold
from tmdbhelper.lib.files.bcache import BasicCache


class RequestAPI(jurialmunkey.reqapi.RequestAPI):
    error_notification = get_setting('connection_notifications')
    _basiccache = BasicCache

    # Trakt, MDBList and Simkl share a pause and one notice per service (addon/api_limit.py)
    limit_notice_apis = ('TraktAPI', 'MDbList.v2', 'Simkl')

    @staticmethod
    def kodi_log(msg, level=0):
        kodi_log(msg, level)

    def get_simple_api_request(self, request=None, postdata=None, headers=None, method=None):
        """ Every request to a watch service passes here, Trakt's writes (post_response) included, and only here is the raw reply seen.
        While a service's pause lasts nothing is sent: the caller gets the same HTTP 429 the service would answer. """
        wait = api_limit.holds(request)
        if wait:
            self._refusal.service = api_limit.service_for(request)
            self._refusal.wait = None
            self._refusal.status = 429
            return api_limit.paused_response(request, wait)
        response = super().get_simple_api_request(request=request, postdata=postdata, headers=headers, method=method)
        status = getattr(response, 'status_code', None)
        if status == 400 and 'RATE_LIMIT' in str(getattr(response, 'text', '')):
            status = 'locked'  # Simkl's 20 s one-scrobble-at-a-time lock: a double fire, not a failure
        self._refusal.status = status
        api_limit.observe(request, response)
        read_hold.observe(request, response, method=method, postdata=postdata)
        self._note_refusal(request, response)
        return response

    _refusal = threading.local()

    def _note_refusal(self, request, response):
        """ What the last HTTP 429 of this thread asked for, for connection_error (which only gets the status code). """
        self._refusal.wait = None
        self._refusal.service = None
        try:
            if response is not None and response.status_code == 429 and self.req_api_name in self.limit_notice_apis:
                service = api_limit.service_for(request)
                if service:
                    self._refusal.wait = api_limit.read_refusal(service, response.headers, response.text)[0]
                    self._refusal.service = service
        except Exception:
            self._refusal.wait = None
            self._refusal.service = None

    def get_api_request(self, request=None, postdata=None, headers=None, method=None):
        """ jurialmunkey's version answers None at once during its own 15 s hold after any 429, before get_simple_api_request is reached, and
        returns None for every refused write. A watched mark that got no answer while a request limit is in force is kept here (addon/outbox.py),
        which sees every write whichever way it failed. The caller still gets None.
        A read of an address whose last read failed is not sent either (addon/read_hold.py). """
        self._refusal.status = self._refusal.last_status = None
        if read_hold.holds(request, method=method, postdata=postdata):
            return
        response = super().get_api_request(request=request, postdata=postdata, headers=headers, method=method)
        status = getattr(self._refusal, 'status', None)
        if response is not None and postdata and self.req_api_name in self.limit_notice_apis and 200 <= getattr(response, 'status_code', 0) < 300:
            service = api_limit.service_for(request)
            if service:   # a newer change reached the service: an older saved one of the same thing must not follow it
                from tmdbhelper.lib.addon import outbox
                outbox.went_out(service, 'POST', request, postdata)
        if response is None and postdata and self.req_api_name in self.limit_notice_apis:
            service = api_limit.service_for(request)
            if service:
                from tmdbhelper.lib.addon import outbox
                with_token = getattr(self, '_with_token', None)    # MDBList signed in without a key: the account is the token's
                outbox.capture(service, 'POST', request, postdata, account=outbox.account_from_headers(
                    with_token(request, headers) if with_token else headers, request))
        self._refusal.last_status = status  # after the outbox work above, which may make requests of its own
        return response

    def last_status(self):
        """ HTTP status of this thread's last get_api_request, which answers None for every refusal (409 = already scrobbled) """
        return getattr(self._refusal, 'last_status', None)

    def connection_error(self, err, wait_time=15, msg_affix='', check_status=False):
        if err == 429 and self.req_api_name in self.limit_notice_apis:
            # No library pop-up on every refused request: api_limit shows one notice. A refusal that started a shared pause needs no
            # hold of the library's (that pause already holds every request, and a hold left over would delay the first request after
            # it ends by up to 15 s); a short refusal is held for as long as the service asked, 15 s when it did not say.
            service = getattr(self._refusal, 'service', None)
            if service and api_limit.blocked_until(service):
                return
            asked = getattr(self._refusal, 'wait', None)
            if asked is not None and 0 < asked < wait_time:
                wait_time = asked
            self.req_connect_err = set_timestamp(wait_time)
            get_property(self.req_connect_err_prop, self.req_connect_err)
            return
        return super().connection_error(err, wait_time=wait_time, msg_affix=msg_affix, check_status=check_status)

    def get_api_request_json(self, request=None, postdata=None, headers=None, is_xml=False, method=None):
        """ As the jurialmunkey version, but an empty body is "no data" rather than a JSONDecodeError.
        Trakt answers e.g. users/me/stats with HTTP 204 and an empty body under a JSON content-type. """
        request = self.get_api_request(request=request, postdata=postdata, headers=headers, method=method)
        if not request:
            return {}
        try:
            if not is_xml and not request.content:
                return {}
            return self.translate_xml(request) if is_xml else request.json()
        finally:
            request.close()
