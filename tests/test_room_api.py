import time

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine

from app import store
from app.main import app


@pytest.fixture
def client(tmp_path, monkeypatch):
    engine = create_engine(f'sqlite:///{tmp_path / "events.db"}', connect_args={'check_same_thread': False})
    monkeypatch.setattr(store, 'engine', engine)
    with TestClient(app) as client:
        yield client
    engine.dispose()


def create(client, name):
    csrf = client.get('/api/rooms/bootstrap').json()['csrf']
    response = client.post('/api/rooms', headers={'x-csrf-token': csrf}, json={'name': name})
    assert response.status_code == 200, response.text
    return response.json(), csrf


def headers(room, csrf):
    return {'x-room-code': room['code'], 'x-room-token': room['token'], 'x-csrf-token': csrf}


def test_complete_room_auction_flow_and_isolation(client):
    owner, csrf = create(client, 'Alice')
    other, _ = create(client, 'Other host')
    oh = headers(owner, csrf)
    r = client.get('/api/me', headers=oh)
    assert r.json()['is_admin'] and r.json()['user']['id'] == owner['member_id']
    assert client.post('/api/action/nominate', headers=oh, json={'player_id':'current-0'}).status_code == 400
    guest_response = client.post(f"/api/rooms/{owner['code']}/join", headers={'x-csrf-token':csrf}, json={'name':'Bob'})
    assert guest_response.status_code == 200, guest_response.text
    guest = guest_response.json()
    gh = headers(guest, csrf)
    assert not client.get('/api/me', headers=gh).json()['is_admin']
    assert client.post('/api/action/draw', headers=gh, json={}).status_code == 403
    assert client.post('/api/room/pool', headers=gh, json={'kind':'country','country':'France'}).status_code == 403
    assert client.post('/api/room/pool', headers=oh, json={'kind':'country','country':'France'}).status_code == 200
    assert client.post('/api/room/pool', headers=oh, json={'kind':'ucl','extra':True}).status_code == 400
    assert client.post('/api/action/draw', headers=oh, json={'all':True}).status_code == 200
    assert client.post('/api/action/queue_add', headers=oh, json={'player_id':'current-1'}).status_code == 400
    assert client.post('/api/action/nominate', headers=oh, json={'player_id':'current-1'}).status_code == 400
    assert client.post('/api/action/nominate', headers=oh, json={'player_id':'current-0'}).status_code == 200
    lot=client.get('/api/state', headers=oh).json()['lot']
    assert client.post('/api/action/bid', headers=gh, json={'lot_id':lot['id'],'amount':25,'key':'bid-request-123'}).status_code == 200
    assert client.get('/api/state', headers=oh).json()['lot']['leader'] == guest['member_id']
    assert client.get('/api/state', headers=headers(other,csrf)).json()['lot'] is None
    assert client.post('/api/room/pool', headers=oh, json={'kind':'all_time'}).status_code == 400
    assert client.post(f"/api/rooms/{owner['code']}/join", headers={'x-csrf-token':csrf}, json={'name':'Too late'}).status_code == 400
    assert client.post('/api/action/unsold', headers={**oh,'x-room-token':other['token']}, json={}).status_code == 403
    assert client.get('/api/state').json()['lot'] is None


def test_room_websockets_do_not_receive_other_rooms(client):
    a, csrf = create(client, 'A')
    b, _ = create(client, 'B')
    ah, bh = headers(a,csrf), headers(b,csrf)
    with client.websocket_connect('/ws?room='+a['code']) as wa, client.websocket_connect('/ws?room='+b['code']) as wb:
        assert set(wa.receive_json()['managers']) == {a['member_id']}
        assert set(wb.receive_json()['managers']) == {b['member_id']}
        wa.receive_json(); wb.receive_json()
        assert client.post('/api/room/pool', headers=ah, json={'kind':'country','country':'France'}).status_code == 200
        update=wa.receive_json()
        assert update['room_pool']['country'] == 'France'
        assert client.post('/api/room/pool', headers=bh, json={'kind':'country','country':'Brazil'}).status_code == 200
        update=wb.receive_json()
        assert update['room_pool']['country'] == 'Brazil'


def test_room_scheduler_settles_only_its_own_room(client):
    a, csrf = create(client,'A')
    b, _ = create(client,'B')
    ah=headers(a,csrf)
    client.post(f"/api/rooms/{a['code']}/join",headers={'x-csrf-token':csrf},json={'name':'Guest'})
    assert client.post('/api/action/draw',headers=ah,json={}).status_code == 200
    assert client.post('/api/action/nominate',headers=ah,json={'player_id':'current-0'}).status_code == 200
    with store.room_store().system_transaction(a['code']) as s:
        s['lot']['deadline'] = time.time() - 1
        s['settings']['auto_pool'] = False
    deadline=time.time()+4
    while time.time()<deadline:
        if client.get('/api/state',headers=ah).json()['lot']['status']=='unsold': break
        time.sleep(.1)
    assert client.get('/api/state',headers=ah).json()['lot']['status']=='unsold'
    assert client.get('/api/state',headers=headers(b,csrf)).json()['lot'] is None


def test_historical_league_pool_is_enforced_and_honestly_named(client):
    owner, csrf = create(client, 'Owner')
    oh = headers(owner, csrf)
    client.post(f"/api/rooms/{owner['code']}/join", headers={'x-csrf-token':csrf}, json={'name':'Guest'})
    info = client.get('/api/room/pools', headers=oh).json()
    assert 'La Liga' in info['historical_leagues']
    assert client.post('/api/room/pool', headers=oh, json={'kind':'historical_league','league':[]}).status_code == 400
    assert client.post('/api/room/pool', headers=oh, json={'kind':'historical_league','league':'La Liga'}).status_code == 200
    search = client.get('/api/players', headers=oh).json()
    assert search['total'] > 100
    assert client.post('/api/action/nominate', headers=oh, json={'player_id':'current-0'}).status_code == 200
    assert client.get('/api/state',headers=oh).json()['lot']['player_id'] == 'current-0'


