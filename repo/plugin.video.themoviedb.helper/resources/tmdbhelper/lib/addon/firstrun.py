""" New install only: the watch services start switched off. An upgraded install is never written to.

The switches keep their settings.xml default (on): Kodi gives a switch the user never changed whatever the default says, so a new default
would switch services off on upgraded installs too.
"""
import os

SWITCHES = ('service_trakt', 'service_mdblist', 'service_simkl', 'service_wetrakr')
MARKER = 'new_install_defaults.done'  # left behind once the switches are set, so it can never happen twice


def has_run_before(data_path):
    """ True when TMDb Helper has run here before: its data folder holds something besides settings.xml. A settings.xml alone proves
    nothing: Account Manager can put one there, or save a login into it, before TMDb Helper has ever run. A folder that cannot be read
    counts as run before, so a doubt never switches a service off """
    try:
        if not os.path.exists(data_path):
            return False
        return any(i != 'settings.xml' for i in os.listdir(data_path))
    except OSError:
        return True


def apply_new_install_defaults():
    """ Service start, before anything reads a switch or creates a file """
    try:
        import xbmcvfs
        from tmdbhelper.lib.addon.plugin import ADDONDATA, set_setting
        from tmdbhelper.lib.addon.logger import kodi_log
        data_path = xbmcvfs.translatePath(ADDONDATA)
        if has_run_before(data_path):
            return
        for switch in SWITCHES:
            set_setting(switch, False)
        os.makedirs(data_path, exist_ok=True)
        with open(os.path.join(data_path, MARKER), 'w', encoding='utf-8'):
            pass
        kodi_log('New install: the watch services start switched off', 1)
    except Exception as exc:  # the service must start whatever happens here
        import xbmc
        xbmc.log(f'[plugin.video.themoviedb.helper] New install defaults not applied - {type(exc).__name__}', xbmc.LOGERROR)
