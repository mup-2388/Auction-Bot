import time

from fastapi.testclient import TestClient
from sqlalchemy import create_engine

from app import store, domain
from app.catalog import CATALOG
from app.main import app


def test_room_quick_sim_stays_in_room_and_saves_report(tmp_path, monkeypatch):
    engine=create_engine(f'sqlite:///{tmp_path / "rooms.db"}',connect_args={'check_same_thread':False})
    monkeypatch.setattr(store, 'engine', engine)
    with TestClient(app) as c:
        csrf=c.get('/api/rooms/bootstrap').json()['csrf']
        owner=c.post('/api/rooms',headers={'x-csrf-token':csrf},json={'name':'Owner'}).json()
        guest=c.post(f"/api/rooms/{owner['code']}/join",headers={'x-csrf-token':csrf},json={'name':'Guest'}).json()
        other=c.post('/api/rooms',headers={'x-csrf-token':csrf},json={'name':'Other'}).json()
        h={'x-room-code':owner['code'],'x-room-token':owner['token'],'x-csrf-token':csrf}
        gks=[p['id'] for p in CATALOG.values() if p['position']=='GK'][:4]
        field=[p['id'] for p in CATALOG.values() if p['position']!='GK'][:28]
        with store.room_store().system_transaction(owner['code']) as s:
            for i,uid in enumerate((owner['member_id'],guest['member_id'])):
                m=s['managers'][uid]; m['club']=('Arsenal','Chelsea')[i]
                m['players']=[gks[i],gks[i+2]]+field[i*14:i*14+14]
                m['lineup']=[m['players'][0]]+m['players'][2:12]
            domain.league_fixtures(s,'league')
            fixture=s['fixtures'][0]['id']
        result=c.post('/api/action/quick_sim',headers=h,json={'fixture_id':fixture})
        assert result.status_code==200,result.text
        deadline=time.monotonic()+30
        while time.monotonic()<deadline:
            state=c.get('/api/state',headers=h).json()
            if state['match']['status']=='finished': break
            time.sleep(.05)
        assert state['match']['status']=='finished'
        assert c.get('/api/matches/'+fixture,headers=h).status_code==200
        assert c.get('/api/state',headers={'x-room-code':other['code']}).json()['match'] is None
        assert c.get('/api/state').json()['match'] is None
    engine.dispose()
