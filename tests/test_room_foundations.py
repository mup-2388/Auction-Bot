from concurrent.futures import ThreadPoolExecutor

import pytest
from sqlalchemy import create_engine, text

from app.player_pools import PoolError, available_countries, pool_players, readiness
from app.rooms import RoomError, RoomNotFound, RoomStore, RoomUnauthorized


@pytest.fixture
def rooms(tmp_path):
    engine = create_engine(f'sqlite:///{tmp_path / "rooms.db"}', connect_args={'check_same_thread': False})
    rooms = RoomStore(engine)
    rooms.setup()
    yield rooms
    engine.dispose()


def test_room_creation_and_isolation(rooms):
    first = rooms.create('Alice')
    second = rooms.create('Bob')
    joined = rooms.join(first['code'], 'Charlie')
    state, identity = rooms.read(first['code'], first['token'])
    assert identity == {'member_id': first['member_id'], 'is_owner': True}
    assert set(state['managers']) == {first['member_id'], joined['member_id']}
    other, _ = rooms.read(second['code'], second['token'])
    assert set(other['managers']) == {second['member_id']}
    with pytest.raises(RoomUnauthorized):
        rooms.read(first['code'], second['token'])
    with pytest.raises(RoomUnauthorized):
        rooms.read(first['code'], first['code'])
    with pytest.raises(RoomNotFound):
        rooms.join('missing', 'No one')


def test_room_permissions_and_rollback(rooms):
    owner = rooms.create('Owner')
    member = rooms.join(owner['code'], 'Guest')
    with pytest.raises(RoomUnauthorized):
        with rooms.transaction(owner['code'], member['token'], owner_only=True):
            pass
    with pytest.raises(RuntimeError):
        with rooms.transaction(owner['code'], owner['token'], owner_only=True) as (state, uid):
            state['settings']['budget'] = 123
            raise RuntimeError('cancel')
    state, _ = rooms.read(owner['code'], owner['token'])
    assert state['settings']['budget'] == 1000
    with rooms.transaction(owner['code'], owner['token'], owner_only=True) as (state, uid):
        state['settings']['budget'] = 500
    state, _ = rooms.read(owner['code'], member['token'])
    assert state['settings']['budget'] == 500
    assert state['version'] == 2


def test_no_fixed_32_manager_limit_and_concurrent_joins(rooms):
    owner = rooms.create('Host')
    other_store = RoomStore(rooms.engine)
    with ThreadPoolExecutor(max_workers=8) as pool:
        members = list(pool.map(lambda n: (rooms if n % 2 else other_store).join(owner['code'], f'Player {n}'), range(40)))
    state, _ = rooms.read(owner['code'], owner['token'])
    assert len(state['managers']) == 41
    assert len({m['member_id'] for m in members}) == 40
    assert state['version'] == 40


def test_member_secrets_are_not_in_room_state(rooms):
    owner = rooms.create('Host')
    guest = rooms.join(owner['code'], 'Guest')
    state, _ = rooms.read(owner['code'], guest['token'])
    assert owner['token'] not in str(state)
    assert guest['token'] not in str(state)
    with rooms.engine.connect() as c:
        hashes = c.execute(text('SELECT token_hash FROM room_members')).scalars().all()
    assert len(hashes) == 2 and all(len(h) == 64 for h in hashes)
    assert owner['token'] not in hashes and guest['token'] not in hashes


def test_names_are_validated(rooms):
    for value in ['', '  ', None, 'x' * 81, 'evil\nname']:
        with pytest.raises(RoomError):
            rooms.create(value)


CATALOG = {
    'current-1': {'country': 'France', 'position': 'GK'},
    'icon-1': {'country': 'France', 'position': 'ST'},
    'current-2': {'country': 'Brazil', 'position': 'GK'},
    'current-3': {'country': '', 'position': 'CM'},
}


