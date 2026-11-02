import copy
import json

import numpy as np
import pytest

from app import spatial, simulation as sim, tactics
from app.formations import FORMATIONS
from app.store import initial
from scripts.tactical_demo_data import populate_varied
from test_domain import make_match_for_changes


def make():
    s=make_match_for_changes();m=s['match'];m['seed']=17;spatial.initialize(m)
    return s,spatial._restore(m)


@pytest.mark.parametrize('team,period',[(0,1),(1,1),(0,2),(1,2)])
def test_penalty_setup_runup_and_legal_kick(team,period):
    s,e=make();e.attack_dir=[1,-1] if period==1 else [-1,1];e.s.period=period
    e.kick_plan=None;e.kickoff_passes=0
    # Foul away from the mark; the ball must be moved to the mark, not shot here.
    foul=e.raw(np.array([90.,22.]),team);e.s.ball=foul.copy();e.go_dead('penalty',team,foul)
    assert np.allclose(e.att(np.array(e.restart_info['spot']),team),[94.03,34])
    e.activate_restart();sp=e.setpiece;taker=e.s.dead_taker
    assert sp['kind']=='penalty' and sp['phase']=='position' and np.allclose(e.att(e.s.ball,team),[94.03,34])
    assert e.att(np.array(sp['targets'][str(taker)]),team)[0]<94.03
    before=e.pos[taker].copy();runup=False
    for _ in range(800):
        e.move_players();e.step_ball();e.s.t+=.1
        if sp['phase']=='runup':runup=True
        if e.s.flight and e.s.flight.kind=='shot':break
    assert runup and np.linalg.norm(e.pos[taker]-before)>1
    assert e.s.flight and e.s.flight.event['set_piece']=='penalty'
    e.setpiece=sp
    assert e._penalty_legal()
    assert np.linalg.norm(e.att(np.array(e.s.flight.event['start']),team)-np.array([94.03,34]))<1


def test_kickoff_off_ball_players_move_gradually_without_swarming():
    _,e=make();e.s.t+=4;idx,targets,cap=e.team_targets(0);anchors=e.kickoff_anchors[idx]
    excluded={e.s.owner};moving=[k for k,i in enumerate(idx) if i not in excluded and not e.is_gk[i]]
    d=np.linalg.norm(targets-anchors,axis=1)
    assert sum(d[k]>.3 for k in moving)>=5 and max(d[k] for k in moving)<4
    assert all(np.linalg.norm(targets[k]-e.s.ball)>3 for k in moving if np.linalg.norm(anchors[k]-e.s.ball)>7)


def test_defence_screens_central_creator_and_tracks_runner():
    _,e=make();e.kick_plan=None;e.kickoff_passes=0;e.s.mode='owned';e.s.owner=16;e.s.poss_team=1
    e.s.ball=np.array([50.,44.]);e.pos[16]=e.s.ball;e.pos[21]=[27.,34.]
    # Simulate a central attacking midfielder between the lines.
    e.players[21]['position']='CAM';e.players[21]['role']='MID'
    idx,targets,caps=e.team_targets(0)
    mids=[k for k,i in enumerate(idx) if e.players[i]['role']=='MID']
    assert min(np.linalg.norm(targets[k]-np.array([24.5,34.])) for k in mids)<.01
    e.players[21]['position']='CF';e.players[21]['role']='FWD'
    idx,targets,caps=e.team_targets(0)
    defenders=[k for k,i in enumerate(idx) if e.players[i]['role']=='DEF']
    assert min(np.linalg.norm(targets[k]-np.array([25.,34.])) for k in defenders)<.01


