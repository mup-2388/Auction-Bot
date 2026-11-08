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
    for _ in range(220):
        sim.step(a);sim.step(b)
        if a['match']['status']=='finished':break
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
    assert s['next_at']==1003 and s['lot']['status']=='sold'
    clock[0]=1001; d.pause_lot(s)
    assert s['queue_paused'] and s['next_at'] is None and s['queue_remaining']==2
    clock[0]=1100; assert not d.advance_queue(s)
    d.resume_lot(s); assert s['next_at']==1102
    clock[0]=1102; assert d.advance_queue(s)
    assert s['lot']['player_id']==ids[1] and s['lot']['id']!=first
    assert s['queue']==[ids[2]] and not d.advance_queue(s)
    assert len(s['sold'])==1


def test_empty_queue_advances_catalog_without_repeating_unsold(monkeypatch):
    clock=[1000.0]; monkeypatch.setattr(d,'now',lambda:clock[0])
    s=make_event(); pid=next(iter(CATALOG)); d.nominate(s,pid); d.settle(s)
    assert s['next_at']==1003 and pid in s['unsold']
    clock[0]=1003; assert d.advance_queue(s)
    assert s['lot']['player_id']!=pid and s['lot']['status']=='live'


def test_catalog_stops_only_when_no_manager_can_buy(monkeypatch):
    clock=[1000.0]; monkeypatch.setattr(d,'now',lambda:clock[0])
    s=make_event(); pid=next(iter(CATALOG)); d.nominate(s,pid); d.settle(s)
    for m in s['managers'].values(): m['budget']=0
    clock[0]=1003; assert not d.advance_queue(s)
    assert s['next_at'] is None and 'No eligible' in s['auction_end_reason']
    s['managers']['1']['budget']=1000; d.resume_lot(s)
    clock[0]=1006; assert d.advance_queue(s)


@pytest.mark.parametrize('with_bid', [True, False])
def test_final_queued_lot_preserves_result_and_allows_new_nomination(monkeypatch, with_bid):
    clock=[1000.0]; monkeypatch.setattr(d,'now',lambda:clock[0])
    s=make_event(); s['settings']['auto_pool']=False
    first,second=list(CATALOG)[:2]; s['queue']=[first]
    d.nominate(s,first); lot_id=s['lot']['id']
    if with_bid: d.bid(s,'1',25,lot_id,'final-lot-request')
    d.settle(s)
    assert s['lot']['status']==('sold' if with_bid else 'unsold')
    assert s['queue']==[] and s['next_at'] is None and not s['queue_paused']
    assert (first in s['managers']['1']['players'])==with_bid
    assert (first in s['unsold'])!=with_bid
    s['auction_end_reason']='Old stop reason'
    d.nominate(s,second)
    assert s['lot']['status']=='live' and s['lot']['player_id']==second
    assert s['auction_end_reason'] is None
    if with_bid:
        d.undo_sale(s,lot_id)
        assert first not in s['managers']['1']['players'] and first in s['unsold']


def test_one_full_team_does_not_stop_automatic_lots(monkeypatch):
    clock=[1000.0]; monkeypatch.setattr(d,'now',lambda:clock[0])
    s=make_event(); s['managers']['1']['players']=list(CATALOG)[:16]
    pid=list(CATALOG)[20]; d.nominate(s,pid);d.settle(s)
    clock[0]=1003; assert d.advance_queue(s)
    assert s['lot']['player_id'] not in [pid]


def test_force_fill_never_assigns_players_waiting_in_queue():
    s=make_event(); low=next(p['id'] for p in CATALOG.values() if p['ovr']<=70)
    s['queue']=[low]
    assert all(low not in item['players'] for item in d.fill_plan(s))


