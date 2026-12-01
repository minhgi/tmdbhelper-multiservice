from tmdbhelper.lib.addon.permissions import __access__
from tmdbhelper.lib.api.api_keys.tokenhandler import TokenHandler

# V2_CLIENT_ID is the TMDb Helper app registered for Simkl AUTH V2 (device code sign-in, client id only, no secret); 7.5.94 removed the old AUTH V1
# app. A login stores its access token in simkl_token, its refresh token in simkl_refresh_token, its expiry in simkl_token_expires and
# simkl_auth_version = v2. A simkl_token with no version and no refresh token is an old V1 login: it is erased (SimklAPI._drop_v1_login).
if __access__.has_access('internal') or __access__.has_access('simkl'):
    V2_CLIENT_ID = '8e83b10618dc6b62b530551a299ce3fb9f1bfdb81b2457170a4f571107d31d5b'
    USER_TOKEN = TokenHandler('simkl_token', store_as='setting')
    REFRESH_TOKEN = TokenHandler('simkl_refresh_token', store_as='setting')
    TOKEN_EXPIRES = TokenHandler('simkl_token_expires', store_as='setting')
    AUTH_VERSION = TokenHandler('simkl_auth_version', store_as='setting')
else:
    V2_CLIENT_ID = ''
    USER_TOKEN = TokenHandler()
    REFRESH_TOKEN = TokenHandler()
    TOKEN_EXPIRES = TokenHandler()
    AUTH_VERSION = TokenHandler()
