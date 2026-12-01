"""A short pause on READING an address of a watch service after a read of it failed (7.5.76; per address since 7.5.78).

A failed read saves no activity stamp, so the data stays out of date and every list build asks again. The widget warmer builds
one list after another, so during an outage the same failing requests went out every few seconds. After a read gets no answer or
a server error, that address (the path, whatever its query) is not read again for HOLD_SECONDS; the caller gets None, as from any
failed read. Other addresses are not affected: one list that always fails must not stop the rest of the service being read.

Only reads are ever held. Writes, sign-in requests and callers of get_simple_api_request (the Trakt sign-in check, which takes
"no answer" to mean "refresh the token") are always sent. A write the service accepts ends all its pauses. HTTP 4xx never starts one
(404 / 400 concern one title, 401 starts a token refresh, 429 belongs to addon/api_limit.py).

Trakt's per-show progress is left alone (it neither starts a pause nor is held): a sync asks for it show by show and stores what
it got, so one failed show would take every show after it out of the watched counts and Next Up.
WeTrakr's /account/plan-usage is left alone too: it is the check that tells whether a request limit is over (api_limit.py).

A pause is a Home window property, so the service and every plugin call see the same one. Ending a service's pauses changes the
service's mark; a pause stored under an older mark no longer counts (window properties cannot be listed to clear them).
"""
import time
import uuid
from hashlib import sha1
from urllib.parse import urlsplit
from jurialmunkey.window import get_property
from tmdbhelper.lib.addon import api_limit
from tmdbhelper.lib.addon.logger import kodi_log

HOLD_SECONDS = 60
# TMDb Helper's request library already holds a URL for 60 s after its 500. WeTrakr's client has no such hold, so its 500 counts here.
LIBRARY_FAILURE = 501
# addresses that neither start a pause nor are held: shows/{id}/progress/watched (not users/hidden/progress_watched), WeTrakr's limit check
EXEMPT = ('/progress/watched', '/account/plan-usage')
WETRAKR_FAILURE = 500


_missed = {}    # reads of a service that failed or were not sent, counted in this interpreter (see misses)


def _address(url):
    """The path without host and query. TMDb Helper writes some paths with a double slash."""
    return '/'.join(part for part in urlsplit(url).path.split('/') if part)


def _property(service, url):
    return f'ReadHold.{service}.{sha1(_address(url).encode("utf-8")).hexdigest()[:16]}'


def _mark_property(service):
    return f'ReadHoldMark.{service}'


def is_read(service, method, postdata):
    if postdata:
        return False
    method = f'{method or "get"}'.lower()
    return method == 'get' or (method == 'post' and service == 'simkl')   # Simkl's list reads are POSTs without a body


def _service(url):
    service = api_limit.service_for(url)
    if not service or api_limit.is_sign_in(url) or url.split('?')[0].rstrip('/').endswith(EXEMPT):
        return None
    return service


def _held(service, url):
    try:
        until, mark = f'{get_property(_property(service, url)) or ""}'.split('|')
        until = float(until)
    except (TypeError, ValueError):
        return False
    if mark != f'{get_property(_mark_property(service)) or ""}':
        return False    # stored before this service's pauses were ended
    return 0 < until - time.time() <= HOLD_SECONDS      # further off: the clock moved


def _miss(service):
    _missed[service] = _missed.get(service, 0) + 1


def holds(url, method=None, postdata=None):
    """True when this request is a read that must not be sent now."""
    service = _service(url)
    if not service or not is_read(service, method, postdata) or not _held(service, url):
        return False
    _miss(service)
    return True


def misses(service):
    """A count that grows with every read of this service that failed or was not sent. A caller that would keep an empty
    result compares it before and after its own reads."""
    return _missed.get(service, 0)


def release(service):
    """End every pause of the service."""
    get_property(_mark_property(service), set_property=uuid.uuid4().hex)


def observe(url, response, method=None, postdata=None, failure=LIBRARY_FAILURE):
    """Look at what came back for a request that was sent (response None = no answer)."""
    service = _service(url)
    if not service:
        return
    status = getattr(response, 'status_code', None) if response is not None else None
    if not is_read(service, method, postdata):
        if status and 200 <= status < 300:
            release(service)
        return
    if status and status < 500:
        return
    _miss(service)
    if status and status < failure:
        return          # a 500 the request library holds itself
    already = _held(service, url)
    mark = f'{get_property(_mark_property(service)) or ""}'
    get_property(_property(service, url), set_property=f'{time.time() + HOLD_SECONDS}|{mark}')
    if not already:
        kodi_log(f'ReadHold: {api_limit.NAMES[service]} read failed ({status or "no answer"}): /{_address(url)} is not read again for {HOLD_SECONDS} s', 1)
