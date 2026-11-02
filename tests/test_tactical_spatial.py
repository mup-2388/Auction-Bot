import copy
import json

import numpy as np
import pytest

from app import domain, simulation as sim, spatial, tactics
from app.vendor.betterball import pitch
from test_domain import make_match_for_changes


def make():
    s=make_match_for_changes();m=s['match'];m['seed']=23;spatial.initialize(m,version='spatial-7')
    return s,spatial._restore(m)


@pytest.mark.parametrize('team,period',[(0,1),(1,1),(0,2),(1,2)])
def test_goal_kick_repositions_and_takes_legal_restart(team,period):
    s,e=make();e.attack_dir=[1,-1] if period==1 else [-1,1];e.s.period=period;e.kick_plan=None;e.kickoff_passes=0
    e.pos[e.opps(team)] = e.raw(np.array([10.,34.]),team)
    e.s.ball=e.raw(np.array([5.5,34.]),team);e.go_dead('goal_kick',team,e.s.ball.copy());e.activate_restart()
    assert e.setpiece['kind']=='goal_kick'
    assert len([j for j in e.setpiece['critical'] if e.team[j]==team])>=4
    for _ in range(500):
        e.move_players();e.step_ball();e.s.t+=.1
        if e.s.flight and e.s.flight.event.get('set_piece')=='goal_kick':break
    assert e.s.flight and e.s.flight.event['set_piece']=='goal_kick'
    p=e.att(e.pos,team)
    assert all(not (p[j,0]<16.5 and 13.84<p[j,1]<54.16) for j in e.opps(team))


def test_short_and_long_goal_kicks_are_both_possible_and_tactic_biased():
    counts={}
    for build in ('short_pass','long_pass'):
        variants=[]
        for seed in range(25):
            s,e=make();e.rng=np.random.default_rng(seed);e.tactics[0]['build_up']=build
            e.go_dead('goal_kick',0,np.array([5.5,34.]));e.activate_restart();variants.append(e.setpiece['variant'])
        counts[build]=variants.count('long')
    assert 0<counts['short_pass']<counts['long_pass']<25


def test_offside_is_snapshot_on_kick_then_called_only_on_involvement():
    _,e=make();e.kick_plan=None;e.kickoff_passes=0;e.pos[:]=[30.,10.];e.pos[0]=[3.,34.];e.pos[11]=[103.,34.];e.pos[12]=[80.,34.]
    e.pos[1]=[60.,34.];e.pos[10]=[85.,34.];e.s.owner=1;e.s.ball=e.pos[1].copy();e.s.mode='owned';e.s.dead_kind=None
    e.pass_ball(1,10,e.pos[10].copy(),offside=True)
    assert e.s.mode=='flight' and 10 in e.s.flight.event['offside_at_kick']
    e.pos[10]=[75.,34.];e.take(10)
    assert e.s.mode=='restart_wait' and e.restart_info['kind']=='free_kick' and e.restart_info['indirect']
    assert any(ev['type']=='offside' for ev in e.events)


@pytest.mark.parametrize('kind',['goal_kick','corner','throw_in'])
def test_no_direct_offside_from_exempt_restart(kind):
    _,e=make();e.kick_plan=None;e.kickoff_passes=0;e.pos[:]=[30.,10.];e.pos[11]=[103.,34.];e.pos[12]=[80.,34.]
    e.pos[1]=[60.,34.];e.pos[10]=[85.,34.];e.s.owner=1;e.s.ball=e.pos[1].copy();e.s.mode='owned';e.s.dead_kind=kind
    e.pass_ball(1,10,e.pos[10].copy(),offside=True)
    assert e.s.flight and not e.s.flight.event['offside_at_kick']
    e.take(10);assert not any(ev['type']=='offside' for ev in e.events)


