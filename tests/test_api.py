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
