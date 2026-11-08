import os
os.environ['DEMO_MODE']='true'
os.environ['COOKIE_SECURE']='false'
os.environ['DATABASE_URL']='sqlite:///./test-auction.db'
os.environ['ADMIN_IDS']='1'
from pathlib import Path
Path('test-auction.db').unlink(missing_ok=True)
from fastapi.testclient import TestClient
from app.main import app


def test_auth_csrf_and_public_state():
    with TestClient(app) as c:
        assert c.get('/api/state').status_code==200
        assert c.post('/api/action/draw',json={}).status_code==403
        assert c.post('/auth/demo/1').status_code==200
        csrf=c.get('/api/me').json()['csrf']
        assert c.post('/api/action/register',headers={'x-csrf-token':csrf},json={'user_id':'123456789','name':'Test manager'}).status_code==200
        assert c.get('/api/state').json()['managers']['123456789']['name']=='Test manager'
        c.post('/auth/demo/2'); csrf=c.get('/api/me').json()['csrf']
        assert c.post('/api/action/draw',headers={'x-csrf-token':csrf},json={}).status_code==403


def test_catalog_batch_limit_and_snapshots():
    with TestClient(app) as c:
        r=c.get('/api/players/batch',params={'ids':'current-0,current-1'})
        assert r.status_code==200 and len(r.json())==2
        assert 'all_stats' not in r.json()[0]
        assert c.get('/api/players/current-0').json()['all_stats']
        assert c.get('/api/players/batch',params={'ids':','.join(['current-0']*101)}).status_code==400


def test_face_endpoint_redirect_and_safe_fallback(monkeypatch):
    monkeypatch.setenv('FACE_PUBLIC_BASE_URL', 'https://faces.example.com/faces')
    monkeypatch.delenv('ICON_FACE_PUBLIC_BASE_URL', raising=False)
    with TestClient(app) as c:
        r=c.get('/api/faces/current-0', follow_redirects=False)
        assert r.status_code==307
        assert r.headers['location']=='https://faces.example.com/faces/current-110718.png'
        assert c.get('/api/players/current-0').json()['face']==r.headers['location']
        r=c.get('/api/faces/icon-0', follow_redirects=False)
        assert r.status_code==307 and r.headers['location']=='https://ik.imagekit.io/Mumu/auction-bot-icons/icon-2453.png'
        assert c.get('/api/players/icon-0').json()['face']==r.headers['location']
        r=c.get('/api/faces/icon-46')  # Held for more review.
        assert r.status_code==200 and r.headers['content-type']=='image/png'
        assert r.content.startswith(b'\x89PNG')
        assert c.get('/api/players/icon-46').json()['face']==''
        assert c.get('/api/faces/unknown').status_code==404
        monkeypatch.setenv('FACE_PUBLIC_BASE_URL', 'off')
        assert c.get('/api/faces/current-0').content.startswith(b'\x89PNG')


def test_imagekit_defaults_reach_search_detail_and_batch(monkeypatch):
    monkeypatch.delenv('FACE_PUBLIC_BASE_URL', raising=False)
    monkeypatch.delenv('R2_PUBLIC_BASE_URL', raising=False)
    monkeypatch.delenv('FACE_FALLBACK_BASE_URL', raising=False)
    monkeypatch.delenv('ICON_FACE_PUBLIC_BASE_URL', raising=False)
    expected='https://ik.imagekit.io/Mumu/auction-bot-cutouts/current-110718.png'
    fallback='https://ik.imagekit.io/Mumu/auction-bot-faces/current-110718.png'
    with TestClient(app) as c:
        assert c.get('/api/players/current-0').json()['face'] == expected
        batch=c.get('/api/players/batch',params={'ids':'current-0,icon-0'}).json()
        assert [p['face'] for p in batch] == [expected, 'https://ik.imagekit.io/Mumu/auction-bot-icons/icon-2453.png']
        assert [p['face_fallback'] for p in batch] == [fallback, '']
        assert c.get('/api/players/current-0').json()['face_fallback'] == fallback
        search=c.get('/api/players',params={'q':'Mbappé'}).json()
        assert next(p for p in search['players'] if p['id']=='current-0')['face'] == expected
        assert c.get('/api/faces/current-0',follow_redirects=False).headers['location'] == expected


