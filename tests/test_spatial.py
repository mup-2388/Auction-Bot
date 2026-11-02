import copy
import json

import numpy as np

from app import simulation as sim, spatial
from app.vendor.betterball import pitch
from app.vendor.betterball.sim.engine import Flight, DT
from test_domain import make_match_for_changes as _make_match


def make_match_for_changes():
    s=_make_match();m=s['match'];m['seed']=17
    e=spatial.MatchdayEngine(seed=17);spatial._configure(e,m);e.kickoff(0)
    m['engine_version']='spatial-3';m['spatial_private']=spatial._serialize(e,0);m['world']={'frames':[spatial._frame(e)],'duration':0,'sequence':0}
    return s


def test_world_moves_and_resumes_deterministically_from_json(monkeypatch):
    monkeypatch.setenv("DEMO_MODE","true")
    from app.main import public_match
    s=make_match_for_changes();m=s['match']
    assert m['engine_version']=='spatial-3'
    before=m['world']['frames'][0]
    a=copy.deepcopy(s);b=json.loads(json.dumps(s))
    for _ in range(4): spatial.advance(a,1)
    spatial.advance(b,4)
    assert a['match']['spatial_private']==b['match']['spatial_private']
    assert a['match']['score']==b['match']['score']
    assert a['match']['stats']==b['match']['stats']
    assert a['match']['events']==b['match']['events']
    frames=a['match']['world']['frames'];assert len(frames)>1
    assert frames[-1]['players']!=before['players']
    for frame in frames:
        assert all(len(frame['players'][uid])==11 for uid in (m['home'],m['away']))
        assert all(-.05<=v<=1.05 for points in frame['players'].values() for p in points for v in p)
    assert 'spatial_private' not in public_match(m)


def test_stoppage_applies_sub_and_reconfigures_agents(monkeypatch):
    s=make_match_for_changes();m=s['match'];uid=m['home'];off=m['lineups'][uid][1];on=m['bench'][uid][1]
    sim.request_sub(s,uid,off,on)
    e=spatial._restore(m);e.go_dead('throw_in',0,np.array([30.,0.2]));m['spatial_private']=spatial._serialize(e,0)
    configs=[];original=spatial._configure
    def configure(engine,match):
        original(engine,match);configs.append(engine.ids[:])
    monkeypatch.setattr(spatial,'_configure',configure)
    spatial.advance(s,.1)
    assert m['subs'][uid]==1 and on in m['lineups'][uid] and off not in m['lineups'][uid]
    assert len(configs)>=2 and on in configs[-1] and off not in configs[-1]
    assert any(x['type']=='substitution' for x in m['events'])


def test_swept_shot_can_hit_defender_between_ticks():
    s=make_match_for_changes();e=spatial._restore(s['match'])
    e.pos[:]=[20.,5.];e.pos[12]=[80.,34.]
    e.s.ball=np.array([82.,34.]);e.s.ball_v=np.array([40.,0.]);e.s.mode='flight'
    ev={'type':'shot','outcome':None};e.s.flight=Flight(10,None,np.array([106.,34.]),False,np.array([78.,34.]),28.,ev,kind='shot')
    e.rng=np.random.default_rng(2)
    assert np.linalg.norm(e.pos[12]-e.s.ball)>.75
    e.step_shot()
    assert ev['outcome']=='blocked' and e.s.mode=='loose'


def test_penalty_at_end_continues_until_shot_resolves():
    s=make_match_for_changes();m=s['match'];e=spatial._restore(m)
    e.pos[:]=[30.,5.];e.pos[10]=[90.,34.];e.s.owner=10;e.s.mode='owned';e.s.dead_kind='penalty';e.s.decide_at=0;e.s.ball=e.pos[10].copy();e.s.t=1080.
    m['spatial_private']=spatial._serialize(e,2*spatial.STEPS_PER_HALF-1)
    spatial.advance(s,DT/spatial.SIM_PER_REAL)
    assert m['status']=='live' and m['spatial_private']['state']['flight']['event']['set_piece']=='penalty'
    for _ in range(8):
        if m['status']=='live':spatial.advance(s,3)
    assert m['status']=='finished' and any(ev['type']=='shot' and ev.get('set_piece')=='penalty' for ev in m['events'])


def test_direct_pass_xa_attribution():
    s=make_match_for_changes();m=s['match'];uid=m['home'];a,b=m['lineups'][uid][1:3]
    events=[{'type':'pass','uid':uid,'pid':a,'recipient':2,'outcome':'complete','t':4},
            {'type':'shot','uid':uid,'pid':b,'xg':.2,'t':6}]
    spatial._translate_events(m,events)
    assert m['stats'][uid]['xa']==.2 and m['events'][-1]['assist']==a


