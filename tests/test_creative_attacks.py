import copy
import json

import numpy as np
import pytest

from app import simulation as sim, spatial, tactics
from app.formations import FORMATIONS
from test_domain import make_match_for_changes


def open_play(team=0, period=1, formation='4-3-3'):
    state=make_match_for_changes();m=state['match']
    m['formations'][m['home']]=formation;m['formations'][m['away']]=formation
    m['seed']=73;spatial.initialize(m);e=spatial._restore(m)
    e.attack_dir=[1,-1] if period==1 else [-1,1];e.s.period=period
    e.kick_plan=None;e.kickoff_passes=0;e.setpiece=None;e.s.t=50.
    for i in range(e.n):e.pos[i]=e.raw(e.base[i],int(e.team[i]))
    e.vel[:]=0;e.noise[:]=0
    return state,e


@pytest.mark.parametrize('team,period',[(0,1),(1,1),(0,2),(1,2)])
def test_wide_support_runs_are_physical_and_in_both_directions(team,period):
    _,e=open_play(team,period)
    idx=np.where(e.team==team)[0]
    winger=next(i for i in idx if e.players[i]['position']=='LWF')
    fullback=next(i for i in idx if e.players[i]['position']=='LB')
    mids=[i for i in idx if e.players[i]['position']=='CM']
    e.pos[winger]=e.raw(np.array([74.,15.]),team)
    e.pos[fullback]=e.raw(np.array([60.,12.]),team)
    for n,i in enumerate(mids):e.pos[i]=e.raw(np.array([68.,22.+n*8]),team)
    e.s.owner=int(winger);e.s.poss_team=team;e.s.mode='owned';e.s.dead_kind=None;e.s.ball=e.pos[winger].copy();e.s.decide_at=999
    e.tactics[team]['adv_attack_1']='attacking_full_backs';e.tactics[team]['adv_attack_2']='off'
    indices,targets,_=e.team_targets(team);att=e.att(targets,team)
    fb=int(np.where(indices==fullback)[0][0]);mi=[int(np.where(indices==i)[0][0]) for i in mids]
    assert att[fb,0]>80 and att[fb,1]<10
    assert max(att[k,0] for k in mi)>=78
    before=e.pos.copy();e.move_players()
    # Target assignment never teleports players; the fullback starts a real run.
    assert np.max(np.linalg.norm(e.pos-before,axis=1))<1.2
    assert e.att(e.pos,team)[fullback,0]>e.att(before,team)[fullback,0]
    e.tactics[team]['adv_attack_1']='defensive'
    _,conservative,_=e.team_targets(team)
    assert e.att(conservative,team)[fb,0]<att[fb,0]-4


@pytest.mark.parametrize('formation',list(FORMATIONS))
def test_all_formations_accept_open_play_support(formation):
    _,e=open_play(formation=formation)
    e.s.mode='owned';e.s.owner=10;e.s.poss_team=0;e.s.dead_kind=None
    e.pos[10]=[75.,15.];e.s.ball=e.pos[10].copy();e.s.decide_at=999
    before=e.pos.copy();idx,target,cap=e.team_targets(0)
    assert len(idx)==11 and np.isfinite(target).all() and np.isfinite(cap).all()
    assert np.array_equal(before,e.pos)
    e.move_players();e.step_ball()
    assert np.isfinite(e.pos).all()


def choices(style,build,area='center'):
    _,e=open_play();e.tactics[0].update(attacking_style=style,build_up=build,attacking_area=area,adv_attack_1='off',adv_attack_2='off')
    # Same shape, opponents and RNG seeds for each tactical comparison.
    positions=[[6,34],[36,12],[37,24],[37,44],[36,56],[51,18],[53,30],[53,42],[62,10],[68,34],[62,58]]
    e.pos[:11]=positions
    e.pos[11:]=[[102,34],[83,8],[83,20],[83,48],[83,60],[74,12],[74,26],[74,42],[74,56],[88,30],[88,42]]
    e.s.owner=6;e.s.mode='owned';e.s.poss_team=0;e.s.dead_kind=None;e.s.ball=e.pos[6].copy();e.face[6]=0
    outcome=[]
    e.pass_ball=lambda i,j,target,offside=False:outcome.append(('pass',float(np.linalg.norm(target-e.pos[i])),float(target[1])))
    e.shoot=lambda i:outcome.append(('shot',0.,34.))
    for seed in range(300):
        e.rng=np.random.default_rng(seed);e.s.decide_at=0;e.decide()
        if len(outcome)<=seed:outcome.append(('carry',0.,34.))
    return outcome


def test_possession_carries_and_long_build_up_changes_real_pass_choices():
    possession=choices('possession_game','short_pass');counter=choices('counter_attack','short_pass')
    short=choices('counter_attack','short_pass');long=choices('counter_attack','long_pass')
    assert sum(x[0]=='carry' for x in possession)>sum(x[0]=='carry' for x in counter)
    sp=[x[1] for x in short if x[0]=='pass'];lp=[x[1] for x in long if x[0]=='pass']
    assert np.mean(lp)>np.mean(sp)+2
    center=choices('counter_attack','short_pass','center');wide=choices('counter_attack','short_pass','wide')
    assert np.mean([abs(x[2]-34) for x in wide if x[0]=='pass'])>np.mean([abs(x[2]-34) for x in center if x[0]=='pass'])+2