def test_faces_use_stable_keys_and_safe_config(monkeypatch):
    from app.catalog import face_url, public_player
    monkeypatch.delenv('FACE_FALLBACK_BASE_URL', raising=False)
    monkeypatch.delenv('ICON_FACE_PUBLIC_BASE_URL', raising=False)
    monkeypatch.setenv('FACE_PUBLIC_BASE_URL', 'https://faces.example.com/faces/')
    assert face_url('current-0') == 'https://faces.example.com/faces/current-110718.png'
    assert public_player('current-0')['face'] == face_url('current-0')
    assert public_player('current-0')['face_fallback'] == ''
    icon_faces = [face_url(pid) for pid, player in CATALOG.items() if player['era'] == 'icon' and player['face_key']]
    assert icon_faces and all(url.startswith('https://ik.imagekit.io/Mumu/auction-bot-icons/icon-') for url in icon_faces)
    assert face_url('unknown') == ''
    for bad in ('http://faces.example.com', 'https://127.0.0.1', 'https://user:pass@example.com',
                'https://abc.r2.cloudflarestorage.com', 'https://faces.example.com/../x',
                'https://faces.example.com?secret=x', 'https://localhost'):
        monkeypatch.setenv('FACE_PUBLIC_BASE_URL', bad)
        assert face_url('current-0') == ''
    monkeypatch.delenv('FACE_PUBLIC_BASE_URL')
    monkeypatch.delenv('R2_PUBLIC_BASE_URL', raising=False)
    assert face_url('current-0') == 'https://ik.imagekit.io/Mumu/auction-bot-cutouts/current-110718.png'
    assert public_player('current-0')['face_fallback'] == 'https://ik.imagekit.io/Mumu/auction-bot-faces/current-110718.png'
    assert public_player('icon-0')['face_fallback'] == ''
    monkeypatch.setenv('FACE_FALLBACK_BASE_URL', 'off')
    assert public_player('current-0')['face_fallback'] == ''
    monkeypatch.delenv('FACE_FALLBACK_BASE_URL')
    monkeypatch.setenv('FACE_PUBLIC_BASE_URL', 'off')
    assert face_url('current-0') == ''
    assert public_player('current-0')['face_fallback'] == ''
    monkeypatch.setenv('FACE_PUBLIC_BASE_URL', 'https://ik.imagekit.io/account123/auction-bot-faces')
    assert face_url('current-0') == 'https://ik.imagekit.io/account123/auction-bot-faces/current-110718.png'
    monkeypatch.delenv('FACE_PUBLIC_BASE_URL')
    monkeypatch.setenv('R2_PUBLIC_BASE_URL', 'https://faces.example.com/faces')
    assert face_url('current-0') == 'https://faces.example.com/faces/current-110718.png'


def test_lineup_after_fixtures_and_during_someone_elses_match():
    s=make_event();d.register(s,'3','Carol');d.draw(s)
    gks=[p['id'] for p in CATALOG.values() if p['position']=='GK'][:2]
    field=[p['id'] for p in CATALOG.values() if p['position']!='GK'][:14]
    m=s['managers']['3'];m['players']=gks+field;lineup=[gks[0]]+field[:10]
    d.league_fixtures(s,'league')
    d.save_lineup(s,'3',m['formation'],lineup,m['tactics'])
    s['match']={'status':'live','home':'1','away':'2'}
    d.save_lineup(s,'3',m['formation'],lineup,m['tactics'])
    s['match']['away']='3'
    with pytest.raises(d.RuleError,match='locked'):d.save_lineup(s,'3',m['formation'],lineup,m['tactics'])


def test_match_events_drive_stats_and_visuals():
    s=make_event();gks=[p['id'] for p in CATALOG.values() if p['position']=='GK'][:4]
    field=[p['id'] for p in CATALOG.values() if p['position']!='GK'][:28]
    for i,uid in enumerate(['1','2']):
        m=s['managers'][uid];m['players']=[gks[i],gks[i+2]]+field[i*14:i*14+14];m['lineup']=[gks[i]]+field[i*14:i*14+10]
    d.league_fixtures(s,'league');sim.start(s,s['fixtures'][0]['id']);kinds=set();penalty=False
    # Historical event-first matches must remain resumable after deployment.
    s['match']['engine_version']='0.2'
    for seed in range(30):
        sample=copy.deepcopy(s);sample['match']['seed']=seed
        for _ in range(91):
            if not sim.step(sample): break
        match=sample['match'];kinds.update(e['type'] for e in match['events'])
        penalty|=any(e.get('set_piece')=='penalty' for e in match['events'])
        for uid in ('1','2'):
            shots=[e for e in match['events'] if e['team']==uid and e['type'] in ('shot','goal','save','catch')]
            stats=match['stats'][uid]
            assert stats['shots']==len(shots)
            assert stats['goals']==sum(e['type']=='goal' for e in shots)
            assert stats['on_target']==sum(e['type'] in ('goal','save','catch') for e in shots)
            assert abs(stats['xg']-sum(e['xg'] for e in shots))<.002
            assert abs(stats['xa']-sum(e['xg'] for e in shots if e.get('assist')))<.002
            assert stats['completed_passes']<=stats['passes']
        assert sum(match['stats'][uid]['possession_ticks'] for uid in ('1','2'))==match['minute']
        for e in match['events']:
            if 'visual' in e:
                v=e['visual'];assert len(v['players']['1'])==len(v['players']['2'])==11
                assert all(len(point)==2 and all(-.02<=n<=1.02 for n in point) for point in [v['from'],v['to']])
    assert {'pass','tackle','out','throw_in','corner','free_kick','catch','save','shot','goal'}<=kinds
    assert penalty


def test_cannot_start_future_matchday():
    s=initial()
    for i in range(4):d.register(s,str(i),f'Manager {i}')
    d.draw(s);d.league_fixtures(s,'league')
    later=next(f for f in s['fixtures'] if f['round']==2)
    with pytest.raises(d.RuleError,match='previous matchday'):sim.start(s,later['id'])


def test_skipping_a_paused_lot_keeps_auto_advance_paused(monkeypatch):
    clock=[1000.0];monkeypatch.setattr(d,'now',lambda:clock[0])
    s=make_event();d.nominate(s,next(iter(CATALOG)));d.pause_lot(s);d.settle(s,True)
    assert s['queue_paused'] and s['next_at'] is None and s['queue_remaining']==3
    clock[0]=1100;assert not d.advance_queue(s)
    d.resume_lot(s);assert s['next_at']==1103
    clock[0]=1103;assert d.advance_queue(s)


