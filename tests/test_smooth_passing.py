import copy
import json

import numpy as np
import pytest

from app import simulation as sim, spatial
from test_creative_attacks import open_play
from test_domain import make_match_for_changes


@pytest.mark.parametrize('distance,lofted,pace', [(5,False,.7),(20,False,.7),(34,False,1.),(36,True,.7),(60,True,.7),(60,True,1.)])
def test_pass_reaches_noisy_aim_before_stalling(distance, lofted, pace):
    _,e=open_play();e.s.ball=np.array([20.,34.]);e.pos[5]=e.s.ball.copy()
    aim=e.s.ball+np.array([distance,0.]);event={'set_piece':None}
    e.launch(5,6,aim,lofted,event,'pass',pace)
    e.s.no_touch={i:999. for i in range(e.n)}
    previous=e.s.ball.copy()
    for _ in range(200):
        e.step_ball();e.s.t+=spatial.DT
        assert e.s.ball[0]>=previous[0]  # no snaps or reversal
        assert np.linalg.norm(e.s.ball-previous)<4
        previous=e.s.ball.copy()
        if e.s.ball[0]>=aim[0]:break
        assert e.s.mode=='flight', 'ball became loose before its noisy target'
    else:pytest.fail('ball failed to reach aim')
    assert np.linalg.norm(e.s.ball_v)>2.3


def test_inaccurate_passes_are_not_steered_to_receiver_and_interceptions_remain_possible():
    _,e=open_play();e.s.ball=np.array([20.,34.]);e.pos[:]=[5.,5.];e.pos[5]=e.s.ball.copy();e.pos[6]=[40.,42.]
    # The noisy aim is deliberately away from the receiver.
    e.launch(5,6,np.array([40.,34.]),False,{'set_piece':None},'pass',.7)
    e.s.no_touch={i:999. for i in range(e.n)}
    for _ in range(50):
        e.step_ball();e.s.t+=spatial.DT
        if e.s.ball[0]>=40:break
    assert abs(e.s.ball[1]-34)<1e-6 and np.linalg.norm(e.s.ball-e.pos[6])>7
    intercepted=False
    for seed in range(20):
        _,e=open_play();e.rng=np.random.default_rng(seed);e.s.ball=np.array([20.,34.]);e.pos[:]=[5.,5.]
        e.pos[5]=[20.,34.];e.pos[6]=[40.,34.];e.pos[12]=[30.,34.]
        event={'set_piece':None};e.launch(5,6,np.array([40.,34.]),False,event,'pass',.7)
        for _ in range(30):
            e.step_ball();e.s.t+=spatial.DT
            if e.s.mode!='flight':break
        if event.get('outcome')=='intercepted':intercepted=True;break
    assert intercepted


def test_new_version_roundtrips_and_old_version_is_unchanged():
    s=make_match_for_changes();m=s['match'];m['seed']=15;spatial.initialize(m)
    assert m['engine_version']=='spatial-13' and type(spatial._restore(m)) is spatial.SmoothPassingMatchEngine
    a=copy.deepcopy(s);b=json.loads(json.dumps(s))
    for _ in range(20):sim.step(a);sim.step(b)
    assert a['match']['spatial_private']==b['match']['spatial_private']
    assert a['match']['events']==b['match']['events']
    spatial.initialize(m,version='spatial-12')
    assert type(spatial._restore(m)) is spatial.CreativeAttackMatchEngine


def test_penalty_shot_outcome_is_attached_after_serialized_resolution():
    s=make_match_for_changes();m=s['match'];m['seed']=1;spatial.initialize(m);uid=m['home'];pid=m['lineups'][uid][4]
    shot={'type':'shot','uid':uid,'pid':pid,'xg':.76,'set_piece':'penalty','outcome':None,'t':10.,'period':1}
    spatial._translate_events(m,[shot]);assert m['events'][-1]['outcome'] is None
    m=json.loads(json.dumps(m));shot['outcome']='saved';spatial._translate_events(m,[],shot)
    record=m['events'][-1];assert record['outcome']=='saved' and record['player']==pid
    assert m['performance'][uid][pid]['missed_penalties']==1
    second=dict(shot,t=20.,outcome='off_target');spatial._translate_events(m,[second])
    shots=[x for x in m['events'] if x['type']=='shot'];assert [x['outcome'] for x in shots]==['saved','off_target']
    assert m['performance'][uid][pid]['missed_penalties']==2
    goal=dict(shot,t=30.,outcome='goal');spatial._translate_events(m,[goal])
    assert m['performance'][uid][pid]['missed_penalties']==2


