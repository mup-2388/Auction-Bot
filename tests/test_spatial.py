import copy
import json

import numpy as np

from app import simulation as sim, spatial
from app.vendor.betterball import pitch
from app.vendor.betterball.sim.engine import Flight, DT
from test_domain import make_match_for_changes as _make_match


def make_match_for_changes():
    s=_make_match();s['match']['seed']=17;spatial.initialize(s['match']);return s


def test_world_moves_and_resumes_deterministically_from_json(monkeypatch):
    monkeypatch.setenv("DEMO_MODE","true")
    from app.main import public_match
    s=make_match_for_changes();m=s['match']
    assert m['engine_version']=='spatial-1'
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
    spatial.advance(s,3)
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
    assert m['spatial_private']['state']['period']==2
    assert m['spatial_private']['attack_dir']==[-1,1]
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