def test_existing_squads_migrate_and_tactics_are_validated():
    t=tactics.from_saved({'style':'possession','press':'high','width':'wide'})
    assert t['attacking_style']=='possession_game' and t['pressuring']=='aggressive' and t['attacking_area']=='wide' and t['defensive_line']==7
    for key,choices in tactics.config()['choices'].items():
        for value in choices:
            raw=tactics.default_tactics();raw[key]=value
            assert tactics.validate(raw)[key]==value
    with pytest.raises(ValueError):tactics.validate({'defensive_line':100})
    with pytest.raises(ValueError):tactics.validate({'adv_attack_1':'invented'})
    assert set(tactics.default_tactics())==set(tactics.config()['choices']) | set(tactics.SLIDERS)


def test_line_slider_changes_defensive_shape_and_marks_threats():
    _,e=make();e.kick_plan=None;e.kickoff_passes=0;e.s.mode='owned';e.s.owner=18;e.s.poss_team=1;e.s.ball=np.array([42.,34.]);e.pos[18]=e.s.ball
    e.pos[19]=[30.,27.];e.pos[20]=[30.,41.]
    e.tactics[0]['defensive_line']=3;idx,low,_=e.team_targets(0)
    e.tactics[0]['defensive_line']=7;_,high,_=e.team_targets(0)
    defenders=[k for k,i in enumerate(idx) if e.players[i]['role']=='DEF']
    assert np.mean(high[defenders,0])>np.mean(low[defenders,0])+4
    assert sum(np.linalg.norm(high[k]-e.pos[18])<3 for k in defenders)<=1


def test_added_time_clock_allowance_and_safe_whistle():
    s,e=make();m=s['match'];half=int(45*spatial._timing(m)[1]/spatial.DT)
    e.kick_plan=None;e.kickoff_passes=0;e.s.mode='owned';e.s.owner=10;e.s.poss_team=0;e.pos[10]=[75.,34.];e.s.ball=e.pos[10].copy();e.s.decide_at=9999
    m['spatial_private']=spatial._serialize(e,half);m['clock']['lost']=1.2
    spatial.advance(s,.1)
    assert m['clock']['announced']==2 and m['clock_label']=='45+1'
    deadline=m['clock']['deadline'];spatial._add_lost(m,1.);assert m['clock']['deadline']>deadline
    m['spatial_private']['steps']=m['clock']['deadline'];spatial.advance(s,.1)
    assert m['status']=='live' and not m.get('presentation') and m['clock'].get('attack')
    e=spatial._restore(m);e.s.mode='dead';e.s.dead_kind='throw_in';e.s.pause_until=9999;m['spatial_private']=spatial._serialize(e,m['spatial_private']['steps'])
    spatial.advance(s,.1);assert m['presentation']['kind']=='halftime'
    spatial.advance(s,4);assert m['clock']['half']==2 and m['clock_label']=='45'


def test_new_engine_roundtrip_and_old_dispatch():
    s,e=make();m=s['match'];a=copy.deepcopy(s);b=json.loads(json.dumps(s))
    for _ in range(12):spatial.advance(a,1);spatial.advance(b,1)
    assert a['match']['spatial_private']==b['match']['spatial_private']
    assert a['match']['clock']==b['match']['clock']
    m['engine_version']='spatial-6';assert type(spatial._restore(m)) is spatial.SituationalMatchEngine


def test_lineup_save_keeps_all_tactics_and_lock():
    s,e=make();m=s['match'];uid=m['home'];manager=s['managers'][uid]
    t=tactics.default_tactics();t.update({'adv_attack_1':'false_9','defensive_line':3,'build_up':'long_pass'})
    with pytest.raises(domain.RuleError):domain.save_lineup(s,uid,manager['formation'],manager['lineup'],t)
    s['match']=None
    domain.save_lineup(s,uid,manager['formation'],manager['lineup'],t)
    assert manager['tactics']['adv_attack_1']=='false_9' and manager['tactics']['defensive_line']==3
    t['defensive_line']=11
    with pytest.raises(domain.RuleError):domain.save_lineup(s,uid,manager['formation'],manager['lineup'],t)


