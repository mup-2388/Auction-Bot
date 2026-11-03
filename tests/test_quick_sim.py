import asyncio
import copy
from contextlib import contextmanager

import pytest
from fastapi import HTTPException
from app import simulation as sim, spatial
from app import domain as d
from app import main
from test_domain import make_match_for_changes


def memory_store(monkeypatch, state):
    @contextmanager
    def transaction():
        yield state
    monkeypatch.setattr(main.store,'transaction',transaction)
    monkeypatch.setattr(main.store,'read',lambda:state)


def test_quick_sim_requires_organizer_and_valid_fixture_or_current_match():
    s=make_match_for_changes();m=s['match'];uid=m['home']
    with pytest.raises(HTTPException) as exc:
        main.perform(s,'quick_sim',{'match_id':m['id']},{'id':uid},False)
    assert exc.value.status_code==403
    with pytest.raises(d.RuleError):main.perform(s,'quick_sim',{'match_id':'stale'},{'id':uid},True)
    m['status']='paused';result=main.perform(s,'quick_sim',{'match_id':m['id']},{'id':uid},True)
    assert result['match_id']==m['id'] and m['status']=='live' and m['quick_sim']['status']=='running'
    for action,payload in [('quick_sim',{'match_id':m['id']}),('pause_match',{}),('resume_match',{}),('speed',{'speed':2}),('match_lineup',{})]:
        with pytest.raises(d.RuleError):main.perform(s,action,payload,{'id':uid},True)
    assert s['audit'][-1]['action']=='quick_sim'


def test_quick_sim_from_fixture_obeys_normal_start_constraints():
    s=make_match_for_changes();fixture=s['fixtures'][0];s['match']=None;fixture['status']='scheduled'
    result=main.perform(s,'quick_sim',{'fixture_id':fixture['id']},{'id':'1'},True)
    assert s['match']['id']==result['match_id'] and s['match']['quick_sim']['status']=='running'
    assert fixture['status']=='live' and len(s['match']['starting_lineups'][fixture['home']])==11
    with pytest.raises(d.RuleError):main.perform(s,'quick_sim',{'fixture_id':fixture['id']},{'id':'1'},True)


def test_quick_sim_runs_real_engine_and_saves_complete_report(monkeypatch):
    s=make_match_for_changes();m=s['match'];uid=m['home'];starters=m['lineups'][uid][:];on=m['bench'][uid][0]
    after=starters[:];after[4]=on;sim.request_lineup_change(s,uid,after,starters)
    main.perform(s,'quick_sim',{'match_id':m['id']},{'id':uid},True)
    normal=copy.deepcopy(s);normal['match']['quick_sim']['status']='reference';memory_store(monkeypatch,s)
    # The fast path invokes exactly the same advance calls, including staged
    # presentations, queued subs, added time, goals and normal finish logic.
    while s['match']['status']=='live':
        result=main.quick_sim_batch(m['id'])
        for _ in range(8):
            if normal['match']['status']!='live':break
            normal['match']['quick_sim']['iterations']+=1
            spatial.advance(normal,4)
        assert s['match']['events']==normal['match']['events']
        assert s['match']['score']==normal['match']['score']
    assert result=='finished' and m['quick_sim']['status']=='complete'
    assert m['stats']==normal['match']['stats'] and m['ratings']==normal['match']['ratings'] and m['lineups']==normal['match']['lineups']
    assert s['fixtures'][0]['status']=='finished' and len(s['match_history'])==1
    report=s['match_history'][0]
    assert report['quick_sim']['status']=='complete' and report['starting_lineups'][uid]==starters
    assert report['ratings'] and report['events'][-1]['type']=='fulltime'
    sub=next(e for e in report['events'] if e['type']=='substitution')
    assert sub['players_in']==[on] and sub['players_out']==[starters[4]]
    assert main.quick_sim_batch(m['id'])=='stopped' and len(s['match_history'])==1


