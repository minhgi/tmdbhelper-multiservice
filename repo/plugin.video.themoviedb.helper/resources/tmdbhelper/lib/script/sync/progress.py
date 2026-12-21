from tmdbhelper.lib.script.sync.item import ItemSync
from tmdbhelper.lib.addon.dialog import BusyDialog
from tmdbhelper.lib.addon.plugin import get_localized


class ItemProgressAttributes:
    """
    playback_id
    """
    @property
    def playback_id(self):
        try:
            return self._playback_id
        except AttributeError:
            self._playback_id = self.get_playback_id()
            return self._playback_id

    @playback_id.setter
    def playback_id(self, value):
        self._playback_id = value

    def get_playback_id(self):
        if self.trakt_type == 'movie':
            return self.trakt_syncdata.get_movie_playprogress_id(self.tmdb_id)
        if self.season is None or self.episode is None:
            return
        return self.trakt_syncdata.get_episode_playprogress_id(self.tmdb_id, self.season, self.episode)


class ItemProgress(ItemSync, ItemProgressAttributes):
    preconfigured = True
    localized_name = 38209
    allow_episodes = True

    def get_self(self):
        if not self.playback_id:
            return
        return self

    def sync(self):
        if self.is_successful_sync:
            from tmdbhelper.lib.monitor import resume_cleared
            resume_cleared.note(self.tmdb_type, self.tmdb_id, self.season, self.episode)
            from tmdbhelper.lib.script.sync.cross_sync import mirror_clear_progress
            mirror_clear_progress('trakt', self.tmdb_type, self.tmdb_id, self.season, self.episode)
        super().sync()

    def get_sync_response(self):
        """ Called after user selects choice """
        with BusyDialog():
            data = self.trakt_api.delete_response('sync', 'playback', self.playback_id)
        return data

    def get_is_successful_sync(self):
        """ 404: Trakt no longer has the entry, which is what was asked for, so the saved copy is reset like after a delete (7.5.58). """
        response = self.sync_response
        return response is not None and response.status_code in (200, 201, 204, 404)

    def get_dialog_message(self):
        """ A failed delete used to show nothing: a response of 4xx/5xx is false in a plain truth test (7.5.58). """
        response = self.sync_response
        if response is None:
            dialog_message = get_localized(32296)
        elif response.status_code == 420:
            dialog_message = get_localized(32296) + '\n' + get_localized(32531)
        elif not self.is_successful_sync:
            dialog_message = get_localized(32296) + '\nHTTP ' + str(response.status_code)
        else:
            dialog_message = get_localized(32297)
        return dialog_message.format(self.dialog_header, self.tmdb_type, 'TMDb', self.item_id)
