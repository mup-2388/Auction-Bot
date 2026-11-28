"""Room-specific rules, not yet connected to the legacy event endpoints."""
import random
import re
import unicodedata

from app.catalog import CATALOG, CLUBS
from app.domain import need, note


# Catalog names and the legacy draw use different names for the same clubs.
# Keep the familiar names when adding catalog clubs to the legacy set.
CATALOG_CLUB_ALIASES = {
    'real madrid cf': 'Real Madrid', 'fc barcelona': 'Barcelona',
    'chelsea fc': 'Chelsea', 'arsenal fc': 'Arsenal', 'liverpool fc': 'Liverpool',
    'atletico de madrid': 'Atletico Madrid', 'fc bayern munchen': 'Bayern Munich',
    'bayern munchen': 'Bayern Munich', 'borussia dortmund': 'Dortmund',
    'fc internazionale milano': 'Inter Milan', 'inter': 'Inter Milan',
    'juventus fc': 'Juventus', 'ssc napoli': 'Napoli', 'atalanta bc': 'Atalanta',
    'paris saint germain': 'PSG', 'as monaco fc': 'AS Monaco',
    'inter miami cf': 'Inter Miami', 'al nassr fc': 'Al Nassr',
    'aston villa fc': 'Aston Villa', 'brighton hove albion': 'Brighton',
    'brentford fc': 'Brentford', 'everton fc': 'Everton', 'fulham fc': 'Fulham',
    'crystal palace fc': 'Crystal Palace', 'west ham united fc': 'West Ham United',
    'wolverhampton wanderers': 'Wolves', 'newcastle united fc': 'Newcastle United',
    'bayer 04 leverkusen': 'Bayer Leverkusen', 'athletic club': 'Athletic Bilbao',
}


def _normalized(value):
    value = unicodedata.normalize('NFKD', value).encode('ascii', 'ignore').decode().casefold()
    return re.sub(r'[^a-z0-9]+', ' ', value).strip()


def expanded_clubs(catalog=CATALOG):
    """Legacy teams plus distinct club names from the historical snapshot."""
    clubs = list(CLUBS)
    seen = {_normalized(c) for c in clubs}
    for player in catalog.values():
        if player.get('era') != 'current':
            continue
        raw = player.get('club')
        if not isinstance(raw, str) or not raw.strip():
            continue
        raw = raw.strip()
        name = CATALOG_CLUB_ALIASES.get(_normalized(raw), raw)
        key = _normalized(name)
        if key not in seen:
            seen.add(key)
            clubs.append(name)
    return clubs


def draw_expanded(state, all_at_once=True, clubs=None, rng=None):
    unassigned = [m for m in state['managers'].values() if not m.get('club')]
    used = {_normalized(m['club']) for m in state['managers'].values() if m.get('club')}
    available = [name for name in (expanded_clubs() if clubs is None else clubs) if _normalized(name) not in used]
    needed = len(unassigned) if all_at_once else min(1, len(unassigned))
    need(needed > 0, 'No undrawn managers.')
    need(len(available) >= needed, 'Not enough distinct clubs for this draw.')
    (rng or random.SystemRandom()).shuffle(available)
    for manager in unassigned[:needed]:
        manager['club'] = available.pop()
        note(state, f"{manager['name']} drew {manager['club']}.", 'draw')


def require_auction_participants(state):
    need(len(state['managers']) >= 2, 'At least two managers are required to start an auction.')