def test_halftime_changes_ends_once():
    s=make_match_for_changes();m=s['match'];e=spatial._restore(m)
    m['spatial_private']=spatial._serialize(e,spatial.STEPS_PER_HALF-1)
    spatial.advance(s,.2)
    assert m['minute']==45
    assert m['presentation']['kind']=='halftime' and m['spatial_private']['state']['period']==1
    spatial.advance(s,3)
    assert m['presentation']['kind']=='setup' and m['spatial_private']['state']['period']==2
    assert m['spatial_private']['attack_dir']==[-1,1]
    spatial.advance(s,3)
    assert not m.get('presentation')
    assert sum(ev['type']=='halftime' for ev in m['events'])==1


def test_one_complete_spatial_match_score_and_stats():
    s=make_match_for_changes();m=s['match']
    while m['status']=='live':spatial.advance(s,4)
    assert m['minute']==90 and s['fixtures'][0]['status']=='finished'
    for i,uid in enumerate((m['home'],m['away'])):
        events=[ev for ev in m['events'] if ev.get('team')==uid]
        shots=[ev for ev in events if ev['type']=='shot']
        assert len(shots)==m['stats'][uid]['shots']
        assert sum(ev['type']=='goal' for ev in events)==m['stats'][uid]['goals']==m['score'][i]
        assert abs(sum(ev['xg'] for ev in shots)-m['stats'][uid]['xg'])<.002
        assert abs(sum(ev['xg'] for ev in shots if ev.get('assist'))-m['stats'][uid]['xa'])<.002
        assert m['stats'][uid]['completed_passes']<=m['stats'][uid]['passes']
    assert len(s['match_history'])==1 and 'spatial_private' not in s['match_history'][0]


def test_new_motion_rate_and_legacy_clock_are_versioned():
    s=make_match_for_changes();m=s['match']
    spatial.advance(s,2)
    assert m['spatial_private']['steps']==60 and m['minute']==1
    old=make_match_for_changes();m=old['match'];m['engine_version']='spatial-1'
    e=spatial.SpatialEngine(seed=m['seed']);spatial._configure(e,m);e.kickoff(0)
    m['spatial_private']=spatial._serialize(e,0)
    spatial.advance(old,2)
    assert m['spatial_private']['steps']==120 and m['minute']==1
    assert isinstance(spatial._restore(m),spatial.SpatialEngine)
    assert not isinstance(spatial._restore(m),spatial.AttackingSpatialEngine)


def test_attacker_takes_plausible_shot_from_space():
    s=make_match_for_changes();e=spatial._restore(s['match'])
    e.pos[:]=[40.,5.];e.pos[10]=[93.,34.];e.pos[11]=[100.,34.]
    e.s.ball=e.pos[10].copy();e.s.owner=10;e.s.mode='owned';e.s.dead_kind=None
    e.decide()
    assert e.s.mode=='flight' and e.s.flight.kind=='shot'
    assert e.s.flight.event['outcome'] is None
    assert e.s.flight.event['distance']<30


def test_faster_football_clock_does_not_change_simulation():
    # 1x for two seconds and 2x for one second both advance six model seconds.
    a=make_match_for_changes();b=copy.deepcopy(a);b['match']['speed']=2
    spatial.advance(a,2);spatial.advance(b,2)
    assert a['match']['spatial_private']==b['match']['spatial_private']
    assert a['match']['events']==b['match']['events']
    assert a['match']['world']['duration']==2 and b['match']['world']['duration']==1


def test_attack_tuning_over_multiple_demo_seeds():
    from app.store import initial
    from scripts.demo_data import populate
    s=initial();populate(s);sim.start(s,s['fixtures'][0]['id'])
    totals=[];distances=[];defence=[];goals=0
    for seed in range(3):
        t=copy.deepcopy(s);m=t['match'];m['seed']=seed;spatial.initialize(m)
        for _ in range(140):
            if m['status']=='live':spatial.advance(t,4)
        assert m['status']=='finished' and m['minute']==90
        totals.append(sum(m['stats'][uid]['shots'] for uid in (m['home'],m['away'])))
        distances.extend(e['distance'] for e in m['events'] if e['type']=='shot')
        defence.append(sum(e['type'] in ('tackle','interception') for e in m['events']))
        goals+=sum(m['score'])
    assert min(defence)>=3 and goals>=2
    assert min(totals)>=3 and sum(totals)/len(totals)>=6
    assert any(d<20 for d in distances)


