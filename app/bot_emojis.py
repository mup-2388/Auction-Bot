"""Discord emoji slots. Owner-supplied codes can be added here later.

Only use codes from the event server (or an application with appropriate access).
A missing/invalid slot falls back to Unicode. Never put bot tokens here.
"""
import re

# Paste Discord's full <:name:id> or <a:name:id> representation when supplied.
CUSTOM = {
    'ball': None,
    'trophy': None,
    'goal': None,
    'assist': None,
    'tackle': None,
    'save': None,
    'sold': None,
    'unsold': None,
    'draw': None,
}
DEFAULTS = {'ball': '⚽', 'trophy': '🏆', 'goal': '⚽', 'assist': '🅰️',
            'tackle': '🛡️', 'save': '🧤',
            'sold': '🔨', 'unsold': '↩️', 'draw': '🎲'}
_CUSTOM_RE = re.compile(r'<a?:[A-Za-z0-9_]{2,32}:[0-9]{15,20}>\Z')


def emoji(slot):
    value = CUSTOM.get(slot)
    return value if isinstance(value, str) and _CUSTOM_RE.fullmatch(value) else DEFAULTS.get(slot, '')