def test_old_idle_state_can_be_resumed_into_catalog(monkeypatch):
    clock=[1000.0];monkeypatch.setattr(d,'now',lambda:clock[0])
    s=make_event();s['settings'].pop('auto_pool');pid=next(iter(CATALOG))
    d.nominate(s,pid);d.settle(s);s['next_at']=None
    assert not d.advance_queue(s)
    d.resume_lot(s);clock[0]=1003;assert d.advance_queue(s)


def make_match_for_changes():
    s=make_event();gks=[p['id'] for p in CATALOG.values() if p['position']=='GK'][:4]
    field=[p['id'] for p in CATALOG.values() if p['position']!='GK'][:28]
    for i,uid in enumerate(('1','2')):
        m=s['managers'][uid];m['players']=[gks[i],gks[i+2]]+field[i*14:i*14+14];m['lineup']=[gks[i]]+field[i*14:i*14+10]
    d.league_fixtures(s,'league');sim.start(s,s['fixtures'][0]['id'])
    return s


def test_visual_match_lineup_swaps_and_substitutions_apply_at_stoppage():
    s=make_match_for_changes();m=s['match'];uid=m['home'];original=m['lineups'][uid][:]
    swapped=original[:];swapped[1],swapped[2]=swapped[2],swapped[1]
    sim.request_lineup_change(s,uid,swapped,original)
    assert m['lineups'][uid]==original and m['subs'][uid]==0
    with pytest.raises(d.RuleError,match='already waiting'):sim.request_lineup_change(s,uid,swapped,original)
    sim.apply_subs(m);assert m['lineups'][uid]==swapped and m['subs'][uid]==0
    off=swapped[3];incoming=m['bench'][uid][1];new=swapped[:];new[3]=incoming
    sim.request_lineup_change(s,uid,new,swapped);assert m['subs'][uid]==0
    sim.apply_subs(m);assert m['lineups'][uid]==new and m['subs'][uid]==1
    assert incoming not in m['bench'][uid] and off not in m['bench'][uid]
    with pytest.raises(d.RuleError,match='lineup changed'):sim.request_lineup_change(s,uid,original,swapped)
    with pytest.raises(d.RuleError,match='available substitutes'):
        new2=new[:];new2[3]=off;sim.request_lineup_change(s,uid,new2,new)


def test_match_lineup_auth_keeper_and_limit():
    s=make_match_for_changes();m=s['match'];uid=m['home'];current=m['lineups'][uid][:]
    with pytest.raises(d.RuleError,match='participating'):sim.request_lineup_change(s,'not-a-manager',current,current)
    bad=current[:];bad[0],bad[1]=bad[1],bad[0]
    with pytest.raises(d.RuleError,match='goalkeeper'):sim.request_lineup_change(s,uid,bad,current)
    m['subs'][uid]=2;new=current[:];new[1:3]=m['bench'][uid][1:3]
    with pytest.raises(d.RuleError,match='three-substitution'):sim.request_lineup_change(s,uid,new,current)


def test_pending_matchday_changes_do_not_leak_lineups():
    from app.main import public_match
    s=make_match_for_changes();m=s['match'];uid=m['home'];lineup=m['lineups'][uid][:]
    swapped=lineup[:];swapped[1],swapped[2]=swapped[2],swapped[1]
    sim.request_lineup_change(s,uid,swapped,lineup)
    public=public_match(m)
    assert public['pending']=={uid:True} and m['pending'][uid]['lineup']==swapped


@pytest.mark.parametrize('stage', ['League', 'Knockout'])
def test_fulltime_saves_result_once_and_preserves_draw_or_shootout(stage):
    s=make_match_for_changes();m=s['match'];f=next(x for x in s['fixtures'] if x['id']==m['fixture_id'])
    from app import spatial
    f['stage']=stage;m['minute']=89
    half=int(46*spatial._timing(m)[1]/spatial.DT)
    m['spatial_private']['steps']=2*half-1
    m['clock']={'half':2,'start':half,'lost':0.,'announced':1,'deadline':2*half-1};m['spatial_private']['state']['period']=2
    m['spatial_private']['score']=[2,2];m['score']=[2,2]
    m['spatial_private']['state']['mode']='dead';m['spatial_private']['state']['dead_kind']='throw_in';m['spatial_private']['state']['pause_until']=99999
    assert sim.step(s)
    if stage=='Knockout':
        assert m['status']=='live' and f['status']=='live'
        assert m['presentation']['kind']=='extra_time_break' and not s.get('match_history')
    else:
        assert m['status']=='finished' and f['status']=='finished' and (f['home_goals'],f['away_goals'])==(2,2)
        assert f['winner'] is None
        assert len(s['match_history'])==1 and not sim.step(s) and len(s['match_history'])==1
