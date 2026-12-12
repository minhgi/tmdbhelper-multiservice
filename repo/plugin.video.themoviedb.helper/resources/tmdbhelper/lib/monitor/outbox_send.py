"""Sends the watched marks saved while MDBList, Simkl or WeTrakr was paused (addon/outbox.py). Called from the cron loop, after the
request-limit check, so a restored service gets its saved changes before the next bridge run or list sync."""
from tmdbhelper.lib.addon import api_limit, outbox
from tmdbhelper.lib.addon.logger import kodi_log
from tmdbhelper.lib.addon.plugin import get_current_setting as get_setting


class OutboxSender:
    def __init__(self):
        self._api = {}
        self._activities = {}     # service -> its last_activities as read before the first send of this run (None = could not be read)
        self._lists = {}          # service -> its own lists (GET lists/user) as read before the first send of this run
        self._buckets = {}        # a Simkl library bucket (every status) -> its rows, read once per run

    def _client(self, service):
        """The add-on's own client of the service, or None when the service is off or nobody is signed in to it."""
        if service in self._api:
            return self._api[service]
        client = None
        try:
            if service == 'mdblist' and get_setting('service_mdblist'):
                from tmdbhelper.lib.api.mdblist.api import MDbList
                client = MDbList()
                client = client if client.user_token.value else None
            elif service == 'simkl' and get_setting('service_simkl'):
                from tmdbhelper.lib.api.simkl.api import SimklAPI
                client = SimklAPI()
                client = client if client.user_token.value else None
            elif service == 'wetrakr':
                from tmdbhelper.lib.api.wetrakr.api import WeTrakrAPI
                client = WeTrakrAPI()
                client = client if client.is_authorized else None
        except Exception as exc:
            kodi_log(f'Outbox: {service} client not made - {type(exc).__name__}', 1)
        self._api[service] = client
        return client

    def _url(self, service, client, rating=False):
        if service == 'mdblist':
            return client.get_request_url('sync', 'ratings' if rating else 'watched')
        if service == 'simkl':
            return f'{client.req_api_url}/sync/{"ratings" if rating else "history"}?client_id={client.client_id}'
        return 'https://api.wetrakr.com/sync/ratings' if rating else 'https://api.wetrakr.com/sync/tracking'

    def account(self, service, lookup=True):
        """Who is signed in. lookup=False asks nobody (a remembered MDBList id or nothing): used while a list is built."""
        client = self._client(service)
        if client is None:
            return ''
        if service == 'wetrakr':
            token = client._usable_token()
            return outbox.account_from_headers({'Authorization': f'Bearer {token}'} if token else {}, 'https://api.wetrakr.com/')
        return outbox.account_from_headers(client.auth_headers, self._url(service, client), lookup=lookup)

    def reset_local(self, service):
        """Saved marks were dropped without being sent: the next read of the service rebuilds the local copy (outbox.send_due calls this)."""
        from tmdbhelper.lib.addon import outbox_overlay
        outbox_overlay.reset_local(service)

    def _check_list(self, service, client, entry):
        """Simkl / WeTrakr: look the title up before a saved Plan to Watch add is sent (the add would move it). None = send it."""
        if service == 'wetrakr':
            verdict = outbox.wetrakr_list_check(client.get_list, entry)
        else:
            url = f'{client.req_api_url}/sync/watched?client_id={client.client_id}'
            response = client.get_api_request(url, postdata=outbox.simkl_check_payload(entry), method='json', headers=client.auth_headers)
            try:
                reply = response.json() if response is not None else None
            except Exception:
                reply = None
            verdict = outbox.simkl_list_check(reply, entry)
        if verdict == 'failed' and api_limit.blocked_until(service):
            return 'refused'
        return verdict

    def _read_activities(self, service, client):
        """The service's last_activities (MDBList: an address that is not counted against the daily limit; WeTrakr: one counted read), or None."""
        try:
            if service == 'wetrakr':
                data = client.get_json('/sync/last_activities')
                return data if isinstance(data, dict) else None
            if service == 'simkl':      # the stamps of a saved resume point (a title's own pause cannot be asked for without a list read)
                response = client.get_api_request(f'{client.req_api_url}/sync/activities?client_id={client.client_id}', headers=client.auth_headers)
                return response.json() if response is not None else None
            response = client.get_api_request(client.get_request_url('sync', 'last_activities'), headers=client.auth_headers)
            return response.json() if response is not None else None
        except Exception as exc:
            kodi_log(f'Outbox: {service} last_activities not read - {type(exc).__name__}', 1)
            return None

    def _post_json(self, service, client, parts, payload, label):
        """(result, data): result is None when the service answered with something that can be read (data), else 'refused' or 'failed'."""
        if service == 'mdblist':
            url = client.get_request_url(*parts)
        else:
            url = f'{client.req_api_url}/{"/".join(parts)}?client_id={client.client_id}'
        response = client.get_api_request(url, postdata=payload, method='json', headers=client.auth_headers)
        if response is None:
            return ('refused' if api_limit.blocked_until(service) else 'failed'), None
        try:
            data = response.json()
        except Exception:
            data = {}
        return None, data

    def _wetrakr_post(self, client, path, payload, label):
        """A WeTrakr write as a sender result: 'ok', 'already', 'refused' or 'failed' (200 answers carry refusals in `errored`)."""
        from tmdbhelper.lib.script.sync.wetrakr_sync import read_outcome
        response = client.user_request('POST', path, body=payload)
        if response is not None and response.status_code == 429:
            return 'refused'
        if response is None:
            return 'refused' if api_limit.blocked_until('wetrakr') else 'failed'
        status, detail = read_outcome(response)
        kodi_log(f'Outbox: {label}: {status} {detail}', 1)
        return {'ok': 'ok', 'already': 'already'}.get(status, 'failed')

    def _simkl_lookup(self, client, entry):
        """POST sync/watched (a lookup that changes nothing) for a saved Simkl movie / episode / anime episode (outbox.simkl_lookup: the ids and numbers
        that were saved): the parsed reply, or None; 'refused' when a limit answered."""
        body, params = outbox.simkl_lookup(entry)
        url = f'{client.req_api_url}/sync/watched?client_id={client.client_id}' + ''.join(f'&{k}={v}' for k, v in params.items())
        response = client.get_api_request(url, postdata=body, method='json', headers=client.auth_headers)
        if response is None:
            return 'refused' if api_limit.blocked_until('simkl') else None
        try:
            return response.json()
        except Exception:
            return None

    def _send_unwatch(self, service, client, entry):
        """A saved unwatched mark. The stamps were read before the first send of the run, so that what this run itself sends cannot make a later
        one look changed."""
        label = f'{service} {entry.get("key")}'
        if service == 'simkl':
            reply = self._simkl_lookup(client, entry)
            if reply == 'refused':
                return 'refused'
            verdict = outbox.simkl_unwatch_check(reply, entry)
            if verdict is None and outbox.stamp_kind(service, entry):       # a whole show: also no list / rating change on Simkl since
                verdict = outbox.stamp_check(service, self._activities.get(service), entry)
        else:
            verdict = outbox.stamp_check(service, self._activities.get(service), entry)
        if verdict is not None:
            kodi_log(f'Outbox: {label}: unwatched mark not sent ({verdict})', 1)
            return verdict
        if service == 'wetrakr':
            if entry.get('media') in outbox.WIDE and outbox.resume_point_safe(self._activities.get(service), entry):
                from tmdbhelper.lib.script.sync.wetrakr_sync import clear_paused_in_scope      # the paused rows of the episodes inside it first
                clear_paused_in_scope(client, entry['tmdb'], seasons=None if entry['media'] == 'show' else [entry['season']])
            body = outbox.playing_payload(entry)
            if body and outbox.resume_point_safe(self._activities.get(service), entry):      # the paused row first (like the menu): 404 = nothing paused, not an error;
                # a resume point made on another device since the user's action is kept
                try:
                    client.user_request('DELETE', '/scrobble/playing', body=body)
                except Exception as exc:
                    kodi_log(f'Outbox: {label}: resume point not deleted - {type(exc).__name__}', 1)
            return self._wetrakr_post(client, '/' + '/'.join(outbox.unwatch_path(service)), outbox.build_payload(service, entry), label)
        error, data = self._post_json(service, client, outbox.unwatch_path(service), outbox.build_payload(service, entry), label)
        if error:
            return error
        result = outbox.removal_outcome(service, data)
        kodi_log(f'Outbox: {label}: unwatched mark {result}', 1)
        return result

    def _send_unrate(self, service, client, entry):
        """A saved removal of a rating (nothing is looked up: removing a rating that is gone is 'already')."""
        label = f'{service} {entry.get("key")}'
        payload = outbox.build_payload(service, entry)
        if service == 'wetrakr':
            return self._wetrakr_post(client, '/' + '/'.join(outbox.UNRATE_PATHS[service]), payload, label)
        error, data = self._post_json(service, client, outbox.UNRATE_PATHS[service], payload, label)
        if error:
            return error
        result = outbox.removal_outcome(service, data)
        kodi_log(f'Outbox: {label}: rating removal {result}', 1)
        return result

    def _simkl_plantowatch_rows(self, client, entry):
        """The Plan to Watch list of Simkl that holds this title's type (a show: the shows and the anime lists), or None when it cannot be read.
        An empty list is answered with null."""
        parts = (('movies', 'movies'),) if entry['target'] == 'movie' else (('shows', 'shows'), ('anime', 'anime'))
        rows = []
        for bucket, group in parts:
            url = f'{client.req_api_url}/sync/all-items/{bucket}/plantowatch?client_id={client.client_id}'
            response = client.get_api_request(url, headers=client.auth_headers)
            if response is None:
                return None
            try:
                data = response.json()
            except Exception:
                return None
            if data is None:
                continue
            if not isinstance(data, dict) or not isinstance(data.get(group), list):
                return None
            rows.extend(data[group])
        return rows

    def _send_resume(self, service, client, entry):
        """A saved resume point (a pause). Not sent when anything was paused or watched on the service since (the stamps cover the whole account:
        a pause of this title elsewhere cannot be told from another title's), so a stale position never replaces a newer one or puts a finished title
        back among those in progress."""
        label = f'{service} {entry.get("key")}'
        verdict = outbox.stamp_check(service, self._activities.get(service), entry)
        if verdict == 'failed':      # the stamps could not be read: a resume point that cannot be shown to be current is dropped, the marks are not held for it
            verdict = 'refused' if api_limit.blocked_until(service) else 'conflict'
        if verdict is not None:
            kodi_log(f'Outbox: {label}: resume point not sent ({verdict})', 1)
            return verdict
        body = outbox.resume_payload(entry)
        if service == 'wetrakr':      # an answer of 200 can carry "Already watched!" in `errored`: that is 'already'
            return self._wetrakr_post(client, '/' + '/'.join(outbox.RESUME_PATH), body, label)
        error, data = self._post_json(service, client, outbox.RESUME_PATH, body, label)
        if error:
            return error
        kodi_log(f'Outbox: {label}: resume point sent', 1)
        return 'ok'

    def _simkl_bucket(self, client, group):
        """Every row of one bucket of the Simkl library (movies, shows, anime), or None when it cannot be read. An empty one is answered with null."""
        if group in self._buckets:
            return self._buckets[group]
        url = f'{client.req_api_url}/sync/all-items/{group}/?client_id={client.client_id}'
        response = client.get_api_request(url, headers=client.auth_headers)
        if response is None:
            return None
        try:
            data = response.json()
        except Exception:
            return None
        rows = [] if data is None else data.get(group) if isinstance(data, dict) else None
        if not isinstance(rows, list):
            return None
        self._buckets[group] = rows
        return rows

    def _send_off_list(self, client, entry):
        """A saved 'Remove from hold / dropped' on Simkl: what the menu would do now (outbox.simkl_off_check)."""
        label = f'simkl {entry.get("key")}'
        rows = []
        for group in (('movies',) if entry['target'] == 'movie' else ('shows', 'anime')):
            found = self._simkl_bucket(client, group)
            if found is None:
                return 'refused' if api_limit.blocked_until('simkl') else 'failed'
            rows.extend(found)
        verdict = outbox.simkl_off_check(rows, entry)
        if verdict not in (None, 'watching'):
            kodi_log(f'Outbox: {label}: not taken off the {entry.get("leaving")} list ({verdict})', 1)
            return verdict
        if verdict == 'watching':
            error, data = self._post_json('simkl', client, ('sync', 'add-to-list'), outbox.simkl_keep_payload(entry), label)
            if error:
                return error
            data = data if isinstance(data, dict) else {}
            if any((data.get('added') or {}).get(k) for k in ('movies', 'shows', 'anime')):
                result = 'ok'
            else:
                result = 'unknown' if any((data.get('not_found') or {}).get(k) for k in ('movies', 'shows', 'anime')) else 'failed'
            kodi_log(f'Outbox: {label}: has history or a rating, moved to watching ({result})', 1)
            return result
        error, data = self._post_json('simkl', client, outbox.list_path('simkl', entry), outbox.build_payload('simkl', entry), label)
        if error:
            return error
        result = outbox.removal_outcome('simkl', data, lenient=True)
        kodi_log(f'Outbox: {label}: taken off the {entry.get("leaving")} list ({result})', 1)
        return result

    def _send_list_removal(self, service, client, entry):
        """A saved removal of one title from a list."""
        if service == 'simkl' and entry.get('leaving'):
            return self._send_off_list(client, entry)
        label = f'{service} {entry.get("key")}'
        payload = outbox.build_payload(service, entry)
        parts = outbox.list_path(service, entry)
        if service == 'mdblist':  # a removal from its watchlist / collection is not sent when the list changed since the user's action
            verdict = outbox.stamp_check(service, self._activities.get(service), entry)
            if verdict is not None:
                kodi_log(f'Outbox: {label}: removal not sent ({verdict})', 1)
                return verdict
        if service == 'simkl':
            rows = self._simkl_plantowatch_rows(client, entry)
            if rows is None and api_limit.blocked_until(service):
                return 'refused'
            verdict = outbox.simkl_removal_check(rows, entry)
            if verdict is not None:
                kodi_log(f'Outbox: {label}: removal not sent ({verdict})', 1)
                return verdict
        if service == 'wetrakr':
            return self._wetrakr_post(client, '/' + '/'.join(parts), payload, label)
        error, data = self._post_json(service, client, parts, payload, label)
        if error:
            return error
        result = outbox.removal_outcome(service, data, lenient=True)
        kodi_log(f'Outbox: {label}: list removal {result}', 1)
        return result

    def _read_lists(self, client):
        """MDBList's lists/user as it is now (never from the cache), or None."""
        try:
            response = client.get_api_request(client.get_request_url('lists', 'user'), headers=client.auth_headers)
            data = response.json() if response is not None else None
            return data if isinstance(data, list) else None
        except Exception as exc:
            kodi_log(f'Outbox: mdblist lists not read - {type(exc).__name__}', 1)
            return None

    def _send_custom(self, service, client, entry):
        """A saved add to / removal from one of the user's own MDBList lists. A removal is checked against the list's own stamp."""
        label = f'{service} {entry.get("key")}'
        if entry.get('op') == 'remove':
            verdict = outbox.custom_check(self._lists.get(service), entry)
            if verdict == 'later' and api_limit.blocked_until(service):
                return 'refused'
            if verdict is not None:
                kodi_log(f'Outbox: {label}: removal not sent ({verdict})', 1)
                return verdict
        # the reply whatever its status: get_api_request answers None for a deleted list's 404 like for any failure
        response = client.write_list_request('json', *outbox.list_path(service, entry), payload=outbox.build_payload(service, entry))
        if response is None:
            return 'refused' if api_limit.blocked_until(service) else 'failed'
        if response.status_code == 429:
            return 'refused'
        if response.status_code == 404:
            kodi_log(f'Outbox: {label}: the list is no longer there', 1)
            return 'unknown'
        if not 200 <= response.status_code < 300:
            kodi_log(f'Outbox: {label}: HTTP {response.status_code}', 1)
            return 'failed'
        try:
            data = response.json()
        except Exception:
            data = None
        result = outbox.custom_outcome(data, entry)
        kodi_log(f'Outbox: {label}: list change {result}', 1)
        return result

    def send(self, service, entry):
        """'ok', 'already', 'unknown', 'conflict', 'refused' (a limit again), 'hold' (nothing is sent to this service now) or 'failed'."""
        client = self._client(service)
        if client is None:
            return 'failed'
        if service in ('mdblist', 'wetrakr', 'simkl') and service not in self._activities and outbox.pending_stamped(service):
            self._activities[service] = self._read_activities(service, client)
        if service not in self._lists and outbox.pending_list_checks(service):   # before the first send: any list write moves the list's stamp
            self._lists[service] = self._read_lists(client)
        if service in self._activities and outbox.stamps_unreadable(service, self._activities[service]):
            kodi_log(f'Outbox: {service}: stamp not readable, nothing sent this run (a removal that depends on it is waiting)', 1)
            return 'hold'     # what this run would send moves the stamp, and a retried removal would then look changed
        if entry.get('media') == 'resume':
            return self._send_resume(service, client, entry)
        if outbox.is_custom(entry):
            return self._send_custom(service, client, entry)
        op = entry.get('op')
        if op in ('unwatch', 'unrate', 'remove'):
            return {'unwatch': self._send_unwatch, 'unrate': self._send_unrate, 'remove': self._send_list_removal}[op](service, client, entry)
        payload = outbox.build_payload(service, entry)
        label = f'{service} {entry.get("key")}'
        listed = entry.get('media') == 'list'
        completing = bool(outbox.mark_path(entry))          # Simkl: a whole show set watched through add-to-list 'completed'
        if completing or outbox.stamp_kind(service, entry) == 'show_complete':       # a whole show set watched through history (Seren's form) is checked like 'completed'
            verdict = outbox.stamp_check(service, self._activities.get(service), entry)
            if verdict is not None:
                kodi_log(f'Outbox: {label}: not sent ({verdict})', 1)
                return verdict
        if listed and service != 'mdblist':
            verdict = self._check_list(service, client, entry)
            if verdict is not None:
                kodi_log(f'Outbox: {label}: not sent ({verdict})', 1)
                return verdict
        if service == 'wetrakr':
            from tmdbhelper.lib.script.sync.wetrakr_sync import read_outcome
            response = client.user_request('POST', '/sync/ratings' if entry.get('media') == 'rate' else '/sync/tracking', body=payload)
            if response is not None and response.status_code == 429:
                return 'refused'
            if response is None:
                return 'refused' if api_limit.blocked_until('wetrakr') else 'failed'
            status, detail = read_outcome(response)
            kodi_log(f'Outbox: {label}: {status} {detail}', 1)
            return {'ok': 'ok', 'already': 'already'}.get(status, 'failed')
        url = self._url(service, client, rating=entry.get('media') == 'rate')
        if listed or completing:
            path = outbox.mark_path(entry) if completing else outbox.list_path(service, entry)
            url = client.get_request_url(*path) if service == 'mdblist' else f'{client.req_api_url}/{"/".join(path)}?client_id={client.client_id}'
        response = client.get_api_request(url, postdata=payload, method='json', headers=client.auth_headers)
        if response is None and listed and service == 'simkl' and entry.get('alts') and not api_limit.blocked_until(service):
            for other in outbox.list_payloads(service, entry)[1:]:      # Simkl names Dropped per login: the other word
                response = client.get_api_request(url, postdata=other, method='json', headers=client.auth_headers)
                if response is not None:
                    break
        if response is None:
            return 'refused' if api_limit.blocked_until(service) else 'failed'
        try:
            data = response.json()
        except Exception:
            data = {}
        data = data if isinstance(data, dict) else {}
        if service == 'simkl':
            if any((data.get('not_found') or {}).get(k) for k in ('movies', 'shows', 'episodes', 'anime')):
                kodi_log(f'Outbox: {label}: Simkl did not recognise the title', 1)
                return 'unknown'
            added = data.get('added') or {}
            if any(added.get(k) for k in ('movies', 'shows', 'episodes', 'anime')):
                return 'ok'
            return 'failed' if listed or completing else 'already'      # add-to-list echoes what it added: nothing echoed is not "already"
        updated = data.get('updated') or {}
        missing = data.get('not_found') or data.get('notFound')
        missing = any(missing.values()) if isinstance(missing, dict) else bool(missing)   # {'movies': 0, ...} names nothing
        if not any(updated.get(k) for k in ('movies', 'shows', 'seasons', 'episodes')) and missing:
            kodi_log(f'Outbox: {label}: MDBList did not recognise the title', 1)
            return 'unknown'
        return 'ok'


def send_saved():
    """Cheap when nothing is saved (one small file read)."""
    if not outbox.pending():
        return
    kodi_log(f'Outbox: {outbox.pending()} saved change(s), sending those of services that answer again', 1)
    outbox.send_due(OutboxSender())
