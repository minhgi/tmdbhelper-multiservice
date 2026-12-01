from tmdbhelper.lib.addon.permissions import __access__
from tmdbhelper.lib.api.api_keys.tokenhandler import TokenHandler

if __access__.has_access('internal'):
    # TMDb Helper shares the Trakt app 'Seren for Kodi' with Seren and Account Manager (one login is pushed to all of them, and a refresh sent
    # with another app's id destroys the login). The app has no client secret. This is the PRODUCTION app (granted 2026-12-01); the
    # Development app of the same name (z1yQtWke...) only allows its owner and 16 invited people and is retired.
    CLIENT_ID = 'u4ss4r2mFxzXNktzkcZ9DdaLqzV0auaYDlqlIBTCg_Q'
    CLIENT_SECRET = ''
    USER_TOKEN = TokenHandler('trakt_token', store_as='setting')

elif __access__.has_access('trakt'):
    CLIENT_ID = ''
    CLIENT_SECRET = ''
    USER_TOKEN = TokenHandler('trakt_token', store_as='setting')

else:
    CLIENT_ID = ''
    CLIENT_SECRET = ''
    USER_TOKEN = TokenHandler()
