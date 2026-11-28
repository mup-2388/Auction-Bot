"""Explicit, inspectable auction pools over the bundled historical catalog.

The UCL selection uses a dated, explicitly matched list, not club membership.
Domestic league options remain historical club intersections, not current rosters.
"""
from collections import Counter
import json
from pathlib import Path

from app.catalog import CATALOG


HISTORICAL_LEAGUES = json.loads((Path(__file__).resolve().parent.parent / 'data/historical_league_clubs.json').read_text(encoding='utf8'))
LEAGUE_CLUBS = {name: frozenset(clubs.values()) for name, clubs in HISTORICAL_LEAGUES['leagues'].items()}
UCL_SELECTION = json.loads((Path(__file__).resolve().parent.parent / 'data/ucl_2026_27_selection.json').read_text(encoding='utf8'))
UCL_IDS = frozenset(row['id'] for row in UCL_SELECTION['players'])
UCL_SOURCE = ('UCL 2026/27 selection: 20–21 Oct matchday 3 published starters plus selected scorers through 25 Oct. '
               'Incomplete; catalog matches are approximate and FL26 clubs/ratings may be outdated.')


class PoolError(ValueError):
    pass


def available_countries(catalog=CATALOG):
    counts = Counter(p.get('country', '').strip() for p in catalog.values()
                     if isinstance(p.get('country'), str) and p.get('country', '').strip())
    return [{'name': name, 'players': counts[name]} for name in sorted(counts, key=str.casefold)]


def pool_players(selection, catalog=CATALOG):
    if not isinstance(selection, dict):
        raise PoolError('Choose a valid player pool.')
    kind = selection.get('kind')
    if kind == 'all_time':
        if set(selection) != {'kind'}:
            raise PoolError('Invalid all-time pool.')
        return list(catalog)
    if kind == 'country':
        if set(selection) != {'kind', 'country'} or not isinstance(selection.get('country'), str):
            raise PoolError('Choose a country.')
        country = selection['country'].strip()
        valid = {row['name'] for row in available_countries(catalog)}
        if country not in valid:
            raise PoolError('Unknown country.')
        return [pid for pid, p in catalog.items() if p.get('country') == country]
    if kind == 'ucl':
        if set(selection) != {'kind'}:
            raise PoolError('Invalid UCL pool.')
        return [pid for pid in catalog if pid in UCL_IDS]
    if kind == 'historical_league':
        league = selection.get('league')
        if set(selection) != {'kind','league'} or not isinstance(league,str) or league not in LEAGUE_CLUBS:
            raise PoolError('Choose a valid historical league.')
        return [pid for pid, p in catalog.items() if p.get('era') == 'current' and p.get('club') in LEAGUE_CLUBS[league]]
    raise PoolError('This pool is unavailable until its source data is verified.')


def readiness(selection, manager_count, catalog=CATALOG, squad_size=16, goalkeepers_per_squad=2):
    if type(manager_count) is not int or manager_count < 0:
        raise PoolError('Invalid manager count.')
    ids = pool_players(selection, catalog)
    keepers = sum(catalog[pid].get('position') == 'GK' for pid in ids)
    return {'players': len(ids), 'goalkeepers': keepers,
            'required_players': manager_count * squad_size,
            'required_goalkeepers': manager_count * goalkeepers_per_squad,
            'minimum_managers_met': manager_count >= 2,
            'enough_players': len(ids) >= manager_count * squad_size,
            'enough_goalkeepers': keepers >= manager_count * goalkeepers_per_squad,
            'source': UCL_SOURCE if selection.get('kind') == 'ucl' else 'Bundled FL26 historical reference snapshot; clubs and ratings may be out of date.'}


def contains(state, player_id):
    selection = state.get('room_pool')
    if not selection or selection.get('kind') == 'all_time':
        return player_id in CATALOG
    if selection.get('kind') == 'country':
        return player_id in CATALOG and CATALOG[player_id].get('country') == selection.get('country')
    if selection.get('kind') == 'ucl':
        return player_id in CATALOG and player_id in UCL_IDS
    if selection.get('kind') == 'historical_league':
        p = CATALOG.get(player_id)
        return bool(p and p.get('era') == 'current' and p.get('club') in LEAGUE_CLUBS.get(selection.get('league'), ()))
    # Fail closed for unknown or unavailable datasets.
    return False
