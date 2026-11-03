import asyncio
import copy
import json

import numpy as np
import pytest

from app import simulation as sim, spatial
from test_domain import make_match_for_changes


def test_penalty_goal_and_player_stats_are_derived_from_shot_and_physical_goal():
    s=make_match_for_changes();m=s['match'];uid=m['home'];pid=m['lineups'][uid][10]
    spatial._translate_events(m,[{'type':'shot','uid':uid,'pid':pid,'xg':.76,'set_piece':'penalty','t':1,'period':1}])
    m=json.loads(json.dumps(m))
    spatial._translate_events(m,[{'type':'goal','uid':uid,'pid':pid,'t':2,'period':1}])
    goal=m['events'][-1];stats=m['performance'][uid][pid]
    assert goal['set_piece']=='penalty' and stats['penalty_goals']==1 and stats['shots_on_target']==1
    assert stats['shots']==1 and stats['xg']==.76


def test_recorded_player_xa_tackles_shots_and_offsides():
    s=make_match_for_changes();m=s['match'];uid=m['home'];p1,p2=m['lineups'][uid][8:10]
    spatial._translate_events(m,[],previous_pass={'type':'pass','uid':uid,'pid':p1,'recipient':9,'receiver':9,'outcome':'complete','t':1})
    spatial._translate_events(m,[{'type':'shot','uid':uid,'pid':p2,'xg':.35,'t':2,'period':1},
         {'type':'tackle','uid':uid,'pid':p1,'won':False,'t':3,'period':1},
         {'type':'offside','uid':uid,'pid':p2,'t':4,'period':1}])
    assert m['performance'][uid][p1]['xa']==.35
    assert m['performance'][uid][p2]['xg']==.35
    assert m['performance'][uid][p1]['tackles']==1 and not m['performance'][uid][p1].get('tackles_won')
    assert m['performance'][uid][p2]['offsides']==1 and m['stats'][uid]['offsides']==1


def test_old_active_match_offsides_backfill_from_its_prior_events():
    s=make_match_for_changes();m=s['match'];uid=m['home'];pid=m['lineups'][uid][4]
    del m['stats'][uid]['offsides'];m['events'].append({'type':'offside','team':uid})
    spatial._translate_events(m,[{'type':'offside','uid':uid,'pid':pid,'t':1,'period':1}])
    assert m['stats'][uid]['offsides']==2


def test_dissent_requires_referee_incident_is_seeded_and_two_cautions_send_off():
    s=make_match_for_changes();m=s['match'];uid=m['home']
    assert sim.manager_dissent(m,{'type':'goal','uid':uid},0) is None
    m['touchline_model']=0;assert sim.manager_dissent(m,{'type':'foul','uid':uid},0) is None;m['touchline_model']=1
    ev={'type':'foul','uid':uid,'t':5,'period':1};first=None
    for step in range(500):
        first=sim.manager_dissent(m,ev,step)
        if first:break
    assert first and first['type']=='manager_yellow' and m['manager_discipline'][uid]['yellows']==1
    copied=json.loads(json.dumps(m));second=None
    for step in range(501,1000):
        second=sim.manager_dissent(m,ev,step);other=sim.manager_dissent(copied,ev,step)
        assert second==other
        if second:break
    assert second['type']=='manager_red' and m['manager_discipline'][uid]['sent_off']
    assert sim.manager_dissent(m,ev,step)==None
    sim._stat_defaults(m);before=copy.deepcopy(m['stats'][uid]);spatial._translate_events(m,[first,second])
    assert m['stats'][uid]==before and [x['type'] for x in m['events'][-2:]]==['manager_yellow','manager_red']
    assert all(x['official'] and x['reason']=='dissent' for x in m['events'][-2:])


def test_awarded_penalty_is_queued_before_physical_setup():
    s=make_match_for_changes();m=s['match'];e=spatial._restore(m)
    e.kickoff_passes=0;e.kick_plan=None;e.s.ball=np.array([90.,34.]);e.go_dead('penalty',0,e.s.ball.copy())
    m['spatial_private']=spatial._serialize(e,100);spatial.advance(s,.5)
    p=m['presentation'];assert p['kind']=='restart_pending' and p['restart']=='penalty'
    for _ in range(20):
        spatial.advance(s,1)
        if m.get('presentation',{}).get('kind')=='restart':break
    assert m['presentation']['restart']=='penalty' and spatial._restore(m).s.mode=='dead'



def test_player_history_api_is_complete_and_preserves_old_gaps(monkeypatch):
    from app import main
    s=make_match_for_changes();m=s['match'];uid=m['home'];pid=m['lineups'][uid][2]
    sim.record_performance(m,uid,pid,'goals');sim.finish_match(s,m,1)
    legacy=copy.deepcopy(s['match_history'][0]);legacy['fixture_id']='old';legacy.pop('ratings');legacy.pop('performance_model');legacy['stats'][uid].pop('offsides')
    legacy['events']=[{'type':'offside','team':uid,'player':pid}];s['match_history'].append(legacy)
    monkeypatch.setattr(main.store,'read',lambda:s)
    history=asyncio.run(main.player_match_history(pid))
    assert history[0]['fixture_id']=='old' and history[0]['rating'] is None
    assert history[1]['rating']['events']['goals']==1 and history[1]['performance_model']==2
    report=asyncio.run(main.match_report('old'))
    assert report['stats'][uid]['offsides']==1 and 'offsides' not in legacy['stats'][uid]
    with pytest.raises(Exception) as exc:asyncio.run(main.player_match_history('not-a-player'))
    assert exc.value.status_code==404


def test_dissent_flows_from_physical_referee_decision_to_queue_and_report(monkeypatch):
    import random
    s=make_match_for_changes();m=s['match'];e=spatial._restore(m);uid=e.uids[1]
    # Choose a seed for the independent touchline RNG, not the match physics RNG.
    m['seed']=next(seed for seed in range(1000) if random.Random(f'{seed}:1:{uid}:manager-dissent').random()<.035)
    def foul_and_restart(engine):
        engine.log('foul',12,on=5,penalty=False,start=[50.,34.])
        engine.go_dead('free_kick',0,np.array([50.,34.]))
    monkeypatch.setattr(spatial.KickoffRecoveryMatchEngine,'step_ball',foul_and_restart)
    m['spatial_private']=spatial._serialize(e,0)
    spatial.advance(s,.04)
    assert m['manager_discipline'][uid]['yellows']==1
    assert m['presentation']['kind']=='incident_pending'
    assert any(x['type']=='manager_yellow' and x['team']==uid for x in m['presentation']['queue'])
    assert any(x['type']=='manager_yellow' and x['official'] for x in m['events'])
    sim.finish_match(s,m,1)
    assert any(x['type']=='manager_yellow' for x in s['match_history'][-1]['events'])
    assert not m['stats'][uid].get('yellow_cards',0)
