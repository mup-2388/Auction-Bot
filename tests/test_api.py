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


def test_face_endpoint_returns_safe_fallback(monkeypatch):
    from app import faces
    async def unavailable(_): return None
    monkeypatch.setattr(faces,'get_face',unavailable)
    with TestClient(app) as c:
        r=c.get('/api/faces/current-0')
        assert r.status_code==200 and r.headers['content-type']=='image/png'
        assert r.content.startswith(b'\x89PNG')
        assert c.get('/api/faces/unknown').status_code==404


def test_demo_seed_has_lineups_and_a_queue(tmp_path):
    import json, sqlite3, subprocess, sys
    db=tmp_path/'demo.db'
    env={**os.environ, 'DATABASE_URL':f'sqlite:///{db}', 'DEMO_MODE':'true'}
    subprocess.run([sys.executable,'-m','scripts.seed_demo'],env=env,check=True,capture_output=True)
    with sqlite3.connect(db) as connection:
        s=json.loads(connection.execute('select data from event_state where id=1').fetchone()[0])
    assert s['lot']['status']=='paused' and len(s['queue'])==7
    assert all(len(m['players'])==13 and len(m['lineup'])==11 for m in s['managers'].values())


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
        result=c.get('/api/my-watchlist');assert result.json()==['current-0'] and result.headers['cache-control']=='no-store'
        assert 'watchlist' not in c.get('/api/state').json()['managers']['1']
        c.post('/auth/demo/2');assert c.get('/api/my-watchlist').json()==[]
