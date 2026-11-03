import json

import numpy as np
import pytest

from app import spatial, simulation as sim
from app.vendor.betterball import pitch
from test_domain import make_match_for_changes


def setup(team,period):
    s=make_match_for_changes();m=s['match'];e=spatial._restore(m)
    assert isinstance(e,spatial.FinishingMatchEngine)
    e.attack_dir=[1,-1] if period==1 else [-1,1];e.s.period=period
    e.kick_plan=None;e.kickoff_passes=0
    for i in range(e.n):e.pos[i]=e.raw(np.array([10.,10.+i%5]),team)
    shooter=10 if team==0 else 21;keeper=11 if team==0 else 0
    e.pos[keeper]=e.raw(np.array([102.,34.]),team)
    e.s.received_air_at=-999
    return s,e,shooter,keeper


def aim_counts(e,shooter,team,skill,x,pressure=False):
    e.rng=np.random.default_rng(431);e.players[shooter]['attrs']['finishing']=skill
    e.pos[shooter]=e.raw(np.array([x,34.]),team)
    if pressure:
        defender=next(i for i in e.opps(team) if not e.is_gk[i]);e.pos[defender]=e.raw(np.array([x-1.,34.]),team)
    hits=0
    for _ in range(500):
        e.s.ball=e.pos[shooter].copy();e.s.mode='owned';e.s.owner=shooter;e.s.poss_team=team;e.s.dead_kind=None
        e.shoot(shooter);f=e.s.flight;start=e.att(f.start,team);target=e.att(f.target,team)
        y=start[1]+(target[1]-start[1])*(pitch.LENGTH-start[0])/(target[0]-start[0])
        hits+=abs(y-34.)<=pitch.GOAL_WIDTH/2;e.events=[]
    return hits


@pytest.mark.parametrize('team,period',[(a,b) for a in (0,1) for b in (1,2)])
def test_high_finishing_one_on_one_aims_at_goal_often_but_can_miss(team,period):
    _,e,shooter,_=setup(team,period)
    high=aim_counts(e,shooter,team,.95,94.);low=aim_counts(e,shooter,team,.55,94.)
    assert 425<high<500 and high>low


def test_distance_and_defender_pressure_affect_accuracy():
    _,e,shooter,_=setup(0,1)
    close=aim_counts(e,shooter,0,.95,94.);long=aim_counts(e,shooter,0,.95,78.)
    pressured=aim_counts(e,shooter,0,.95,94.,True)
    assert close>long and close>pressured and pressured<500


@pytest.mark.parametrize('team,period',[(a,b) for a in (0,1) for b in (1,2)])
def test_goal_line_release_is_in_bounds_at_both_ends(team,period):
    _,e,shooter,_=setup(team,period);e.pos[shooter]=e.raw(np.array([104.9,34.]),team)
    e.s.ball=e.raw(np.array([105.2,34.]),team);e.s.mode='owned';e.s.owner=shooter;e.s.poss_team=team
    e.shoot(shooter);start=e.att(e.s.flight.start,team);target=e.att(e.s.flight.target,team)
    assert 0<=start[0]<105 and np.isfinite(target).all()


@pytest.mark.parametrize('line_y,on_target',[(34.,True),(38.2,False)])
def test_keeper_save_counts_shot_on_target_only_when_goal_bound(line_y,on_target):
    s,e,shooter,keeper=setup(0,1);m=s['match'];e.pos[shooter]=[90.,34.];e.pos[keeper]=[101.,34.+(line_y-34.)*11/15]
    saved=False
    for seed in range(60):
        e.rng=np.random.default_rng(seed);e.s.ball=e.pos[shooter].copy();e.s.owner=shooter;e.s.mode='owned';e.s.poss_team=0;e.events=[]
        e.shoot(shooter);f=e.s.flight;f.target=np.array([106.,line_y+(line_y-34)/15]);vec=f.target-f.start;e.s.ball_v=24*vec/np.linalg.norm(vec)
        for _ in range(20):
            e.step_ball();e.s.t+=.1
            if e.s.mode!='flight':break
        save=next((v for v in e.events if v['type']=='save'),None)
        if save:
            assert save['on_target']==on_target
            spatial._translate_events(m,e.events)
            assert m['stats'][m['home']]['on_target']==int(on_target)
            saved=True;break
    assert saved,'keeper could not make a spatial save'


def test_goal_card_receives_correct_assist_after_buffer_and_restore():
    s,e,shooter,_=setup(0,1);m=s['match'];uid=m['home'];scorer=e.ids[shooter];assister=m['lineups'][uid][8]
    sim.add(m,'goal','Goal!',uid,scorer,assist=assister)
    m['presentation']={'kind':'goal_pending','remaining':.1,'team':uid,'player':scorer,'score':[1,0]}
    s=json.loads(json.dumps(s));spatial.advance(s,.5)
    assert s['match']['presentation']['kind']=='goal' and s['match']['presentation']['assist']==assister


def test_goal_card_does_not_inherit_assist_from_an_earlier_goal():
    s,e,shooter,_=setup(0,1);m=s['match'];uid=m['home'];scorer=e.ids[shooter]
    sim.add(m,'goal','Old goal',uid,scorer,assist=m['lineups'][uid][8]);sim.add(m,'goal','Solo goal',uid,scorer)
    m['presentation']={'kind':'goal_pending','remaining':.1,'team':uid,'player':scorer,'score':[2,0]};spatial.advance(s,.5)
    assert 'assist' not in m['presentation']


def test_existing_spatial9_retains_old_finishing_engine():
    s=make_match_for_changes();m=s['match'];spatial.initialize(m,version='spatial-9')
    assert type(spatial._restore(m)) is spatial.ThrowInMatchEngine


@pytest.mark.parametrize('version,seed',[('spatial-11',17),('spatial-12',0)])
def test_assisted_goal_reaches_live_popup_through_real_simulation(version,seed):
    from app.store import initial
    from scripts.tactical_demo_data import populate_varied
    s=initial();populate_varied(s);sim.start(s,s['fixtures'][0]['id']);m=s['match'];m['seed']=seed;spatial.initialize(m,version=version);m['speed']=4
    for _ in range(160):
        spatial.advance(s,4);p=m.get('presentation',{})
        if p.get('kind')=='goal' and p.get('assist'):
            goal=next(ev for ev in reversed(m['events']) if ev['type']=='goal')
            assert p['player']==goal['player'] and p['assist']==goal['assist']
            break
    else:pytest.fail('No assisted goal reached the presentation in this deterministic fixture')
