import copy
import json

import numpy as np
import pytest

from app import simulation as sim, spatial
from app.vendor.betterball.sim.engine import DT, Flight
from test_domain import make_match_for_changes as make_match


def staged():
    s=make_match();m=s['match'];m['seed']=17
    e=spatial.StagedMatchEngine(seed=17);spatial._configure(e,m);e.kickoff(0)
    m['engine_version']='spatial-4';m['spatial_private']=spatial._serialize(e,0);m['world']={'frames':[spatial._frame(e)],'duration':0,'sequence':0}
    return s


def half_steps(m):
    return int(45*spatial._timing(m)[1]/DT)


def setup_goal(s, steps=100):
    m=s['match'];e=spatial._restore(m)
    e.kickoff_anchors=None;e.kickoff_passes=0;e.pos[:]=[40.,5.]
    e.s.ball=np.array([104.,34.]);e.s.ball_v=np.array([24.,0.]);e.s.mode='flight';e.s.owner=None;e.s.last_touch=0
    ev={'type':'shot','outcome':None,'uid':m['home'],'pid':e.ids[10]}
    e.s.flight=Flight(10,None,np.array([106.,34.]),False,np.array([100.,34.]),6.,ev,kind='shot')
    m['spatial_private']=spatial._serialize(e,steps)


def test_goal_replays_before_banner_then_teleports_with_substitution():
    s=staged();m=s['match'];uid=m['home'];off=m['lineups'][uid][1];on=m['bench'][uid][1]
    sim.request_sub(s,uid,off,on);setup_goal(s)
    spatial.advance(s,1)
    assert m['presentation']['kind']=='goal_pending' and m['score']==[1,0]
    assert m['world']['frames'][-1]['ball'][0]>=1
    assert m['subs'][uid]==1 and on in m['lineups'][uid]
    steps=m['spatial_private']['steps'];spatial.advance(s,1)
    assert m['presentation']['kind']=='goal' and m['spatial_private']['steps']==steps
    spatial.advance(s,3.5)
    assert not m.get('presentation') and len(m['world']['frames'])==1
    assert m['world']['frames'][0]['ball']==[.5,.5]
    assert m['spatial_private']['steps']==steps and sum(e['type']=='goal' for e in m['events'])==1


def test_half_and_end_goal_transitions():
    s=staged();m=s['match'];e=spatial._restore(m)
    m['spatial_private']=spatial._serialize(e,half_steps(m)-1)
    spatial.advance(s,.1);assert m['presentation']['kind']=='halftime'
    spatial.advance(s,3);assert not m.get('presentation')
    assert len(m['world']['frames'])==1 and m['world']['frames'][0]['ball']==[.5,.5]
    assert m['spatial_private']['state']['period']==2 and m['spatial_private']['attack_dir']==[-1,1]
    s=staged();m=s['match'];setup_goal(s,2*half_steps(m)-1)
    spatial.advance(s,DT/spatial.SIM_PER_REAL);assert m['presentation']['kind']=='goal_pending'
    spatial.advance(s,1);assert m['presentation']['kind']=='goal'
    spatial.advance(s,4);assert m['status']=='finished' and m['score']==[1,0]


def test_kickoff_requires_completed_passes_or_turnover_or_timeout():
    s=staged();e=spatial._restore(s['match']);initial=e.pos.copy()
    idx,targets,_=e.team_targets(1)
    assert np.allclose(targets,initial[idx]) and e._kickoff_protected()
    for receiver in (5,6):
        owner=e.s.owner
        ev={'type':'pass','outcome':None}
        e.s.flight=Flight(owner,receiver,e.pos[receiver].copy(),False,e.pos[owner].copy(),10.,ev,kind='pass')
        e.s.mode='flight';e.take(receiver)
        assert ev['outcome']=='complete'
    assert e.kickoff_passes==0 and not e._kickoff_protected()
    e.kickoff(0);e.gain(12,quiet=True);e.gain(5,quiet=True);assert not e._kickoff_protected()
    e.kickoff(0);e.s.t=e.kickoff_until;assert not e._kickoff_protected()


@pytest.mark.parametrize('kind,spot,outside',[
    ('throw_in',[55.,68.2],True),('corner',[105.2,50.],True),
    ('goal_kick',[105.2,50.],True),('free_kick',[60.,30.],False),('penalty',[94.,34.],False),
])
def test_staged_restart_persists_shows_outside_and_only_taker_moves(kind,spot,outside):
    s=staged();m=s['match'];e=spatial._restore(m)
    e.kickoff_passes=0;e.s.ball=np.array(spot);e.go_dead(kind,0,np.array(spot));m['spatial_private']=spatial._serialize(e,100)
    spatial.advance(s,.1)
    assert m['presentation']['kind']=='restart_pending'
    if outside:
        b=m['world']['frames'][-1]['ball'];assert b[0]<0 or b[0]>1 or b[1]<0 or b[1]>1
    a=copy.deepcopy(s);b=json.loads(json.dumps(s))
    for _ in range(2):spatial.advance(a,1);spatial.advance(b,1)
    assert a['match']['spatial_private']==b['match']['spatial_private']
    assert a['match']['presentation']==b['match']['presentation']
    m=a['match'];assert m['presentation']['kind']=='restart'
    e=spatial._restore(m);assert e.s.mode=='dead' and e.s.dead_kind==kind
    for team in (0,1):
        idx,target,_=e.team_targets(team)
        for k,i in enumerate(idx):
            if i!=e.s.dead_taker:assert np.allclose(target[k],e.pos[i])
    if kind=='goal_kick':assert np.allclose(e.pos[e.s.dead_taker],e.s.ball)


