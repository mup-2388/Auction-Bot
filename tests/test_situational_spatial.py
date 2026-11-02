import copy
import json

import numpy as np
import pytest

from app import simulation as sim,spatial
from app.vendor.betterball import pitch
from app.vendor.betterball.sim.engine import Flight
from test_domain import make_match_for_changes


def make_new():
    s=make_match_for_changes();s['match']['seed']=17;spatial.initialize(s['match'],version='spatial-6')
    return s,spatial._restore(s['match'])


def setup(kind,spot,team=0,period=1):
    s,e=make_new();e.attack_dir=[1,-1] if period==1 else [-1,1];e.s.period=period
    point=e.raw(np.array(spot,float),team);e.s.ball=point.copy();e.kickoff_passes=0
    e.go_dead(kind,team,point);e.activate_restart()
    return s,e


@pytest.mark.parametrize('team,period',[(0,1),(1,1),(0,2),(1,2)])
def test_corner_forms_both_sides_before_delivery(team,period):
    _,e=setup('corner',[104.5,67.5],team,period);sp=e.setpiece
    attackers=[i for i in sp['critical'] if e.team[i]==team]
    defenders=[i for i in sp['critical'] if e.team[i]!=team]
    assert len(attackers)>=4 and len(defenders)>=4
    for i in attackers+defenders:
        x,y=e.att(np.array(sp['targets'][str(i)]),team)
        assert x>=85 and 20<y<49
    assert not e._setup_ready()
    for _ in range(300):
        e.move_players();e.step_ball();e.s.t+=.1
        if e.s.flight and e.s.flight.event.get('set_piece')=='corner':break
    assert e.s.flight and e.s.flight.event['set_piece']=='corner' and e.s.flight.lofted
    assert sum(np.linalg.norm(e.pos[i]-np.array(sp['targets'][str(i)]))<8 for i in attackers+defenders)>=5


def test_wall_and_deep_free_kick_have_different_shapes():
    _,e=setup('free_kick',[78,34]);sp=e.setpiece
    wall=[np.array(sp['targets'][str(i)]) for i in sp['critical'] if e.team[i]==1]
    assert len(wall)==4
    assert all(np.linalg.norm(pos-e.s.ball)>=9.15 for pos in wall)
    _,deep=setup('free_kick',[40,34]);sp=deep.setpiece
    assert len([i for i in sp['critical'] if deep.team[i]==1])==2
    assert len([i for i in sp['critical'] if deep.team[i]==0])==4


def test_throw_in_provides_support_and_markers_without_extra_ball_chasers():
    _,e=setup('throw_in',[60,67.8]);sp=e.setpiece;taker=e.s.dead_taker
    assert len([i for i in sp['critical'] if e.team[i]==0])==4
    assert len([i for i in sp['critical'] if e.team[i]==1])==3
    assert all(np.linalg.norm(np.array(point)-e.s.ball)>2 for i,point in sp['targets'].items() if int(i)!=taker)
    for team in (0,1):
        idx,target,_=e.team_targets(team)
        assert sum(np.linalg.norm(t-e.s.ball)<2 for t in target)==int(e.team[taker]==team)


def test_actual_aerial_corner_contact_can_produce_a_header():
    _,e=make_new();e.kick_plan=None;e.kickoff_passes=0;e.rng=np.random.default_rng(3)
    e.pos[:]=[30.,5.];e.pos[10]=[97.,34.];e.s.ball=np.array([96.5,34.]);e.s.ball_v=np.array([5.,0.])
    e.s.owner=None;e.s.mode='flight';e.s.last_touch=0
    event={'type':'pass','set_piece':'corner','outcome':None}
    e.s.flight=Flight(8,10,np.array([100.,34.]),True,np.array([70.,34.]),30.,event,kind='pass')
    e.step_ball()
    assert event['outcome']=='complete' and e.s.flight.kind=='shot' and e.s.flight.event['header']
    assert not e.score[0] # a header is a trajectory, not an automatic goal


def test_penalty_taker_cannot_be_fouled_again_before_taking_it():
    _,e=make_new();e.kickoff_passes=0;e.pos[:]=[30.,5.];e.pos[10]=[94.,34.];e.pos[12]=[94.,34.5]
    e.s.owner=10;e.s.ball=e.pos[10].copy();e.s.mode='owned';e.s.dead_kind='penalty';e.s.decide_at=e.s.t+1
    for _ in range(8):e.check_pressure_and_tackles();e.s.t+=.1
    assert e.s.mode=='owned' and not any(ev['type']=='foul' for ev in e.events)
    e.decide();assert e.s.flight.event['set_piece']=='penalty'


