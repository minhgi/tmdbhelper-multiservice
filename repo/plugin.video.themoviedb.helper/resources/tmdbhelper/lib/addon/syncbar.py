""" 7.5.119: Kodi draws one background bar at a time and moves to the next every 2 seconds, so a Simkl sync of under a second was never
drawn while other services' bars were up. The sync processes only note times in Home window properties (they never wait); the service
thread SimklBarHolder (monitor/syncbar_holder.py) holds a Simkl bar when another sync bar was up at about the same time. """
import json
import time
from jurialmunkey.window import get_property

OTHER_PROPERTY = 'SimklBar.OtherBars'   # json {bar key: epoch seconds until when that bar is known to have been up}, bars other than Simkl's
SIMKL_PROPERTY = 'SimklBar.Simkl'       # 'start|end|heading' of the newest Simkl sync bar, end 0 while it runs
LINGER = 8.0       # seconds the held bar stays, counted from the start of the Simkl sync (three other bars: drawn after about 6)
AFTER_END = 1.5    # a Simkl sync longer than LINGER keeps the bar this long after it ends
NEAR = 2.0         # another bar this close before or after the Simkl sync counts as "at the same time"
OTHER_MAX = 30.0   # a bar that is never closed (a failed sync) counts for this long
SIMKL_MAX = 60.0   # a Simkl sync whose process died is dropped after this long


def _read_others():
    try:
        return {k: float(v) for k, v in json.loads(get_property(OTHER_PROPERTY) or '{}').items()}
    except (ValueError, TypeError, AttributeError):
        return {}


def note_other(key, open_bar):
    """ Each bar has its own entry: a short bar that closes must not hide that a longer one is still up. Two processes writing at the same
    moment can lose one entry, which costs one held bar at most. """
    now = time.time()
    bars = {k: v for k, v in _read_others().items() if v > now - OTHER_MAX}
    bars[key] = round(now + (OTHER_MAX if open_bar else 0), 2)
    get_property(OTHER_PROPERTY, set_property=json.dumps(bars))


def other_until():
    return max(_read_others().values(), default=0.0)


def note_simkl(start, end, heading):
    get_property(SIMKL_PROPERTY, set_property=f'{start:.2f}|{end:.2f}|{heading}')


def read_simkl():
    """ (start, end, heading) or None """
    try:
        start, end, heading = (get_property(SIMKL_PROPERTY) or '').split('|', 2)
        return float(start), float(end), heading
    except ValueError:
        return None


def clear_simkl():
    get_property(SIMKL_PROPERTY, clear_property=True)