def test_pools_are_explicit_and_not_fabricated():
    assert pool_players({'kind': 'all_time'}, CATALOG) == list(CATALOG)
    assert pool_players({'kind': 'country', 'country': 'France'}, CATALOG) == ['current-1', 'icon-1']
    assert available_countries(CATALOG) == [{'name': 'Brazil', 'players': 1}, {'name': 'France', 'players': 2}]
    for selection in ({'kind': 'ucl', 'extra': True}, {'kind': 'league', 'league': 'Premier League'}, {'kind': 'country', 'country': 'Atlantis'}):
        with pytest.raises(PoolError):
            pool_players(selection, CATALOG)


def test_pool_readiness_reports_squad_and_keeper_shortages():
    one = readiness({'kind': 'all_time'}, 1, CATALOG)
    assert not one['minimum_managers_met']
    two = readiness({'kind': 'country', 'country': 'France'}, 2, CATALOG)
    assert two['minimum_managers_met'] and not two['enough_players'] and not two['enough_goalkeepers']
    assert two['required_players'] == 32 and two['required_goalkeepers'] == 4
    with pytest.raises(PoolError):
        readiness({'kind': 'all_time'}, True, CATALOG)


def test_expanded_club_draw_and_minimum():
    import random
    from app import store
    from app.domain import RuleError
    from app.room_rules import draw_expanded, expanded_clubs, require_auction_participants

    state = store.initial()
    with pytest.raises(RuleError, match='two managers'):
        require_auction_participants(state)
    for n in range(40):
        state['managers'][str(n)] = {'id': str(n), 'name': f'Manager {n}', 'club': ''}
    require_auction_participants(state)
    clubs = expanded_clubs()
    assert len(clubs) > 40
    assert clubs.count('Real Madrid') == 1 and 'Real Madrid CF' not in clubs
    assert 'Bayer 04 Leverkusen' not in clubs and 'Athletic Club' in clubs  # Brazilian club, not Athletic Bilbao
    draw_expanded(state, rng=random.Random(1))
    drawn = [m['club'] for m in state['managers'].values()]
    assert len(drawn) == len(set(drawn)) == 40


def test_draw_checks_only_one_available_club_for_draw_next():
    import random
    from app import store
    from app.domain import RuleError
    from app.room_rules import draw_expanded

    state = store.initial()
    state['managers'] = {'1': {'name': 'One', 'club': ''}, '2': {'name': 'Two', 'club': ''}}
    with pytest.raises(RuleError, match='Not enough'):
        draw_expanded(state, all_at_once=True, clubs=['One FC'], rng=random.Random(1))
    assert all(not m['club'] for m in state['managers'].values())
    draw_expanded(state, all_at_once=False, clubs=['One FC'], rng=random.Random(1))
    assert sum(bool(m['club']) for m in state['managers'].values()) == 1


def test_historical_league_club_mapping_and_catalog_only():
    from app.catalog import CATALOG as full_catalog
    from app.player_pools import pool_players, LEAGUE_CLUBS
    assert len(LEAGUE_CLUBS['La Liga']) == 20
    ids = pool_players({'kind':'historical_league','league':'La Liga'})
    assert 'current-0' in ids
    assert all(full_catalog[pid]['era']=='current' for pid in ids)
    assert all(full_catalog[pid]['club'] != 'Athletic Club' for pid in ids)  # Brazilian club
    with pytest.raises(PoolError):
        pool_players({'kind':'historical_league','league':[]})


def test_room_knockout_has_no_32_team_ceiling():
    from app import store, domain
    state=store.initial();state['room_pool']={'kind':'all_time'}
    for n in range(64):
        state['managers'][str(n)]={'id':str(n),'name':f'Manager {n}','club':f'Club {n}'}
    domain.league_fixtures(state,'knockout')
    assert len(state['fixtures']) == 32
    for fixture in state['fixtures']:
        fixture['status']='finished';fixture['winner']=fixture['home']
    assert len(domain.knockout_advance_plan(state)[1]) == 16
    assert domain.auto_advance_knockout(state)