def test_ucl_pool_enforced_through_room_search_queue_and_nomination(client):
    from app.player_pools import UCL_IDS
    owner, csrf = create(client, 'Owner')
    oh = headers(owner, csrf)
    client.post(f"/api/rooms/{owner['code']}/join", headers={'x-csrf-token': csrf}, json={'name': 'Guest'})
    assert client.post('/api/room/pool', headers=oh, json={'kind': 'ucl'}).status_code == 200
    info = client.get('/api/room/pools', headers=oh).json()
    assert info['readiness']['players'] == len(UCL_IDS)
    assert info['readiness']['goalkeepers'] == 27
    assert 'Incomplete' in info['readiness']['source']
    result = client.get('/api/players', headers=oh).json()
    assert result['total'] == len(UCL_IDS)
    assert client.post('/api/action/draw', headers=oh, json={'all': True}).status_code == 200
    for action in ('queue_add', 'nominate'):
        assert client.post('/api/action/' + action, headers=oh, json={'player_id': 'current-243'}).status_code == 400
    assert client.post('/api/action/queue_add', headers=oh, json={'player_id': 'current-9'}).status_code == 200
    assert client.post('/api/action/queue_next', headers=oh, json={}).status_code == 200
    assert client.get('/api/state', headers=oh).json()['lot']['player_id'] == 'current-9'


def test_dated_league_squad_pool_transfers_coverage_and_isolation(client):
    owner, csrf = create(client,'Owner')
    oh=headers(owner,csrf)
    other, _ = create(client,'Other')
    client.post(f"/api/rooms/{owner['code']}/join",headers={'x-csrf-token':csrf},json={'name':'Guest'})
    info=client.get('/api/room/pools',headers=oh).json()
    assert 'La Liga' in info['league_squads'] and 'Premier League' in info['league_squads']
    for bad in ({'kind':'league_squad','league':[]},{'kind':'league_squad','league':'Nope'}):
        assert client.post('/api/room/pool',headers=oh,json=bad).status_code==400
    assert client.post('/api/room/pool',headers=oh,json={'kind':'league_squad','league':'La Liga'}).status_code==200
    info=client.get('/api/room/pools',headers=oh).json()
    assert info['coverage']['matched']==info['readiness']['players']
    assert info['coverage']['unmatched']>0 and info['coverage']['unmatched_players']
    assert '25 Oct 2026' in info['readiness']['source'] and 'Non-commercial' in info['readiness']['source']
    p=client.get('/api/players',headers=oh,params={'q':'Bernardo Silva','club':'Real Madrid'}).json()['players'][0]
    assert p['id']=='current-54' and p['roster_club']=='Real Madrid' and p['club']=='Manchester City'
    assert client.get('/api/players/current-54',headers=oh).json()['roster_club']=='Real Madrid'
    assert client.get('/api/players/batch',headers=oh,params={'ids':'current-54'}).json()[0]['roster_club']=='Real Madrid'
    assert client.get('/api/players/current-54',headers=headers(other,csrf)).json()['roster_club'] is None
    assert client.post('/api/action/draw',headers=oh,json={'all':True}).status_code==200
    for action in ('queue_add','nominate'):
        assert client.post('/api/action/'+action,headers=oh,json={'player_id':'current-243'}).status_code==400
    assert client.post('/api/action/queue_add',headers=oh,json={'player_id':'current-54'}).status_code==200
    assert client.post('/api/action/queue_next',headers=oh,json={}).status_code==200
    assert client.get('/api/state',headers=oh).json()['lot']['player_id']=='current-54'


def test_ucl_extended_room_search_nomination_and_isolation(client):
    from app.player_pools import UCL_EXTENDED_PLAYERS
    owner, csrf = create(client, 'Owner')
    oh = headers(owner, csrf)
    other, _ = create(client, 'Other')
    client.post(f"/api/rooms/{owner['code']}/join", headers={'x-csrf-token':csrf}, json={'name':'Guest'})
    assert client.post('/api/room/pool', headers=oh, json={'kind':'ucl_extended','extra':1}).status_code == 400
    assert client.post('/api/room/pool', headers=oh, json={'kind':'ucl_extended'}).status_code == 200
    info = client.get('/api/room/pools',headers=oh).json()
    assert info['readiness']['players'] == len(UCL_EXTENDED_PLAYERS)
    assert info['coverage']['kind'] == 'ucl_extended'
    assert 'not a complete' in info['readiness']['source'].lower()
    search = client.get('/api/players',headers=oh,params={'q':'Bernardo Silva','club':'Real Madrid'}).json()
    assert search['players'][0]['roster_club'] == 'Real Madrid'
    assert client.get('/api/players/current-54',headers=oh).json()['club'] == 'Manchester City'
    assert client.get('/api/players/current-54',headers=headers(other,csrf)).json()['roster_club'] is None
    assert client.post('/api/action/draw', headers=oh, json={'all':True}).status_code == 200
    assert client.post('/api/action/queue_add',headers=oh,json={'player_id':'current-243'}).status_code == 400
    assert client.post('/api/action/queue_add',headers=oh,json={'player_id':'current-108'}).status_code == 200
    assert client.post('/api/action/queue_next',headers=oh,json={}).status_code == 200
    assert client.get('/api/state',headers=oh).json()['lot']['player_id'] == 'current-108'