def test_main_demo_seed_replaces_only_recognized_demo(tmp_path):
    import json, sqlite3, subprocess, sys
    db=tmp_path/'preview.db'
    env={**os.environ, 'DATABASE_URL':f'sqlite:///{db}', 'DEMO_MODE':'true', 'ENVIRONMENT':'development'}
    cmd=[sys.executable,'-m','scripts.seed_demo']
    # Model the old four-team seed without touching any real database.
    old={'managers':{str(i):{'name':name} for i,name in enumerate(['Aarav','Zain','Maya','Rohan'],1)},
         'activity':[{'text':'Demo event: data is fictional and can be reset.'}]}
    with sqlite3.connect(db) as con:
        con.execute('CREATE TABLE event_state (id INTEGER PRIMARY KEY, data TEXT NOT NULL)')
        con.execute('INSERT INTO event_state VALUES (1, ?)',(json.dumps(old),))
    before=db.read_bytes()
    assert subprocess.run(cmd,env=env,capture_output=True).returncode!=0 and db.read_bytes()==before
    subprocess.run(cmd+['--reset'],env=env,check=True,capture_output=True)
    with sqlite3.connect(db) as con:s=json.loads(con.execute('select data from event_state where id=1').fetchone()[0])
    assert s['demo_seed']=='full-32-v1' and len(s['managers'])==32 and len(s['fixtures'])==496
    assert all(len(m['players'])==16 and len(m['lineup'])==11 for m in s['managers'].values())
    # A reset also works for the new demo, but cannot modify an unrecognized event.
    subprocess.run(cmd+['--reset'],env=env,check=True,capture_output=True)
    with sqlite3.connect(db) as con:
        s['managers']['real-id']={'name':'A real manager'}
        con.execute('UPDATE event_state SET data=? WHERE id=1',(json.dumps(s),))
    before=db.read_bytes()
    assert subprocess.run(cmd+['--reset'],env=env,capture_output=True).returncode!=0 and db.read_bytes()==before
    assert subprocess.run(cmd+['--reset'],env={**env,'ENVIRONMENT':'production'},capture_output=True).returncode!=0


def test_main_demo_seed_creates_new_file_even_with_reset_flag(tmp_path):
    import subprocess, sys, sqlite3, json
    db=tmp_path/'new.db';env={**os.environ,'DATABASE_URL':f'sqlite:///{db}','DEMO_MODE':'true','ENVIRONMENT':'development'}
    subprocess.run([sys.executable,'-m','scripts.seed_demo','--reset'],env=env,check=True,capture_output=True)
    with sqlite3.connect(db) as con: s=json.loads(con.execute('SELECT data FROM event_state').fetchone()[0])
    assert len(s['managers'])==32


def test_frontend_assets_are_fingerprinted_and_revalidated():
    import hashlib, re
    from pathlib import Path
    with TestClient(app) as c:
        response=c.get('/')
        assert response.status_code==200
        assert response.headers['cache-control']=='no-store'
        html=response.text
        for name in ('style.css','dot-field.js','rework.js','app.js'):
            digest=hashlib.sha256((Path('static')/name).read_bytes()).hexdigest()[:16]
            url=f'/static/{name}?v={digest}'
            assert url in html
            asset=c.get(url)
            assert asset.status_code==200 and asset.headers['cache-control']=='no-cache'
            assert b'__ASSET_' not in asset.content
        assert not re.search(r'__ASSET_[A-Z_]+__', html)
        old_url=c.get('/static/style.css')
        assert old_url.headers['cache-control']=='no-cache'
        not_modified=c.get('/static/style.css',headers={'if-none-match':old_url.headers['etag']})
        assert not_modified.status_code==304 and not_modified.headers['cache-control']=='no-cache'


