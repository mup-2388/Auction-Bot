import copy
import time
import pytest
from app.catalog import CATALOG
from app import domain as d, simulation as sim
from app.store import initial


def make_event():
    s=initial(); d.register(s,'1','Alice'); d.register(s,'2','Bob'); d.draw(s)
    return s


def test_bid_pause_sale_idempotency_and_reserve():
    s=make_event(); pid=next(iter(CATALOG)); d.nominate(s,pid); lot=s['lot']['id']
    with pytest.raises(d.RuleError): d.bid(s,'1',626,lot,'request-1')
    d.bid(s,'1',25,lot,'request-2'); before=s['lot']['deadline']
    d.bid(s,'1',25,lot,'request-2'); assert s['lot']['deadline']==before
    with pytest.raises(d.RuleError): d.bid(s,'1',30,lot,'request-2')
    d.bid(s,'2',30,lot,'request-3'); d.pause_lot(s)
    with pytest.raises(d.RuleError): d.bid(s,'1',31,lot,'request-4')
    remaining=s['lot']['remaining']; time.sleep(.01); d.resume_lot(s)
    assert abs((s['lot']['deadline']-time.time())-remaining)<.1
    d.settle(s); assert s['managers']['2']['budget']==970 and s['sold'][0]['player_id']==pid
    with pytest.raises(d.RuleError): d.settle(s)
    d.undo_sale(s,lot); assert s['managers']['2']['budget']==1000 and pid in s['unsold']


def test_goalkeeper_slots_enforced():
    s=make_event(); m=s['managers']['1']
    field=[p['id'] for p in CATALOG.values() if p['position']!='GK'][:15]
    m['players']=field[:14]; m['budget']=100
    with pytest.raises(d.RuleError): d.reserve_check(s,m,field[14],25)
    gk=next(p['id'] for p in CATALOG.values() if p['position']=='GK')
    d.reserve_check(s,m,gk,25)


def test_fixture_counts():
    s=initial()
    for i in range(32):d.register(s,str(i),f'Manager {i}')
    d.draw(s); d.league_fixtures(s,'league')
    assert len(s['fixtures'])==496
    assert all(sum(1 for f in s['fixtures'] if f['round']==r)==16 for r in range(1,32))


def test_simulation_substitution_and_determinism():
    s=make_event(); ids=list(CATALOG); gks=[p['id'] for p in CATALOG.values() if p['position']=='GK'][:4]; field=[p['id'] for p in CATALOG.values() if p['position']!='GK'][:30]
    for i,uid in enumerate(['1','2']):
        m=s['managers'][uid]; m['players']=[gks[i],gks[i+2]]+field[i*14:i*14+14]; m['lineup']=[m['players'][0]]+m['players'][2:12]
    d.league_fixtures(s,'league'); sim.start(s,s['fixtures'][0]['id']); m=s['match']; uid=m['home']; off=m['lineups'][uid][1]; on=m['bench'][uid][0]
    sim.request_sub(s,uid,off,on); sim.apply_subs(m)
    assert m['subs'][uid]==1 and on in m['lineups'][uid] and off not in m['lineups'][uid]
    a=copy.deepcopy(s); b=copy.deepcopy(s)
    for _ in range(90):sim.step(a);sim.step(b)
    assert a['match']['score']==b['match']['score'] and a['match']['events']==b['match']['events']
    assert a['fixtures'][0]['status']=='finished'
    assert a['match']['stats'][uid]['goals'] in a['match']['score']


def test_simultaneous_bids_have_one_winner():
    from concurrent.futures import ThreadPoolExecutor
    from app import store
    store.setup()
    with store.transaction() as s:
        s.clear();s.update(initial())
        for i in range(32):d.register(s,str(i),f'Manager {i}')
        d.draw(s);d.nominate(s,next(iter(CATALOG)))
        lot=s['lot']['id']
    def place(i):
        try:
            with store.transaction() as s:d.bid(s,str(i),25,lot,f'request-{i:08}')
            return True
        except d.RuleError:return False
    with ThreadPoolExecutor(max_workers=32) as pool: results=list(pool.map(place,range(32)))
    assert sum(results)==1
    assert len(store.read()['lot']['bids'])==1


