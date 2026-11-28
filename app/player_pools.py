"""Explicit, inspectable auction pools over the bundled historical catalog.

League and current Champions League membership are intentionally not inferred
from old club names. They need a verified, dated dataset and identity matching
before being exposed as current pools.
"""
from collections import Counter

from app.catalog import CATALOG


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
            'source': 'Bundled FL26 historical reference snapshot; clubs and ratings may be out of date.'}