def test_watchlist_is_private_to_registered_manager():
    with TestClient(app) as c:
        assert c.get('/api/my-watchlist').status_code==401
        c.post('/auth/demo/1'); csrf=c.get('/api/me').json()['csrf']
        c.post('/api/action/register',headers={'x-csrf-token':csrf},json={'user_id':'1','name':'One'})
        c.post('/api/action/register',headers={'x-csrf-token':csrf},json={'user_id':'2','name':'Two'})
        assert c.post('/api/action/watch',headers={'x-csrf-token':csrf},json={'player_id':'current-0'}).status_code==200
        result=c.get('/api/my-watchlist');assert result.json()==['current-0'] and result.headers['cache-control']=='no-store' and result.headers['x-watchlist-owner']=='1'
        assert 'watchlist' not in c.get('/api/state').json()['managers']['1']
        c.post('/auth/demo/2');assert c.get('/api/my-watchlist').json()==[]


def test_player_filters_use_event_status_and_catalog_attributes():
    from app import store, domain as d
    with TestClient(app) as c:
        with store.transaction() as s:
            s.clear();s.update(store.initial());d.register(s,'1','One');s['managers']['1']['club']='Arsenal'
            s['sold']=[{'player_id':'current-0','manager_id':'1','price':25,'at':0,'lot_id':'sale-1'}];s['unsold']=['current-1']
        def ids(**params): return [p['id'] for p in c.get('/api/players',params=params).json()['players']]
        assert 'current-0' in ids(q='Mbappé',status='sold')
        assert 'current-0' not in ids(q='Mbappé',status='available')
        assert 'current-1' in ids(q='Vinícius',status='skipped')
        assert 'current-0' in ids(nation='France',position='FWD',club='Madrid',min_ovr=85,max_age=30)
        assert 'current-0' not in ids(nation='France',position='GK',club='Madrid')
        assert 'France' in c.get('/api/players').json()['nations']
        assert c.get('/api/players',params={'status':'bogus'}).status_code==400


def test_full_demo_is_complete_and_refuses_overwrite(tmp_path):
    import json, sqlite3, subprocess, sys
    db=tmp_path/'full-demo.db';env={**os.environ,'DEMO_MODE':'true'}
    cmd=[sys.executable,'-m','scripts.seed_full_demo','--db',str(db)]
    subprocess.run(cmd,env=env,check=True,capture_output=True)
    before=db.read_bytes()
    with sqlite3.connect(db) as connection:s=json.loads(connection.execute('select data from event_state where id=1').fetchone()[0])
    assert len(s['managers'])==32 and len(s['sold'])==512 and len(s['fixtures'])==496
    assert len({pid for m in s['managers'].values() for pid in m['players']})==512
    assert all(len(m['players'])==16 and len(m['lineup'])==11 and m['budget']==600 for m in s['managers'].values())
    from app.domain import is_gk
    assert all(sum(is_gk(pid) for pid in m['players'])==2 for m in s['managers'].values())
    assert subprocess.run(cmd,env=env,capture_output=True).returncode!=0 and db.read_bytes()==before