@pytest.mark.parametrize('period',[1,2])
def test_awarded_free_kick_is_taken_after_added_time_before_whistle(period):
    s,e=make();m=s['match'];e.kick_plan=None;e.kickoff_passes=0
    spm=spatial._timing(m)[1];start=0 if period==1 else 2300;deadline=start+int(46*spm/spatial.DT)
    e.s.period=period;e.attack_dir=[1,-1] if period==1 else [-1,1]
    spot=e.raw(np.array([70.,34.]),0);e.s.ball=spot.copy();e.go_dead('free_kick',0,spot);e.activate_restart()
    m['clock']={'half':period,'start':start,'lost':0.,'announced':1,'deadline':deadline}
    m['spatial_private']=spatial._serialize(e,deadline)
    for _ in range(80):
        spatial.advance(s,1)
        if any(ev['type'] in ('pass','shot') and ev.get('set_piece')=='free_kick' for ev in m['events']):break
        # Ordinary pass event translation doesn't include set_piece in public data; inspect physical flight too.
        f=m['spatial_private']['state']['flight']
        if f and f['event'].get('set_piece')=='free_kick':break
        assert not m.get('presentation',{}).get('kind')=='halftime' and m['status']=='live'
    else:pytest.fail('free kick never taken')


def test_incidents_show_before_restart_and_roundtrip():
    s,e=make();m=s['match'];e.kick_plan=None;e.kickoff_passes=0
    e.log('yellow_card',12);e.log('red_card',12,reason='second yellow');e.go_dead('free_kick',0,np.array([55.,34.]))
    m['spatial_private']=spatial._serialize(e,200)
    # Inject cards through a deterministic engine step, rather than guessing foul RNG.
    m['presentation']={'kind':'incident_pending','remaining':.1,'queue':[{'type':'yellow_card','player':e.ids[12],'team':e.uids[1]},{'type':'red_card','player':e.ids[12],'team':e.uids[1]}], 'next':{'kind':'restart_pending','restart':'free_kick','team':e.uids[0],'remaining':.1}}
    a=copy.deepcopy(s);b=json.loads(json.dumps(s))
    for expected in ('yellow_card','red_card'):
        spatial.advance(a,3);spatial.advance(b,3)
        assert a['match']['presentation']['notice']['type']==expected
    spatial.advance(a,3);spatial.advance(b,3)
    assert a['match']['presentation']['kind']=='restart_pending' and a['match']['presentation']==b['match']['presentation']


def test_varied_demo_covers_all_options_and_formations():
    s=initial();populate_varied(s);teams=list(s['managers'].values())
    assert len(teams)==32 and s['demo_seed']=='full-32-tactics-v1'
    assert {m['formation'] for m in teams}==set(FORMATIONS)
    for key,choices in tactics.config()['choices'].items():
        if key.startswith('adv_') and key.endswith('2'):continue
        assert {m['tactics'][key] for m in teams}==set(choices)
    assert all({m['tactics'][key] for m in teams}==set(range(1,11)) for key in tactics.SLIDERS)
    assert len({json.dumps(m['tactics'],sort_keys=True) for m in teams})==32
    assert all(len(m['lineup'])==11 and len(m['players'])==16 for m in teams)


def test_attack_does_not_expire_while_still_in_final_half():
    s,e=make();m=s['match'];spm=spatial._timing(m)[1];deadline=int(46*spm/spatial.DT)
    e.kick_plan=None;e.kickoff_passes=0;e.s.mode='owned';e.s.owner=10;e.s.poss_team=0;e.pos[10]=[70.,34.];e.s.ball=e.pos[10].copy();e.s.decide_at=99999;e.s.t=deadline*spatial.DT
    m['clock'].update({'announced':1,'deadline':deadline,'attack':{'team':0,'until':deadline-1,'restart':False}})
    m['spatial_private']=spatial._serialize(e,deadline)
    spatial.advance(s,.1)
    assert m['status']=='live' and m.get('presentation',{}).get('kind')!='halftime'