def test_wide_shot_crossing_touchline_is_a_throw_in():
    s=make_match_for_changes();e=spatial._restore(s['match'])
    e.s.ball=np.array([80.,68.5]);e.s.ball_v=np.array([15.,10.]);e.s.mode='flight';e.s.last_touch=0
    ev={'type':'shot','outcome':None};e.s.flight=Flight(10,None,np.array([106.,85.]),False,np.array([75.,64.]),30.,ev,kind='shot')
    e.step_shot()
    assert ev['outcome']=='out' and e.s.mode=='dead' and e.s.dead_kind=='throw_in'


def test_goal_announcement_freezes_then_returns_smoothly_to_center():
    s=make_match_for_changes();m=s['match'];e=spatial._restore(m)
    e.kickoff_anchors=None;e.pos[:]=[40.,5.];e.s.ball=np.array([104.,34.]);e.s.ball_v=np.array([24.,0.]);e.s.mode='flight';e.s.owner=None;e.s.last_touch=0
    event={'type':'shot','outcome':None,'uid':m['home'],'pid':e.ids[10]}
    e.s.flight=Flight(10,None,np.array([106.,34.]),False,np.array([100.,34.]),6.,event,kind='shot')
    m['spatial_private']=spatial._serialize(e,100)
    spatial.advance(s,DT/spatial.SIM_PER_REAL)
    assert m['presentation']['kind']=='goal' and m['presentation']['player']==e.ids[10]
    assert m['score']==[1,0] and m['status']=='live'
    steps=m['spatial_private']['steps'];spatial.advance(s,2)
    assert m['presentation']['kind']=='goal' and m['spatial_private']['steps']==steps
    spatial.advance(s,2);assert m['presentation']['kind']=='setup'
    start=m['world']['frames'][-1]['ball'];spatial.advance(s,1)
    middle=m['world']['frames'][-1]['ball']
    assert middle!=start and middle!=[.5,.5]
    spatial.advance(s,2);assert not m.get('presentation') and m['world']['frames'][-1]['ball']==[.5,.5]
    assert m['spatial_private']['steps']==steps


def test_referee_penalty_red_card_and_sent_off_player_excluded():
    # Find deterministic draws for foul and a straight red without mocking the RNG state.
    seed=next(k for k in range(200000) if (lambda x:x[0]<.035 and x[1]<.003)(np.random.default_rng(k).random(2)))
    s=make_match_for_changes();m=s['match'];e=spatial._restore(m);e.rng=np.random.default_rng(seed)
    e.pos[:]=[30.,5.];e.pos[10]=[90.,34.];e.pos[12]=[90.,34.5]
    e.s.owner=10;e.s.mode='owned';e.s.ball=e.pos[10].copy();e.check_pressure_and_tackles()
    sent=e.ids[12];uid=e.uids[1]
    assert e.s.mode=='dead' and e.s.dead_kind=='penalty'
    assert sent in e.dismissed_ids and any(x['type']=='red_card' for x in e.events)
    assert 12 not in e.opps(0) and _frame_index(e,uid,1) is None
    spatial._set_discipline(m,e);off=m['lineups'][uid][1];on=m['bench'][uid][1]
    import pytest
    with pytest.raises(sim.RuleError,match='sent-off'):sim.request_sub(s,uid,off,on)
    m['spatial_private']=spatial._serialize(e,50);restored=spatial._restore(m)
    assert sent in restored.dismissed_ids and 12 not in restored.opps(0)


def _frame_index(e,uid,index):
    return spatial._frame(e)['players'][uid][index]


def test_referee_awards_real_boundary_restarts():
    s=make_match_for_changes();e=spatial._restore(s['match'])
    e.s.last_touch=0;e.s.ball=np.array([55.,68.1]);e.ball_out()
    assert e.s.dead_kind=='throw_in' and e.s.poss_team==1
    e.s.last_touch=1;e.s.ball=np.array([105.1,40.]);e.ball_out()
    assert e.s.dead_kind=='corner' and e.s.poss_team==0


def test_half_time_waits_for_penalty_to_finish():
    s=make_match_for_changes();m=s['match'];e=spatial._restore(m)
    e.kickoff_anchors=None;e.pos[:]=[30.,5.];e.pos[10]=[90.,34.]
    e.s.owner=10;e.s.mode='owned';e.s.dead_kind='penalty';e.s.decide_at=0;e.s.ball=e.pos[10].copy()
    e.s.t=(spatial.STEPS_PER_HALF-1)*DT
    m['spatial_private']=spatial._serialize(e,spatial.STEPS_PER_HALF-1)
    spatial.advance(s,DT/spatial.SIM_PER_REAL)
    assert m['minute']==45 and m['spatial_private']['state']['flight']['event']['set_piece']=='penalty'
    assert not m.get('presentation')
    spatial.advance(s,2)
    assert m['minute']==45 and m['presentation']['kind'] in ('halftime','goal')
    for _ in range(5):
        if m.get('presentation'):spatial.advance(s,4)
    assert m['spatial_private']['state']['period']==2 and m['minute']==45
    assert any(ev['type']=='shot' and ev.get('set_piece')=='penalty' for ev in m['events'])


