"""Explicit, inspectable auction pools over the bundled historical catalog.

The UCL selection uses a dated, explicitly matched list, not club membership.
Domestic squad pools are dated, conservative matches to third-party roster lists.
Historical league options remain separate club intersections.
"""
from collections import Counter
import json
from pathlib import Path

from app.catalog import CATALOG


HISTORICAL_LEAGUES = json.loads((Path(__file__).resolve().parent.parent / 'data/historical_league_clubs.json').read_text(encoding='utf8'))
LEAGUE_CLUBS = {name: frozenset(clubs.values()) for name, clubs in HISTORICAL_LEAGUES['leagues'].items()}
UCL_SELECTION = json.loads((Path(__file__).resolve().parent.parent / 'data/ucl_2026_27_selection.json').read_text(encoding='utf8'))
UCL_IDS = frozenset(row['id'] for row in UCL_SELECTION['players'])
UCL_EXTENDED = json.loads((Path(__file__).resolve().parent.parent / 'data/ucl_2026_27_extended.json').read_text(encoding='utf8'))
UCL_EXTENDED_PLAYERS = {row['id']: row for row in UCL_EXTENDED['players']}
LEAGUE_SQUADS = json.loads((Path(__file__).resolve().parent.parent / 'data/league_squads_2026_27.json').read_text(encoding='utf8'))
SQUAD_PLAYERS = {name: {row['id']: row for row in league['players']}
                 for name, league in LEAGUE_SQUADS['leagues'].items()}
SQUAD_SOURCE = ('FootballSquads 2026/27 squad snapshot, 25 Oct 2026; third-party, not live or official registrations. '
                'Identity matches are approximate, unmatched and conflicting entries excluded; transfers and loans may be stale. '
                'FL26 ratings are historical. Non-commercial use only without FootballSquads permission.')
UCL_EXTENDED_SOURCE = ('Partial UCL 2026/27 evidence through 25 Oct: matchday 3 starters and substitutes, selected scorers and seven published squad lists. Not a complete registration list; selection or registration does not prove an appearance. Catalog matches are approximate; FL26 ratings are historical. Matching uses FootballSquads, non-commercial only without permission; UEFA and publisher rights require review.')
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
    if kind == 'ucl_extended':
        if set(selection) != {'kind'}:
            raise PoolError('Invalid UCL pool.')
        return [pid for pid in catalog if pid in UCL_EXTENDED_PLAYERS]
    if kind == 'league_squad':
        league = selection.get('league')
        if set(selection) != {'kind', 'league'} or not isinstance(league, str) or league not in SQUAD_PLAYERS:
            raise PoolError('Choose a valid 2026/27 league squad pool.')
        return [pid for pid in catalog if pid in SQUAD_PLAYERS[league]]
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
            'source': UCL_SOURCE if selection.get('kind') == 'ucl' else UCL_EXTENDED_SOURCE if selection.get('kind') == 'ucl_extended' else SQUAD_SOURCE if selection.get('kind') == 'league_squad' else 'Bundled FL26 historical reference snapshot; clubs and ratings may be out of date.'}


def contains(state, player_id):
    selection = state.get('room_pool')
    if not selection or selection.get('kind') == 'all_time':
        return player_id in CATALOG
    if selection.get('kind') == 'country':
        return player_id in CATALOG and CATALOG[player_id].get('country') == selection.get('country')
    if selection.get('kind') == 'ucl':
        return player_id in CATALOG and player_id in UCL_IDS
    if selection.get('kind') == 'ucl_extended':
        return player_id in CATALOG and player_id in UCL_EXTENDED_PLAYERS
    if selection.get('kind') == 'league_squad':
        league = selection.get('league')
        return isinstance(league, str) and player_id in CATALOG and player_id in SQUAD_PLAYERS.get(league, {})
    if selection.get('kind') == 'historical_league':
        p = CATALOG.get(player_id)
        return bool(p and p.get('era') == 'current' and p.get('club') in LEAGUE_CLUBS.get(selection.get('league'), ()))
    # Fail closed for unknown or unavailable datasets.
    return False


def squad_coverage(selection):
    if isinstance(selection, dict) and selection.get('kind') == 'ucl_extended':
        return {'kind': 'ucl_extended', 'bench_coverage': UCL_EXTENDED['bench_coverage'],
                'published_squad_coverage': UCL_EXTENDED['published_squad_coverage'],
                'unmatched_players': UCL_EXTENDED['unmatched']}
    if not isinstance(selection, dict) or selection.get('kind') != 'league_squad':
        return None
    league = selection.get('league')
    if not isinstance(league, str) or league not in LEAGUE_SQUADS['leagues']:
        return None
    data = LEAGUE_SQUADS['leagues'][league]
    counts = Counter(p['club'] for p in data['players'])
    return {'listed': sum(c['listed'] for c in data['clubs']),
            'matched': len(data['players']), 'unmatched': len(data['unmatched']),
            'clubs': [{**c, 'matched': counts[c['name']]} for c in data['clubs']],
            'unmatched_players': data['unmatched'], 'source_url': data['source_url']}


def roster_club(selection, pid):
    if isinstance(selection, dict) and selection.get('kind') == 'ucl_extended':
        row = UCL_EXTENDED_PLAYERS.get(pid)
        return row['club'] if row else None
    if not isinstance(selection, dict) or selection.get('kind') != 'league_squad': return None
    league = selection.get('league')
    if not isinstance(league, str): return None
    row = SQUAD_PLAYERS.get(league, {}).get(pid)
    return row['club'] if row else None