def test_auto_and_force_fill_respect_selected_country_pool():
    from app import store, domain
    from app.catalog import CATALOG as catalog
    state=store.initial();state['room_pool']={'kind':'country','country':'France'}
    for n in range(2):
        state['managers'][str(n)]={'id':str(n),'name':f'Manager {n}','club':f'Club {n}',
                                   'budget':1000,'players':[]}
    candidate=domain.eligible_auto_player(state)
    assert candidate and catalog[candidate]['country']=='France'
    plan=domain.fill_plan(state)
    assert len(plan)==2 and all(catalog[pid]['country']=='France' for row in plan for pid in row['players'])


def test_ucl_selection_identity_coverage_and_auction_paths():
    from app import domain, store, player_pools
    from app.catalog import CATALOG as catalog
    selection = {'kind': 'ucl'}
    rows = player_pools.UCL_SELECTION['players']
    ids = player_pools.pool_players(selection)
    assert len(ids) == len(rows) == len(set(ids))
    assert all(r['id'] in catalog and catalog[r['id']]['name'] == r['catalog_name'] for r in rows)
    assert 'current-0' in ids and 'current-9' in ids  # Mbappé and Haaland
    assert 'current-243' not in ids  # different Luis Suárez
    ready = player_pools.readiness(selection, 14)
    assert ready['goalkeepers'] == 27 and not ready['enough_goalkeepers']
    assert 'Incomplete' in ready['source']
    state = store.initial(); state['room_pool'] = selection
    for n in range(2):
        state['managers'][str(n)] = {'id': str(n), 'name': f'Manager {n}', 'club': f'Club {n}', 'budget': 1000, 'players': []}
    assert domain.eligible_auto_player(state) in ids
    # Leave one non-keeper slot per manager; the low-OVR policy cannot
    # necessarily fill two empty squads from this deliberately small pool.
    keepers = [pid for pid in ids if catalog[pid]['position'] == 'GK'][:4]
    outfield = [pid for pid in ids if catalog[pid]['position'] != 'GK' and catalog[pid]['ovr'] > 70][:26]
    for n, m in enumerate(state['managers'].values()):
        m['players'] = keepers[n*2:n*2+2] + outfield[n*13:n*13+13]
    state['sold'] = [{'player_id': pid} for m in state['managers'].values() for pid in m['players']]
    plan = domain.fill_plan(state)
    assert len(plan) == 2 and all(pid in ids for row in plan for pid in row['players'])
    with pytest.raises(domain.RuleError):
        domain.nominate(state, 'current-243')