def test_kickoff_variants_goalkeeper_through_ball_and_smooth_release():
    from app.store import initial
    from scripts.demo_data import populate
    s=initial();populate(s);sim.start(s,s['fixtures'][0]['id'])
    variants=set();keeper=False;through=False
    for seed in range(16):
        t=copy.deepcopy(s);m=t['match'];m['seed']=seed;spatial.initialize(m)
        variant=m['spatial_private']['kick_plan']['variant'];variants.add(variant)
        for _ in range(14):
            spatial.advance(t,1);p=m['spatial_private'];f=p['state']['flight']
            if f and f['kind']=='pass':
                if variant=='keeper' and f['recipient']%11==0:keeper=True
                if variant=='through' and f['recipient'] is not None and f['length']>30:through=True
            if not p.get('kick_plan') or m.get('presentation'):break
    assert variants=={'short','wide','keeper','through'} and keeper and through
    _,e=make_new();e.kickoff_passes=0;e.kick_plan['completed']=2;e.kick_plan['release_at']=e.s.t
    idx,target,_=e.team_targets(1)
    assert np.max(np.linalg.norm(target-e.kickoff_anchors[idx],axis=1))<.01
    assert sum(np.linalg.norm(t-e.s.ball)<3 for t in target)<3


def test_situational_state_roundtrip_and_older_match_engine():
    s,e=setup('corner',[104.5,67.5]);m=s['match'];m['spatial_private']=spatial._serialize(e,100)
    a=copy.deepcopy(s);b=json.loads(json.dumps(s))
    for _ in range(4):spatial.advance(a,1);spatial.advance(b,1)
    assert a['match']['spatial_private']==b['match']['spatial_private']
    assert a['match']['world']==b['match']['world']
    m['engine_version']='spatial-5';assert type(spatial._restore(m)) is spatial.BalancedMatchEngine


def test_substitution_applies_during_staged_corner_before_players_organize():
    s,e=make_new();m=s['match'];uid=m['home'];off=m['lineups'][uid][1];on=m['bench'][uid][0]
    sim.request_sub(s,uid,off,on);e.s.ball=np.array([105.2,68.1]);e.go_dead('corner',0,np.array([104.5,67.5]))
    m['spatial_private']=spatial._serialize(e,100);spatial.advance(s,.1)
    assert m['presentation']['kind']=='restart_pending' and m['subs'][uid]==1
    assert on in m['lineups'][uid] and off not in m['lineups'][uid]
    spatial.advance(s,1);restored=spatial._restore(m)
    assert on in restored.ids and off not in restored.ids and restored.setpiece['kind']=='corner'


def test_saved_shot_contact_is_not_rolled_again_each_frame():
    _,e=make_new();e.pos[:]=[30.,5.];e.pos[11]=[103.,34.]
    e.s.ball=np.array([103.,34.]);e.s.ball_v=np.array([10.,0.]);e.s.mode='flight'
    ev={'type':'shot','outcome':None};e.s.flight=Flight(10,None,np.array([106.,34.]),False,np.array([95.,34.]),11.,ev,kind='shot')
    # Choose a seed whose first save draw fails.
    e.rng=np.random.default_rng(next(i for i in range(100) if np.random.default_rng(i).random()>.9))
    e.step_shot();assert ev.get('_attempted')==[11] and ev['outcome'] is None
    # No additional save draw while this same shot remains in the keeper's reach.
    state=copy.deepcopy(e.rng.bit_generator.state);e.step_shot()
    assert e.rng.bit_generator.state==state and ev['outcome'] is None


def test_sixth_engine_penalty_at_halftime_and_resume_at_speed():
    s,e=make_new();m=s['match'];m['speed']=4;e.kick_plan=None;e.kickoff_passes=0
    e.pos[:]=[30.,5.];e.pos[10]=[94.,34.];e.pos[12]=[94.,34.5]
    e.s.owner=10;e.s.mode='owned';e.s.dead_kind='penalty';e.s.decide_at=0;e.s.ball=e.pos[10].copy()
    half=int(45*spatial._timing(m)[1]/.1);m['spatial_private']=spatial._serialize(e,half-1)
    spatial.advance(s,.1)
    assert any(ev['type']=='shot' and ev.get('set_piece')=='penalty' for ev in m['events'])
    for _ in range(30):
        if m.get('presentation',{}).get('kind')=='halftime':break
        spatial.advance(s,4)
    assert m['presentation']['kind']=='halftime' and m['minute']==45
    spatial.advance(s,12);assert m['spatial_private']['state']['period']==2