def test_striker_can_combine_with_wide_runners_instead_of_always_shooting():
    _,e=open_play();idx=np.where(e.team==0)[0]
    striker=next(i for i in idx if e.players[i]['position']=='CF')
    wingers=[i for i in idx if e.players[i]['position'] in ('LWF','RWF')]
    e.pos[striker]=[76.,34.];e.pos[wingers[0]]=[78.,12.];e.pos[wingers[1]]=[78.,56.]
    e.pos[11:]=[[102,34],[92,8],[91,22],[91,46],[92,60],[84,10],[84,25],[84,43],[84,58],[92,30],[92,38]]
    e.s.owner=int(striker);e.s.mode='owned';e.s.poss_team=0;e.s.ball=e.pos[striker].copy();e.s.dead_kind=None;e.face[striker]=0
    outcomes=[]
    e.pass_ball=lambda i,j,target,offside=False:outcomes.append(('pass',j))
    e.shoot=lambda i:outcomes.append(('shot',i))
    for seed in range(400):
        e.rng=np.random.default_rng(seed);e.s.decide_at=0;e.decide()
        if len(outcomes)<=seed:outcomes.append(('carry',striker))
    assert any(kind=='pass' and j in wingers for kind,j in outcomes)
    assert any(kind=='shot' for kind,_ in outcomes)
    assert any(kind=='carry' for kind,_ in outcomes)


def test_long_shots_remain_possible_but_close_chances_are_preferred():
    _,e=open_play();shooter=next(i for i in range(11) if e.players[i]['position']=='CF')
    e.pos[11:]=[[102,34],[98,8],[98,20],[98,48],[98,60],[95,10],[95,23],[95,45],[95,58],[96,30],[96,39]]
    e.s.owner=int(shooter);e.s.mode='owned';e.s.poss_team=0;e.s.dead_kind=None;e.face[shooter]=0
    kinds=[];e.pass_ball=lambda *args,**kwargs:kinds.append('pass');e.shoot=lambda i:kinds.append('shot')
    counts=[]
    for x in (75.,89.):
        shots=0
        for seed in range(500):
            e.pos[shooter]=[x,34.];e.s.ball=e.pos[shooter].copy();e.rng=np.random.default_rng(seed)
            e.s.decide_at=0;kinds.clear();e.decide();shots+=bool(kinds and kinds[0]=='shot')
        counts.append(shots)
    assert 0<counts[0]<counts[1]


@pytest.mark.parametrize('key,choices',list(tactics.config()['choices'].items()))
def test_every_tactics_choice_composes_with_open_play(key,choices):
    _,e=open_play();e.s.mode='owned';e.s.owner=10;e.s.poss_team=0;e.s.dead_kind=None
    e.pos[10]=[75.,15.];e.s.ball=e.pos[10].copy();e.s.decide_at=999
    for choice in choices:
        e.tactics[0][key]=choice
        idx,target,cap=e.team_targets(0)
        assert np.isfinite(target).all() and np.isfinite(cap).all() and len(idx)==11



@pytest.mark.parametrize('team,period',[(0,1),(1,1),(0,2),(1,2)])
def test_dribble_feint_steers_a_tackleable_ball_carrier(team,period):
    _,e=open_play(team,period);winger=next(i for i in np.where(e.team==team)[0] if e.players[i]['position']=='LWF')
    defender=next(i for i in e.opps(team) if not e.is_gk[i])
    e.pos[winger]=e.raw(np.array([60.,15.]),team);e.pos[defender]=e.raw(np.array([64.,16.]),team)
    e.s.mode='owned';e.s.owner=int(winger);e.s.poss_team=team;e.s.ball=e.pos[winger].copy()
    e.players[winger]['attrs']['dribbling']=.3;low,slow=e.dribble_target(winger)
    e.players[winger]['attrs']['dribbling']=.95;high,fast=e.dribble_target(winger)
    me=e.att(e.pos[winger],team);high=e.att(high,team);low=e.att(low,team)
    assert high[0]>me[0] and high[1]<me[1] and abs(high[1]-me[1])>abs(low[1]-me[1]) and fast>slow
    assert 1<=high[0]<=104 and 1<=high[1]<=67
    assert e.s.owner==winger and e.s.mode=='owned'  # no scripted dribble win or defender stun


def test_wide_cross_is_a_real_contestable_ball_flight():
    _,e=open_play();i=9;j=8
    e.pos[i]=[80.,12.];e.pos[j]=[89.,30.];e.s.ball=e.pos[i].copy();e.s.owner=i;e.s.poss_team=0;e.s.mode='owned';e.s.dead_kind=None
    e.pass_ball(i,j,e.pos[j].copy())
    assert e.s.mode=='flight' and e.s.flight.event['cross'] and e.s.flight.recipient==j
    before=e.s.ball.copy();e.step_ball()
    assert np.linalg.norm(e.s.ball-before)>.1
    assert e.s.flight is not None  # not an instant, preselected completion


def test_versioned_restore_and_round_trip_keep_current_and_older_matches():
    s=make_match_for_changes();m=s['match'];m['seed']=15;spatial.initialize(m)
    assert type(spatial._restore(m)) is spatial.IndividualTacticsMatchEngine
    a=copy.deepcopy(s);b=json.loads(json.dumps(s))
    for _ in range(30):sim.step(a);sim.step(b)
    assert a['match']['spatial_private']==b['match']['spatial_private']
    assert a['match']['events']==b['match']['events']
    spatial.initialize(m,version='spatial-11')
    assert type(spatial._restore(m)) is spatial.KickoffRecoveryMatchEngine