def test_actual_foul_card_is_promoted_to_incident_then_penalty():
    def produces_card(k):
        rng=np.random.default_rng(k);rng.normal(0,.35,(22,2));a=rng.random(2)
        return a[0]<.08 and a[1]<.2
    seed=next(k for k in range(20000) if produces_card(k))
    s,e=make();m=s['match'];e.rng=np.random.default_rng(seed);e.kick_plan=None;e.kickoff_passes=0
    e.pos[:]=[30.,5.];e.pos[10]=[90.,34.];e.pos[12]=[90.,34.5]
    e.s.owner=10;e.s.mode='owned';e.s.poss_team=0;e.s.ball=e.pos[10].copy();e.s.decide_at=9999
    # Call through the scheduler so the emitted card and foul are collected together.
    m['spatial_private']=spatial._serialize(e,100)
    # Movement changes proximity, but the first physical step still leaves the players in range.
    spatial.advance(s,.1)
    assert m['presentation']['kind']=='incident_pending'
    assert m['presentation']['queue'][0]['type'] in ('yellow_card','red_card')
    assert m['presentation']['next']['restart']=='penalty'
    for _ in range(80):
        spatial.advance(s,1)
        if any(ev['type']=='shot' and ev.get('set_piece')=='penalty' for ev in m['events']):break
    assert any(ev['type']=='shot' and ev.get('set_piece')=='penalty' for ev in m['events'])


def test_v7_dispatch_remains_old_engine():
    s,e=make();m=s['match'];spatial.initialize(m,version='spatial-7')
    assert type(spatial._restore(m)) is spatial.TacticalMatchEngine


def test_displayed_number_ten_is_screened_even_when_its_role_is_not_cam():
    _,e=make();e.kick_plan=None;e.kickoff_passes=0;e.s.mode='owned';e.s.owner=16;e.s.poss_team=1
    e.pos[11:]=[75.,10.];e.s.ball=np.array([55.,43.]);e.pos[16]=e.s.ball
    e.pos[20]=[38.,30.];e.players[20]['position']='RWF';e.players[20]['role']='FWD' # away's drawn #10
    idx,target,_=e.team_targets(0)
    mids=[k for k,i in enumerate(idx) if e.players[i]['role']=='MID']
    assert min(np.linalg.norm(target[k]-np.array([35.5,30.])) for k in mids)<.01


def test_offside_touch_produces_flag_before_indirect_restart():
    s,e=make();m=s['match'];e.kick_plan=None;e.kickoff_passes=0;e.pos[:]=[30.,5.]
    e.pos[0]=[3.,34.];e.pos[11]=[103.,34.];e.pos[12]=[80.,34.]
    e.pos[1]=[60.,34.];e.pos[10]=[85.,34.];e.s.owner=1;e.s.ball=e.pos[1].copy();e.s.mode='owned';e.s.poss_team=0;e.s.dead_kind=None
    e.pass_ball(1,10,e.pos[10].copy());e.s.ball=np.array([84.4,34.]);e.s.ball_v=np.array([2.,0.]);e.s.no_touch={};e.s.t=10
    m['spatial_private']=spatial._serialize(e,100)
    for _ in range(5):
        spatial.advance(s,.1)
        if m.get('presentation'):break
    assert m['presentation']['kind']=='incident_pending'
    assert m['presentation']['queue'][0]['type']=='offside'
    assert m['presentation']['next']['restart']=='free_kick'
    assert m['spatial_private']['restart_info']['indirect']


def test_penalty_setup_remains_at_full_time_until_kick_finishes():
    s,e=make();m=s['match'];spm=spatial._timing(m)[1];start=2300;deadline=start+int(46*spm/spatial.DT)
    e.s.period=2;e.attack_dir=[-1,1];e.kick_plan=None;e.kickoff_passes=0;e.s.t=deadline*spatial.DT
    spot=e.raw(np.array([90.,20.]),0);e.s.ball=spot.copy();e.go_dead('penalty',0,spot);e.activate_restart()
    m['clock']={'half':2,'start':start,'lost':0.,'announced':1,'deadline':deadline}
    m['spatial_private']=spatial._serialize(e,deadline)
    for _ in range(80):
        spatial.advance(s,1)
        if any(ev['type']=='shot' and ev.get('set_piece')=='penalty' for ev in m['events']):break
        assert m['status']=='live'
    else:pytest.fail('penalty not taken')