def test_league_squad_identity_coverage_and_auction_paths():
    from app import domain, store, player_pools
    from app.catalog import CATALOG
    all_ids = []
    for league, data in player_pools.LEAGUE_SQUADS['leagues'].items():
        sel = {'kind': 'league_squad', 'league': league}
        ids = player_pools.pool_players(sel)
        coverage = player_pools.squad_coverage(sel)
        assert len(ids) == len(set(ids)) == len(data['players'])
        assert all(CATALOG[r['id']]['name'] == r['catalog_name'] and CATALOG[r['id']]['era'] == 'current' for r in data['players'])
        assert coverage['listed'] == coverage['matched'] + coverage['unmatched']
        assert coverage['matched'] == len(ids)
        assert sum(c['matched'] for c in coverage['clubs']) == len(ids)
        assert sum(c['listed'] for c in coverage['clubs']) == coverage['listed']
        assert player_pools.readiness(sel, 2)['goalkeepers'] > 0
        all_ids.extend(ids)
    assert len(all_ids) == len(set(all_ids))  # conflicting club listings are excluded
    sel = {'kind':'league_squad','league':'La Liga'}
    assert player_pools.roster_club(sel,'current-54') == 'Real Madrid'  # Bernardo Silva transfer
    assert CATALOG['current-54']['club'] == 'Manchester City'  # snapshot is not overwritten
    assert player_pools.roster_club(sel,'current-168') == 'Real Madrid'  # Dumfries
    assert player_pools.roster_club(sel,'current-0') == 'Real Madrid'
    assert not player_pools.contains({'room_pool':sel},'current-243')
    assert player_pools.readiness(sel, 21)['enough_goalkeepers'] is False
    for bad in [{'kind':'league_squad','league':[]}, {'kind':'league_squad','league':'bad'}, {'kind':'league_squad','league':'La Liga','extra':1}]:
        with pytest.raises(PoolError): player_pools.pool_players(bad)
    state=store.initial(); state['room_pool']=sel
    ids=player_pools.pool_players(sel)
    for n in range(2):
        state['managers'][str(n)]={'id':str(n),'name':f'Manager {n}','club':f'Club {n}','budget':1000,'players':[]}
    assert domain.eligible_auto_player(state) in ids
    keepers=[pid for pid in ids if CATALOG[pid]['position']=='GK'][:4]
    outfield=[pid for pid in ids if CATALOG[pid]['position']!='GK' and CATALOG[pid]['ovr']>70][:26]
    for n,m in enumerate(state['managers'].values()):
        m['players']=keepers[n*2:n*2+2]+outfield[n*13:n*13+13]
    state['sold']=[{'player_id':pid} for m in state['managers'].values() for pid in m['players']]
    assert all(pid in ids for row in domain.fill_plan(state) for pid in row['players'])
    with pytest.raises(domain.RuleError): domain.nominate(state,'current-243')


def test_ucl_extended_evidence_pool_and_auction_paths():
    from app import domain, store, player_pools
    from app.catalog import CATALOG
    selection = {'kind': 'ucl_extended'}
    rows = player_pools.UCL_EXTENDED['players']
    ids = player_pools.pool_players(selection)
    assert len(ids) == len(rows) == len(set(ids)) == 564
    assert player_pools.UCL_IDS < set(ids)
    assert all(CATALOG[r['id']]['name'] == r['catalog_name'] and r['evidence'] for r in rows)
    assert player_pools.roster_club(selection, 'current-54') == 'Real Madrid'
    assert player_pools.roster_club(selection, 'current-108') == 'Arsenal'  # squad list, not MD3 starter
    assert 'current-108' not in player_pools.UCL_IDS
    assert player_pools.readiness(selection, 2)['goalkeepers'] == 64
    coverage = player_pools.squad_coverage(selection)
    assert len(coverage['bench_coverage']) == 36
    assert sum(c['listed'] for c in coverage['bench_coverage'].values()) == 403
    assert len(coverage['published_squad_coverage']) == 7
    assert coverage['unmatched_players']
    with pytest.raises(PoolError): player_pools.pool_players({'kind':'ucl_extended','extra':1})
    state = store.initial(); state['room_pool'] = selection
    for n in range(2):
        state['managers'][str(n)] = {'id':str(n), 'name':f'Manager {n}', 'club':f'Club {n}', 'budget':1000, 'players':[]}
    assert domain.eligible_auto_player(state) in ids
    keepers = [pid for pid in ids if CATALOG[pid]['position']=='GK'][:4]
    outfield = [pid for pid in ids if CATALOG[pid]['position']!='GK' and CATALOG[pid]['ovr']>70][:26]
    for n,m in enumerate(state['managers'].values()):
        m['players'] = keepers[n*2:n*2+2] + outfield[n*13:n*13+13]
    state['sold'] = [{'player_id':pid} for m in state['managers'].values() for pid in m['players']]
    assert all(pid in ids for row in domain.fill_plan(state) for pid in row['players'])
    with pytest.raises(domain.RuleError): domain.nominate(state, 'current-243')