def test_penalty_shot_completes_at_halftime():
    s=staged();m=s['match'];e=spatial._restore(m);e.kickoff_passes=0
    e.pos[:]=[30.,5.];e.pos[10]=[94.,34.];e.s.owner=10;e.s.mode='owned';e.s.dead_kind='penalty';e.s.decide_at=0;e.s.ball=e.pos[10].copy()
    m['spatial_private']=spatial._serialize(e,half_steps(m)-1)
    spatial.advance(s,DT/spatial.SIM_PER_REAL)
    assert m['minute']==45 and m['spatial_private']['state']['flight']['event']['set_piece']=='penalty'
    for _ in range(8):
        if m.get('presentation',{}).get('kind')=='halftime':break
        spatial.advance(s,1)
    assert any(ev['type']=='shot' and ev.get('set_piece')=='penalty' for ev in m['events'])
    assert m['presentation']['kind']=='halftime'


def test_presentation_wall_duration_respects_speed():
    for speed in (1,2,4):
        s=staged();m=s['match'];m['speed']=speed;setup_goal(s)
        spatial.advance(s,1*speed);assert m['presentation']['kind']=='goal_pending'
        spatial.advance(s,.5*speed);assert m['presentation']['kind']=='goal_pending'
        spatial.advance(s,.5*speed);assert m['presentation']['kind']=='goal'
        spatial.advance(s,3.5*speed);assert not m.get('presentation')


def test_real_foul_in_area_awards_and_takes_penalty():
    seed=next(k for k in range(100) if np.random.default_rng(k).random()<.08)
    s=staged();m=s['match'];e=spatial._restore(m);e.rng=np.random.default_rng(seed);e.kickoff_passes=0
    e.pos[:]=[30.,5.];e.pos[10]=[90.,34.];e.pos[12]=[90.,34.5]
    e.s.owner=10;e.s.mode='owned';e.s.ball=e.pos[10].copy();e.check_pressure_and_tackles()
    assert e.s.mode=='restart_wait' and e.restart_info['kind']=='penalty'
    assert any(ev['type']=='foul' and ev['penalty'] for ev in e.events)
    spatial._translate_events(m,e.events);m['spatial_private']=spatial._serialize(e,100)
    spatial.advance(s,1)
    assert m['presentation']['kind']=='restart_pending'
    for _ in range(30):
        spatial.advance(s,1)
        if any(ev['type']=='shot' and ev.get('set_piece')=='penalty' for ev in m['events']):break
    assert any(ev['type']=='penalty' for ev in m['events'])
    assert any(ev['type']=='shot' and ev.get('set_piece')=='penalty' for ev in m['events'])


def test_kickoff_plays_two_real_completed_passes_and_pausing_freezes_world():
    for seed in range(5):
        s=staged();m=s['match'];m['seed']=seed
        e=spatial.StagedMatchEngine(seed=seed);spatial._configure(e,m);e.kickoff(0);m['spatial_private']=spatial._serialize(e,0)
        m['status']='paused';before=copy.deepcopy(m['spatial_private'])
        assert not sim.step(s) and m['spatial_private']==before
        m['status']='live'
        for _ in range(12):
            spatial.advance(s,1)
            if m['spatial_private']['kickoff_passes']==0:break
        assert m['spatial_private']['kickoff_passes']==0
        assert m['stats'][m['home']]['completed_passes']>=2


def test_goal_at_halftime_keeps_goal_card_before_break():
    s=staged();m=s['match'];setup_goal(s,half_steps(m)-1)
    spatial.advance(s,DT/spatial.SIM_PER_REAL)
    assert m['minute']==45 and m['presentation']['kind']=='goal_pending'
    spatial.advance(s,1);assert m['presentation']['kind']=='goal'
    spatial.advance(s,4);assert m['presentation']['kind']=='halftime'
    spatial.advance(s,3);assert not m.get('presentation')
    assert m['spatial_private']['state']['period']==2 and m['world']['frames'][0]['ball']==[.5,.5]
    assert sum(ev['type']=='goal' for ev in m['events'])==1
    assert sum(ev['type']=='halftime' for ev in m['events'])==1