def test_false_winger_uses_fullbacks_and_false_nine_releases_wingers():
    _,e=make();e.kick_plan=None;e.kickoff_passes=0;e.s.mode='owned';e.s.owner=5;e.s.poss_team=0
    e.s.ball=np.array([65.,20.]);e.pos[5]=e.s.ball
    idx,base,_=e.team_targets(0)
    e.tactics[0]['adv_attack_1']='false_winger';_,wing,_=e.team_targets(0)
    fullbacks=[k for k,i in enumerate(idx) if e.players[i]['position'] in ('LB','RB')]
    assert fullbacks and all(wing[k,0]>base[k,0]+4 for k in fullbacks)
    e.tactics[0]['adv_attack_1']='false_9';_,nine,_=e.team_targets(0)
    wingers=[k for k,i in enumerate(idx) if e.players[i]['position'] in ('LWF','RWF')]
    assert wingers and all(nine[k,0]>base[k,0]+4 for k in wingers)


def test_centering_targets_produces_contestable_cross_not_auto_goal():
    _,e=make();e.kick_plan=None;e.kickoff_passes=0;e.s.mode='owned';e.s.owner=8;e.s.poss_team=0;e.s.dead_kind=None
    e.pos[8]=[70.,8.];e.pos[10]=[92.,34.];e.s.ball=e.pos[8].copy()
    e.tactics[0]['adv_attack_1']='centering_targets';e.pass_ball(8,10,e.pos[10].copy())
    assert e.s.flight and e.s.flight.lofted and e.s.flight.event.get('cross') and e.score==[0,0]
    assert e.s.flight.event.get('outcome') is None


def test_gegenpress_window_is_persisted_and_expires():
    s,e=make();m=s['match'];e.kick_plan=None;e.kickoff_passes=0;e.s.t=20
    e.tactics[0]['adv_defence_1']='gegenpress';m['tactics'][m['home']]['adv_defence_1']='gegenpress'
    e.s.poss_team=0;e.gain(17);assert e.transitions['0']==20
    e.s.ball=np.array([45.,34.]);e.pos[17]=e.s.ball
    for i in range(1,11):
        if e.players[i]['role']=='MID':e.pos[i]=[45.,34.]
    _,early,_=e.team_targets(0);e.s.t=30;_,late,_=e.team_targets(0)
    assert np.max(np.linalg.norm(early-late,axis=1))>.1
    m['spatial_private']=spatial._serialize(e,300);assert spatial._restore(m).transitions['0']==20


def test_contestable_cross_can_be_headed_after_actual_contact():
    _,e=make();e.kick_plan=None;e.kickoff_passes=0;e.s.mode='owned';e.s.owner=8;e.s.poss_team=0;e.s.dead_kind=None
    e.pos[8]=[70.,8.];e.pos[10]=[92.,34.];e.s.ball=e.pos[8].copy();e.tactics[0]['adv_attack_1']='centering_targets'
    e.pass_ball(8,10,e.pos[10].copy());e.s.flight.event['offside_at_kick']=[]
    e.s.ball=e.pos[10].copy();e.s.ball_z=2.;e.take(10)
    assert e.s.flight and e.s.flight.kind=='shot' and e.s.flight.event.get('header')
    assert e.score==[0,0]


def test_new_demo_seed_refuses_to_overwrite_existing_file(tmp_path):
    import os,subprocess,sys
    path=tmp_path/'existing.db';path.write_bytes(b'not a demo')
    result=subprocess.run([sys.executable,'-m','scripts.seed_tactical_demo','--db',str(path)],
                          env={**os.environ,'DEMO_MODE':'true'},capture_output=True,text=True)
    assert result.returncode!=0 and path.read_bytes()==b'not a demo'