def test_quick_sim_failure_pauses_match_and_resume_clears_failed_status(monkeypatch):
    s=make_match_for_changes();m=s['match'];uid=m['home'];main.perform(s,'quick_sim',{'match_id':m['id']},{'id':uid},True)
    memory_store(monkeypatch,s)
    monkeypatch.setattr(main,'quick_sim_batch',lambda match_id:(_ for _ in ()).throw(RuntimeError('simulated failure')))
    calls=[]
    async def broadcast():calls.append(True)
    monkeypatch.setattr(main,'broadcast',broadcast)
    asyncio.run(main.run_quick_sim(m['id']))
    assert m['status']=='paused' and m['quick_sim']['status']=='failed' and calls
    main.perform(s,'resume_match',{}, {'id':uid},True)
    assert m['status']=='live' and 'quick_sim' not in m


def test_safety_limit_pauses_and_does_not_finish(monkeypatch):
    s=make_match_for_changes();m=s['match'];uid=m['home'];main.perform(s,'quick_sim',{'match_id':m['id']},{'id':uid},True)
    m['quick_sim']['iterations']=2000;memory_store(monkeypatch,s)
    assert main.quick_sim_batch(m['id'])=='failed'
    assert m['status']=='paused' and m['quick_sim']['status']=='failed' and not s.get('match_history')


def test_api_requires_csrf_and_admin_and_starts_background_job(monkeypatch):
    from fastapi.testclient import TestClient
    s=make_match_for_changes();m=s['match'];m['status']='paused';memory_store(monkeypatch,s)
    monkeypatch.setattr(main,'ADMIN_IDS',{'1'});monkeypatch.setattr(main,'DEMO',True)
    launched=[];monkeypatch.setattr(main,'launch_quick_sim',lambda mid:launched.append(mid))
    with TestClient(main.app) as client:
        client.post('/auth/demo/2');csrf=client.get('/api/me').json()['csrf']
        assert client.post('/api/action/quick_sim',json={'match_id':m['id']}).status_code==403
        assert client.post('/api/action/quick_sim',json={'match_id':m['id']},headers={'x-csrf-token':csrf}).status_code==403
        assert not launched and m['status']=='paused'
        client.post('/auth/demo/1');csrf=client.get('/api/me').json()['csrf']
        response=client.post('/api/action/quick_sim',json={'match_id':m['id']},headers={'x-csrf-token':csrf})
        assert response.status_code==200 and response.json()['match_id']==m['id']
        assert launched==[m['id']] and m['quick_sim']['status']=='running'


def test_restart_pauses_and_marks_interrupted_quick_sim(monkeypatch):
    from fastapi.testclient import TestClient
    s=make_match_for_changes();m=s['match'];uid=m['home'];main.perform(s,'quick_sim',{'match_id':m['id']},{'id':uid},True)
    memory_store(monkeypatch,s)
    with TestClient(main.app):
        assert m['status']=='paused' and m['quick_sim']['status']=='interrupted'
    main.perform(s,'quick_sim',{'match_id':m['id']},{'id':uid},True)
    assert m['status']=='live' and m['quick_sim']['status']=='running'


def test_unknown_engine_does_not_silently_run_the_wrong_simulator(monkeypatch):
    s=make_match_for_changes();m=s['match'];uid=m['home'];main.perform(s,'quick_sim',{'match_id':m['id']},{'id':uid},True)
    memory_store(monkeypatch,s);m['engine_version']='spatial-99'
    with pytest.raises(RuntimeError,match='Unsupported match engine'):main.quick_sim_batch(m['id'])
    assert m['score']==[0,0] and not s.get('match_history')