def test_physical_receiver_can_control_a_well_directed_pass():
    _,e=open_play();e.rng=np.random.default_rng(5);e.s.ball=np.array([20.,34.]);e.pos[:]=[5.,5.]
    e.pos[5]=[20.,34.];e.pos[6]=[40.,34.]
    event={'set_piece':None};e.launch(5,6,np.array([40.,34.]),False,event,'pass',.7)
    for _ in range(100):
        e.step_ball();e.s.t+=spatial.DT
        if e.s.mode!='flight':break
    assert e.s.mode=='owned' and e.s.owner==6 and event['outcome']=='complete'


def test_new_version_samples_actual_frames_more_frequently():
    s=make_match_for_changes();m=s['match'];m['seed']=10;spatial.initialize(m)
    spatial.advance(s,1.)
    assert 12<=len(m['world']['frames'])<=16
    assert m['world']['frames'][-1]==spatial._frame(spatial._restore(m))


def test_physical_penalty_outcome_survives_saved_flight_across_batches():
    from test_finishing import setup
    s,e,shooter,keeper=setup(0,1);m=s['match'];uid=m['home'];pid=e.ids[shooter]
    e.pos[shooter]=[94.,34.];e.pos[keeper]=[100.,5.]
    e.s.ball=e.pos[shooter].copy();e.s.mode='owned';e.s.owner=shooter;e.s.poss_team=0
    e.shoot(shooter,penalty=True);f=e.s.flight;f.target=np.array([106.,46.]);v=f.target-f.start;e.s.ball_v=24*v/np.linalg.norm(v)
    spatial._translate_events(m,e.events);m['spatial_private']=spatial._serialize(e,0)
    s=json.loads(json.dumps(s));m=s['match']
    for _ in range(10):
        spatial.advance(s,.2)
        if m['performance'][uid][pid].get('missed_penalties'):break
    shot=next(event for event in m['events'] if event['type']=='shot' and event.get('player')==pid)
    assert shot['outcome'] in ('off_target','out')
    assert m['performance'][uid][pid]['missed_penalties']==1
    for _ in range(5):spatial.advance(s,.2)
    assert m['performance'][uid][pid]['missed_penalties']==1


def test_throw_in_clipping_and_misplaced_pass_out_of_play_remain_physical():
    _,e=open_play();e.s.ball=np.array([25.,.2]);e.pos[5]=e.s.ball.copy()
    e.launch(5,6,np.array([35.,-5.]),False,{'set_piece':'throw_in'},'pass',1.)
    assert e.s.flight.target[1]>=.5
    e.s.ball=np.array([100.,34.]);e.pos[:]=[5.,5.];e.pos[5]=e.s.ball.copy()
    event={'set_piece':None};e.launch(5,6,np.array([110.,34.]),False,event,'pass',.7)
    e.s.no_touch={i:999. for i in range(e.n)}
    for _ in range(30):
        e.step_ball();e.s.t+=spatial.DT
        if e.s.mode!='flight':break
    assert event['outcome']=='out'


def test_shot_launch_velocity_is_not_changed():
    state,new=open_play();old_state=copy.deepcopy(state);spatial.initialize(old_state['match'],version='spatial-12');old=spatial._restore(old_state['match'])
    for e in (new,old):
        e.s.ball=np.array([85.,34.]);e.pos[5]=e.s.ball.copy()
        e.launch(5,None,np.array([106.,35.]),False,{'set_piece':None},'shot',.7)
    np.testing.assert_allclose(new.s.ball_v,old.s.ball_v)