def test_second_yellow_sends_player_off_and_persists():
    seed=next(k for k in range(10000) if (lambda x:x[0]<.035 and .003<=x[1]<.20)(np.random.default_rng(k).random(2)))
    s=make_match_for_changes();m=s['match'];e=spatial._restore(m);e.rng=np.random.default_rng(seed)
    e.pos[:]=[30.,5.];e.pos[10]=[90.,34.];e.pos[12]=[90.,34.5]
    e.s.owner=10;e.s.mode='owned';e.s.ball=e.pos[10].copy();e.bookings[e.ids[12]]=1
    e.check_pressure_and_tackles()
    assert [x['type'] for x in e.events if x['type'] in ('yellow_card','red_card')]==['yellow_card','red_card']
    m['spatial_private']=spatial._serialize(e,100)
    replay=spatial._restore(m)
    assert replay.bookings[e.ids[12]]==2 and e.ids[12] in replay.dismissed_ids


def test_goal_presentation_and_setup_survive_serialization():
    s=make_match_for_changes();m=s['match']
    m['presentation']={'kind':'goal','remaining':3.5,'player':m['lineups'][m['home']][10],'team':m['home'],'score':[1,0]}
    m['score']=[1,0];m['spatial_private']['score']=[1,0]
    m['spatial_private']['state']['mode']='pause';m['spatial_private']['state']['poss_team']=1
    a=copy.deepcopy(s);b=json.loads(json.dumps(s))
    for _ in range(8):
        spatial.advance(a,1);spatial.advance(b,1)
        assert a['match']['score']==b['match']['score']
        assert a['match']['world']==b['match']['world']
        assert a['match']['spatial_private']==b['match']['spatial_private']
        assert a['match'].get('presentation')==b['match'].get('presentation')
    assert not a['match'].get('presentation')


def test_previous_spatial_version_keeps_its_existing_halftime_flow():
    s=make_match_for_changes();m=s['match'];m['engine_version']='spatial-2'
    e=spatial.AttackingSpatialEngine(seed=m['seed']);spatial._configure(e,m);e.kickoff(0)
    m['spatial_private']=spatial._serialize(e,spatial.STEPS_PER_HALF-1)
    spatial.advance(s,.2)
    assert m['spatial_private']['state']['period']==2 and not m.get('presentation')
    assert isinstance(spatial._restore(m),spatial.AttackingSpatialEngine)
    assert not isinstance(spatial._restore(m),spatial.MatchdayEngine)


def test_keeper_parry_can_go_wide_for_a_corner():
    s=make_match_for_changes();e=spatial._restore(s['match']);e.rng=np.random.default_rng(3)
    e.pos[:]=[30.,5.];e.pos[11]=[103.,34.]
    e.s.ball=np.array([103.,34.]);e.s.ball_v=np.array([20.,0.]);e.s.mode='flight'
    ev={'type':'shot','outcome':None};e.s.flight=Flight(10,None,np.array([106.,34.]),False,np.array([95.,34.]),11.,ev,kind='shot')
    e.step_shot()
    assert ev['outcome']=='saved' and e.s.mode=='loose' and e.s.last_touch==1
    for _ in range(30):
        if e.s.mode=='dead':break
        e.step_ball();e.s.t+=DT
    assert e.s.mode=='dead' and e.s.dead_kind=='corner' and e.s.poss_team==0


def test_goal_announcement_still_runs_when_substitution_was_pending():
    s=make_match_for_changes();m=s['match'];uid=m['home'];off=m['lineups'][uid][1];on=m['bench'][uid][1]
    sim.request_sub(s,uid,off,on)
    e=spatial._restore(m);e.kickoff_anchors=None;e.pos[:]=[40.,5.];e.s.ball=np.array([104.,34.]);e.s.ball_v=np.array([24.,0.]);e.s.mode='flight';e.s.owner=None;e.s.last_touch=0
    event={'type':'shot','outcome':None,'uid':uid,'pid':e.ids[10]}
    e.s.flight=Flight(10,None,np.array([106.,34.]),False,np.array([100.,34.]),6.,event,kind='shot')
    m['spatial_private']=spatial._serialize(e,100)
    spatial.advance(s,DT/spatial.SIM_PER_REAL)
    assert m['score']==[1,0] and m['presentation']['kind']=='goal'
    assert m['subs'][uid]==1 and on in m['lineups'][uid]
    assert sum(ev['type']=='goal' for ev in m['events'])==1