def test_fill_preview_and_undo():
    s=make_event(); preview=d.fill_plan(s)
    assert len(preview)==2 and all(len(x['players'])==16 for x in preview)
    result=d.fill_apply(s,s['version']); assert all(len(m['players'])==16 for m in s['managers'].values())
    d.fill_undo(s,result['fill_id']);assert all(not m['players'] and m['budget']==1000 for m in s['managers'].values())


def test_private_tactics_are_hidden_during_live_match():
    from app.main import snapshot
    s=make_event(); s['match']={'status':'live','tactics':{'1':{'style':'counter'}}}
    public=snapshot(s)
    assert 'tactics' not in public['match']
    assert all('tactics' not in m for m in public['managers'].values())


def test_queued_lot_advances_once_and_transition_can_pause(monkeypatch):
    clock=[1000.0]
    monkeypatch.setattr(d,'now',lambda:clock[0])
    s=make_event(); ids=list(CATALOG); s['queue']=[ids[1],ids[2]]
    d.nominate(s,ids[0]); d.bid(s,'1',25,s['lot']['id'],'queued-request')
    first=s['lot']['id']; d.settle(s)
    assert s['next_at']==1008 and s['lot']['status']=='sold'
    clock[0]=1003; d.pause_lot(s)
    assert s['queue_paused'] and s['next_at'] is None and s['queue_remaining']==5
    clock[0]=1100; assert not d.advance_queue(s)
    d.resume_lot(s); assert s['next_at']==1105
    clock[0]=1105; assert d.advance_queue(s)
    assert s['lot']['player_id']==ids[1] and s['lot']['id']!=first
    assert s['queue']==[ids[2]] and not d.advance_queue(s)
    assert len(s['sold'])==1


def test_empty_queue_does_not_pick_random_next_player():
    s=make_event(); pid=next(iter(CATALOG)); d.nominate(s,pid); d.settle(s)
    assert s['next_at'] is None and not d.advance_queue(s)
    assert s['lot']['player_id']==pid and s['lot']['status']=='unsold'


def test_force_fill_never_assigns_players_waiting_in_queue():
    s=make_event(); low=next(p['id'] for p in CATALOG.values() if p['ovr']<=70)
    s['queue']=[low]
    assert all(low not in item['players'] for item in d.fill_plan(s))


def test_face_proxy_only_uses_trusted_catalog_urls(monkeypatch):
    from app import faces
    pid=next(pid for pid,p in CATALOG.items() if p.get('face'))
    urls=faces.face_urls(pid)
    assert urls and all(url.startswith('https://cdn.sofifa.net/players/') for url in urls)
    monkeypatch.setitem(CATALOG[pid], 'face', 'https://example.com/image.png')
    assert faces.face_urls(pid)==[]


@pytest.mark.asyncio
async def test_face_proxy_falls_back_and_caches(monkeypatch):
    import httpx
    from app import faces
    pid=next(pid for pid,p in CATALOG.items() if p.get('face'))
    faces._cache.clear(); requested=[]
    def handle(request):
        requested.append(str(request.url))
        if len(requested)==1:return httpx.Response(404)
        return httpx.Response(200,content=b'\x89PNG\r\n\x1a\nmock-image')
    original=httpx.AsyncClient
    monkeypatch.setattr(faces.httpx,'AsyncClient',lambda **kw: original(transport=httpx.MockTransport(handle),**kw))
    assert await faces.get_face(pid)==b'\x89PNG\r\n\x1a\nmock-image'
    assert len(requested)==2
    assert await faces.get_face(pid)==b'\x89PNG\r\n\x1a\nmock-image'
    assert len(requested)==2
    faces._cache.clear()