def test_watchlist_explicit_selection_is_private_idempotent_and_validated():
    from app import store, domain as d
    with TestClient(app) as c:
        with store.transaction() as s:
            s.clear();s.update(store.initial());d.register(s,'1','One');d.register(s,'2','Two')
        assert c.get('/notification-worker.js').status_code==200
        worker=c.get('/notification-worker.js')
        assert 'javascript' in worker.headers['content-type'] and worker.headers['service-worker-allowed']=='/' and worker.headers['cache-control']=='no-cache'
        assert c.post('/api/action/watch',json={'player_id':'current-0','enabled':True}).status_code==403
        c.post('/auth/demo/1');csrf=c.get('/api/me').json()['csrf'];headers={'x-csrf-token':csrf}
        add={'player_id':'current-0','enabled':True}
        assert c.post('/api/action/watch',headers=headers,json=add).status_code==200
        assert c.post('/api/action/watch',headers=headers,json=add).status_code==200
        assert c.get('/api/my-watchlist').json()==['current-0']
        assert c.post('/api/action/watch',headers=headers,json={'player_id':'current-0','enabled':'true'}).status_code==400
        assert c.get('/api/my-watchlist').json()==['current-0']
        assert c.post('/api/action/watch',headers=headers,json={'player_id':'missing','enabled':True}).status_code==400
        assert all('watchlist' not in m for m in c.get('/api/state').json()['managers'].values())
        c.post('/auth/demo/2');assert c.get('/api/my-watchlist').json()==[]
        c.post('/auth/demo/1');csrf=c.get('/api/me').json()['csrf'];headers={'x-csrf-token':csrf}
        assert c.post('/api/action/watch',headers=headers,json={'player_id':'current-0','enabled':False}).status_code==200
        assert c.post('/api/action/watch',headers=headers,json={'player_id':'current-0','enabled':False}).status_code==200
        assert c.get('/api/my-watchlist').json()==[]
        # Existing Discord clients may still use the original toggle form.
        assert c.post('/api/action/watch',headers=headers,json={'player_id':'current-0'}).status_code==200
        assert c.get('/api/my-watchlist').json()==['current-0']


def test_presence_tickets_are_session_bound_and_distinct_tabs_are_deduplicated(monkeypatch):
    import time
    from itsdangerous.timed import TimestampSigner
    from app import main, store, domain
    from fastapi import HTTPException
    with TestClient(app) as c:
        with store.transaction() as s:
            s.clear();s.update(store.initial());domain.register(s,'1','One');domain.register(s,'2','Two')
        guest=c.get('/api/presence/heartbeat')
        assert guest.status_code==200 and guest.json()['ticket'] is None
        assert guest.headers['cache-control']=='no-store'
        c.post('/auth/demo/99');assert c.get('/api/presence/heartbeat').json()['ticket'] is None
        c.post('/auth/demo/1');heartbeat=c.get('/api/presence/heartbeat').json()
        ticket=heartbeat['ticket'];csrf=heartbeat['csrf'];assert ticket and heartbeat['user_id']=='1'
        with monkeypatch.context() as patch:
            patch.setattr(TimestampSigner,'get_timestamp',lambda self:int(time.time())-120)
            expired=main.PRESENCE_SIGNER.dumps({'uid':'1','csrf':csrf})
        class Socket:
            def __init__(self,uid,token):
                self.session={'user':{'id':uid},'csrf':token};self.messages=[];self.closed=False
            async def send_json(self,data): self.messages.append(data)
            async def close(self,code=1000): self.closed=True
        async def exercise():
            a=Socket('1',csrf);another=Socket('1',csrf);other_session=Socket('1','other-csrf');spoof=Socket('2','other-csrf')
            sockets=[a,another,other_session,spoof]
            main.connections.update(sockets);main.presence_capable.update(sockets)
            try:
                await main.refresh_presence(spoof,ticket);await main.refresh_presence(other_session,ticket)
                assert not main.presence_sockets
                await main.refresh_presence(a,expired);assert a not in main.presence_sockets
                await main.refresh_presence(a,ticket);await main.refresh_presence(another,ticket)
                assert sorted(set(main.presence_sockets.values()))==['1']
                assert spoof.messages[-1]=={'type':'presence','online':['1']}
                second_ticket=main.PRESENCE_SIGNER.dumps({'uid':'1','csrf':'other-csrf'})
                await main.refresh_presence(other_session,second_ticket)
                # Logout only removes the matching browser session, not a separate login.
                await main.revoke_presence_session(csrf)
                assert a.closed and another.closed and not other_session.closed
                assert list(main.presence_sockets.values())==['1']
                async def no_membership(_): raise HTTPException(403)
                monkeypatch.setattr(main,'current_user',no_membership)
                await main.refresh_presence(other_session,second_ticket)
                assert not main.presence_sockets
                assert spoof.messages[-1]=={'type':'presence','online':[]}
            finally:
                for ws in sockets:
                    main.connections.discard(ws);main.presence_capable.discard(ws);main.presence_sockets.pop(ws,None);main.presence_verified_at.pop(ws,None)
        c.portal.call(exercise)