def test_penalty_finishes_after_time_expires():
    s,e=make();m=s['match'];m['speed']=4;steps=int(46*spatial._timing(m)[1]/spatial.DT)
    m['clock'].update({'lost':0,'announced':1,'deadline':steps});e.kick_plan=None;e.kickoff_passes=0
    e.pos[:]=[30.,5.];e.pos[10]=[94.,34.];e.pos[11]=[104.,34.]
    e.s.owner=10;e.s.mode='owned';e.s.poss_team=0;e.s.dead_kind='penalty';e.s.decide_at=0;e.s.ball=e.pos[10].copy()
    m['spatial_private']=spatial._serialize(e,steps);spatial.advance(s,.4)
    assert any(x['type']=='shot' and x.get('set_piece')=='penalty' for x in m['events'])
    if m.get('presentation',{}).get('kind')=='halftime':
        flight=m['spatial_private']['state']['flight']
        assert not flight or flight['event'].get('set_piece')!='penalty'
    for _ in range(40):
        if m.get('presentation',{}).get('kind')=='halftime':break
        spatial.advance(s,1)
    assert m['presentation']['kind']=='halftime'


def test_event_labels_use_kick_time_not_end_of_batch():
    s,e=make();m=s['match'];half=int(45*spatial._timing(m)[1]/spatial.DT)
    m['clock'].update({'half':2,'start':half+50})
    spm=spatial._timing(m)[1];start=m['clock']['start']*spatial.DT
    assert spatial._event_clock(m,{'period':2,'t':start+45*spm})==(90,'90+1')
    assert spatial._event_clock(m,{'period':2,'t':start+46.2*spm})==(90,'90+2')


def test_high_line_steps_up_periodically_without_teleporting():
    _,e=make();e.kick_plan=None;e.kickoff_passes=0;e.s.mode='owned';e.s.owner=18;e.s.poss_team=1
    e.s.ball=np.array([54.,34.]);e.pos[18]=e.s.ball;e.tactics[0]['defensive_line']=6
    e.s.t=0;idx,high,_=e.team_targets(0)
    e.s.t=8;_,normal,_=e.team_targets(0)
    defenders=[k for k,i in enumerate(idx) if e.players[i]['role']=='DEF']
    assert np.mean(high[defenders,0])>np.mean(normal[defenders,0])+1


@pytest.mark.parametrize('instruction',[x for x in tactics.ADV_ATTACK if x!='off'])
def test_each_advanced_attack_has_a_position_effect_in_a_suitable_situation(instruction):
    _,e=make();e.kick_plan=None;e.kickoff_passes=0;e.s.mode='owned';e.s.owner=5;e.s.poss_team=0
    e.s.ball=np.array([70.,10.]);e.pos[5]=e.s.ball
    _,baseline,_=e.team_targets(0);e.tactics[0]['adv_attack_1']=instruction
    _,changed,_=e.team_targets(0)
    assert np.max(np.linalg.norm(changed-baseline,axis=1))>.1


@pytest.mark.parametrize('instruction',[x for x in tactics.ADV_DEFENCE if x!='off'])
def test_each_advanced_defence_has_a_position_effect_in_a_suitable_situation(instruction):
    _,e=make();e.kick_plan=None;e.kickoff_passes=0;e.s.mode='owned';e.s.owner=18;e.s.poss_team=1
    e.s.ball=np.array([27.,20.]);e.pos[18]=e.s.ball;e.pos[19]=[25.,27.];e.pos[20]=[25.,41.]
    for i in range(1,11):
        if e.players[i]['role']=='MID':e.pos[i]=[30.,24.]
    _,baseline,_=e.team_targets(0);e.tactics[0]['adv_defence_1']=instruction
    _,changed,_=e.team_targets(0)
    assert np.max(np.linalg.norm(changed-baseline,axis=1))>.1


def test_substitution_adds_allowance_at_a_stoppage():
    s,e=make();m=s['match'];uid=m['home'];off=m['lineups'][uid][1];on=m['bench'][uid][0]
    sim.request_sub(s,uid,off,on);e.go_dead('corner',0,np.array([104.5,67.5]))
    m['spatial_private']=spatial._serialize(e,100);spatial.advance(s,.1)
    assert m['subs'][uid]==1 and m['clock']['lost']>=.5
