"""Masks logins, tokens and keys in a log line. A source or a player address can carry them
(Easynews: "<link>|Authorization=Basic ...", some links: "?token=..."). No Kodi imports."""
import re
from urllib.parse import urlsplit

MASK = '<hidden>'
_HINT = re.compile(r'(?i)authorization|cookie|token|api[-_]?key|passkey|bearer|basic\s|password|secret|[?&](?:pass|pwd|auth|authkey|r)=|://[^/\s]*@')
_Q = r'''(?:\\?b?["']|%22|%27)?'''
_RULES = (
    (re.compile(r'(?i)((?:authorization|cookie)' + _Q + r'\s*(?:[:=]|%3A|%3D)\s*' + _Q + r''')[^"'\r\n|&}<]+'''), r'\1' + MASK),
    (re.compile(r'(?i)(\bbearer(?:\s+|%20|\+))[A-Za-z0-9._~+/=%-]{16,}'), r'\1' + MASK),
    (re.compile(r'(?i)((?<![a-z_])(?:access_token|refresh_token|auth_token|user_token|token|api[-_]?key|passkey|client_secret|password)'
                + _Q + r'\s*(?:[:=]|%3A|%3D)\s*' + _Q + r''')[^&\s"'|<>,}]+'''), r'\1' + MASK),
    (re.compile(r'(://)[^/\s:@|]+:[^/\s|]+@(?=[^@/\s]*(?:[/\s]|$))'), r'\1' + MASK + '@'),
    (re.compile(r'(://)[^/\s:@|]{12,}@'), r'\1' + MASK + '@'),
    (re.compile(r'(?i)([?&](?:pass|pwd|auth|authkey)=|[?&]r=(?=[^&\s"\'|]{16}))[^&\s"\'|<>]+'), r'\1' + MASK),
    (re.compile(r'(\b[Bb]asic(?:\s+|%20))(?=[A-Za-z0-9+/]*[A-Z0-9=+/])[A-Za-z0-9+/=]{12,}'), r'\1' + MASK),
)


def redact(text):
    """text without logins, tokens and keys. Never raises."""
    try:
        if _HINT.search(text):
            for rule, new in _RULES:
                text = rule.sub(new, text)
        return text
    except Exception:
        return 'log line withheld: it could not be checked for logins'


def short_link(url):
    """Host and file name only, for lines that name a link."""
    try:
        parts = urlsplit(str(url).split('|')[0])
        return f'{parts.hostname}/.../{parts.path.rsplit("/", 1)[-1]}'
    except Exception:
        return 'unreadable link'