def test_presence_websocket_is_compatible_with_older_open_tabs():
    from app import main
    with TestClient(app) as c:
        with c.websocket_connect('/ws') as ws:
            first=ws.receive_json();presence=ws.receive_json()
            assert 'version' in first and 'managers' in first
            assert presence['type']=='presence' and 'version' in presence and 'managers' in presence
            assert presence['online']==[]
            ws.send_text('ping')  # A pre-presence client remains supported.
        assert not main.presence_sockets


def test_presence_concurrent_updates_are_broadcast_in_order():
    import asyncio
    from app import main, store, domain
    with TestClient(app) as c:
        with store.transaction() as s:
            s.clear();s.update(store.initial());domain.register(s,'1','One');domain.register(s,'2','Two')
        class Socket:
            def __init__(self,uid): self.session={'user':{'id':uid},'csrf':'token-'+uid};self.messages=[]
            async def send_json(self,data):
                await asyncio.sleep(.01 if data['online']==['1'] else 0)
                self.messages.append(data)
        async def exercise():
            a,b=Socket('1'),Socket('2');sockets=[a,b]
            main.connections.update(sockets);main.presence_capable.update(sockets)
            try:
                t1=main.PRESENCE_SIGNER.dumps({'uid':'1','csrf':'token-1'})
                t2=main.PRESENCE_SIGNER.dumps({'uid':'2','csrf':'token-2'})
                await asyncio.gather(main.refresh_presence(a,t1),main.refresh_presence(b,t2))
                assert a.messages[-1]['online']==['1','2'] and b.messages[-1]['online']==['1','2']
            finally:
                for ws in sockets:
                    main.connections.discard(ws);main.presence_capable.discard(ws);main.presence_sockets.pop(ws,None);main.presence_verified_at.pop(ws,None)
        c.portal.call(exercise)


def test_presence_expires_even_if_socket_only_sends_pings(monkeypatch):
    import asyncio, json
    from app import main, store, domain
    with TestClient(app) as c:
        with store.transaction() as s:
            s.clear();s.update(store.initial());domain.register(s,'1','One')
        monkeypatch.setattr(main,'PRESENCE_TIMEOUT',.15)
        class Socket:
            def __init__(self):
                self.session={'user':{'id':'1'},'csrf':'valid-session'};self.inbox=asyncio.Queue();self.messages=[]
            async def accept(self): pass
            async def receive_text(self): return await self.inbox.get()
            async def send_json(self,data): self.messages.append(data)
            async def close(self,code=1000): pass
        async def exercise():
            ws=Socket();task=asyncio.create_task(main.websocket(ws))
            try:
                await ws.inbox.put('presence-v1')
                token=main.PRESENCE_SIGNER.dumps({'uid':'1','csrf':'valid-session'})
                await ws.inbox.put(json.dumps({'type':'presence-v1','ticket':token}))
                async def wait_online():
                    while ws not in main.presence_sockets: await asyncio.sleep(.005)
                await asyncio.wait_for(wait_online(),1)
                for _ in range(8):
                    await asyncio.sleep(.03);await ws.inbox.put('ping')
                assert ws not in main.presence_sockets
                assert any(x.get('type')=='presence' and x.get('online')==[] for x in ws.messages)
            finally:
                task.cancel();await asyncio.gather(task,return_exceptions=True)
        c.portal.call(exercise)