def test_failed_batch_rolls_back_partial_work_before_pausing(tmp_path,monkeypatch):
    from sqlalchemy import create_engine
    from app import store
    engine=create_engine(f'sqlite:///{tmp_path / "state.db"}',connect_args={'check_same_thread':False})
    monkeypatch.setattr(store,'engine',engine);store.setup()
    source=make_match_for_changes();match=source['match'];uid=match['home'];main.perform(source,'quick_sim',{'match_id':match['id']},{'id':uid},True)
    with store.transaction() as saved:saved.clear();saved.update(copy.deepcopy(source))
    before=store.read()
    def broken(state,seconds):
        state['match']['score'][0]=99
        state['match']['events'].append({'type':'goal','team':uid})
        raise RuntimeError('simulated engine failure')
    monkeypatch.setattr(spatial,'advance',broken)
    with pytest.raises(RuntimeError):main.quick_sim_batch(match['id'])
    assert store.read()==before, 'failed batch must not save a partially advanced match'
    async def quiet_broadcast():pass
    monkeypatch.setattr(main,'broadcast',quiet_broadcast)
    asyncio.run(main.run_quick_sim(match['id']))
    saved=store.read()['match'];assert saved['status']=='paused' and saved['quick_sim']['status']=='failed'
    assert saved['score']==before['match']['score'] and saved['events']==before['match']['events']
    engine.dispose()


def test_quick_sim_preserves_legacy_event_engine(monkeypatch):
    s=make_match_for_changes();m=s['match'];uid=m['home'];m['engine_version']='0.2'
    main.perform(s,'quick_sim',{'match_id':m['id']},{'id':uid},True);normal=copy.deepcopy(s);memory_store(monkeypatch,s)
    while m['status']=='live':
        main.quick_sim_batch(m['id'])
        for _ in range(8):
            if normal['match']['status']!='live':break
            normal['match']['quick_sim']['iterations']+=1;sim.step(normal)
    assert m['score']==normal['match']['score'] and m['events']==normal['match']['events']
    assert m['ratings']==normal['match']['ratings'] and m['events'][-1]['type']=='fulltime'


@pytest.mark.parametrize('seed',[1234,98765])
def test_optimized_background_physics_matches_unoptimized_fixed_steps(seed,monkeypatch):
    state=make_match_for_changes();m=state['match'];m['seed']=seed;spatial.initialize(m,m['engine_version'])
    main.perform(state,'quick_sim',{'match_id':m['id']},{'id':m['home']},True)
    reference=copy.deepcopy(state);reference['match']['quick_sim']['status']='reference';memory_store(monkeypatch,state)
    while m['status']=='live':
        main.quick_sim_batch(m['id'])
        for _ in range(8):
            if reference['match']['status']!='live':break
            reference['match']['quick_sim']['iterations']+=1;spatial.advance(reference,4)
        for key in ('score','events','stats','lineups','spatial_private','clock'):
            assert m.get(key)==reference['match'].get(key), f'{key} changed for seed {seed}'
    assert m['ratings']==reference['match']['ratings']


def test_target_validation_and_half_time_cannot_be_rewound():
    s=make_match_for_changes();m=s['match'];uid=m['home']
    with pytest.raises(d.RuleError):main.perform(s,'quick_sim',{'match_id':m['id'],'target':'nonsense'},{'id':uid},True)
    assert m['status']=='live' and 'quick_sim' not in m
    m['events'].append({'type':'halftime'});m['clock']['half']=2
    with pytest.raises(d.RuleError):main.perform(s,'quick_sim',{'match_id':m['id'],'target':'halftime'},{'id':uid},True)
    assert 'quick_sim' not in m


def test_jump_to_goal_stops_at_new_goal_not_old_ones(monkeypatch):
    s=make_match_for_changes();m=s['match'];uid=m['home'];m['events'].append({'type':'goal','text':'earlier goal'})
    main.perform(s,'quick_sim',{'match_id':m['id'],'target':'goal'},{'id':uid},True);memory_store(monkeypatch,s)
    calls=[]
    def advance(state,seconds):
        calls.append(seconds)
        if len(calls)==2:
            state['match']['score'][1]+=1;state['match']['events'].append({'type':'goal','text':'new goal'})
    monkeypatch.setattr(spatial,'advance',advance)
    assert main.quick_sim_batch(m['id'])=='reached'
    assert len(calls)==2 and m['quick_sim']['status']=='reached' and m['status']=='paused'
    assert m['events'][-1]['text']=='new goal' and m['score']==[0,1]
    main.perform(s,'resume_match',{}, {'id':uid},True)
    assert m['status']=='live' and 'quick_sim' not in m


def test_jump_to_half_time_runs_real_engine_and_pauses_at_whistle(monkeypatch):
    s=make_match_for_changes();m=s['match'];uid=m['home']
    main.perform(s,'quick_sim',{'match_id':m['id'],'target':'halftime'},{'id':uid},True);memory_store(monkeypatch,s)
    while m['status']=='live':result=main.quick_sim_batch(m['id'])
    assert result=='reached' and m['status']=='paused' and m['quick_sim']['target']=='halftime'
    assert sum(e['type']=='halftime' for e in m['events'])==1 and m['events'][-1]['type']=='halftime'
    assert m['presentation']['kind']=='halftime' and m['clock']['half']==1
    assert s['fixtures'][0]['status']=='live' and not s.get('match_history')
    with pytest.raises(d.RuleError):main.perform(s,'quick_sim',{'match_id':m['id'],'target':'halftime'},{'id':uid},True)
    main.perform(s,'resume_match',{}, {'id':uid},True)
    for _ in range(10):
        spatial.advance(s,4)
        if m['clock']['half']==2:break
    assert m['clock']['half']==2


def test_jump_to_goal_reaches_full_time_when_no_goal(monkeypatch):
    s=make_match_for_changes();m=s['match'];uid=m['home'];main.perform(s,'quick_sim',{'match_id':m['id'],'target':'goal'},{'id':uid},True);memory_store(monkeypatch,s)
    def finish_without_goal(state,seconds):sim.finish_match(state,state['match'],123)
    monkeypatch.setattr(spatial,'advance',finish_without_goal)
    assert main.quick_sim_batch(m['id'])=='finished'
    assert m['status']=='finished' and m['quick_sim']['status']=='complete' and s['fixtures'][0]['status']=='finished'


def test_jump_to_goal_uses_actual_physical_event_and_can_finish_normally(monkeypatch):
    s=make_match_for_changes();m=s['match'];m['seed']=7;spatial.initialize(m,m['engine_version']);uid=m['home']
    with pytest.raises(HTTPException):main.perform(s,'quick_sim',{'match_id':m['id'],'target':'goal'},{'id':uid},False)
    main.perform(s,'quick_sim',{'match_id':m['id'],'target':'goal'},{'id':uid},True);memory_store(monkeypatch,s)
    while m['status']=='live':result=main.quick_sim_batch(m['id'])
    goals=[e for e in m['events'] if e['type']=='goal']
    assert result=='reached' and len(goals)==1 and sum(m['score'])==1
    assert m['events'][-1]['type']=='goal' and m['presentation']['kind']=='goal_pending'
    first_goal=copy.deepcopy(goals[0]);main.perform(s,'quick_sim',{'match_id':m['id'],'target':'fulltime'},{'id':uid},True)
    while m['status']=='live':main.quick_sim_batch(m['id'])
    assert m['status']=='finished' and first_goal in m['events'] and len(s['match_history'])==1


@pytest.mark.parametrize('version,rate',[('spatial-1',6),('spatial-2',3)])
def test_early_spatial_partial_jumps_use_one_physical_step(version,rate,monkeypatch):
    s=make_match_for_changes();m=s['match'];m['engine_version']=version;uid=m['home']
    main.perform(s,'quick_sim',{'match_id':m['id'],'target':'goal'},{'id':uid},True);memory_store(monkeypatch,s)
    steps=[]
    def advance(state,seconds):
        steps.append(seconds);state['match']['events'].append({'type':'goal'})
    monkeypatch.setattr(spatial,'advance',advance)
    assert main.quick_sim_batch(m['id'])=='reached'
    assert steps==[spatial.DT/rate]
