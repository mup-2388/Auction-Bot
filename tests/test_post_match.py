import copy
import json

import numpy as np
import pytest

from app import simulation as sim, spatial
from app.main import public_match
from app.vendor.betterball import pitch
from test_domain import make_match_for_changes


@pytest.mark.parametrize('team,period,side',[(a,b,c) for a in (0,1) for b in (1,2) for c in (0,68)])
def test_throw_in_release_stays_in_pitch_for_both_sides_teams_and_halves(team,period,side):
    s=make_match_for_changes();m=s['match'];spatial.initialize(m,version='spatial-9');assert m['engine_version']=='spatial-9'
    for seed in range(25):
        e=spatial._restore(m);e.rng=np.random.default_rng(seed);e.attack_dir=[1,-1] if period==1 else [-1,1]
        e.s.period=period;e.kick_plan=None;e.kickoff_passes=0
        spot=np.array([50.,.2 if side==0 else 67.8]);e.s.ball=spot.copy();e.go_dead('throw_in',team,spot);e.activate_restart()
        taker=e.s.dead_taker;receiver=next(j for j in e.setpiece['critical'] if e.team[j]==team and j!=taker)
        e.s.mode='owned';e.s.owner=taker;e.s.dead_kind='throw_in'
        # Challenge both source/target handling with a player/ball slightly beyond touch.
        e.pos[taker]=[50.,-.4 if side==0 else 68.4];e.s.ball=e.pos[taker].copy();e.pos[receiver]=[58.,-.5 if side==0 else 68.5]
        e.pass_ball(taker,receiver,e.pos[receiver].copy());f=e.s.flight
        assert f and f.event['set_piece']=='throw_in' and f.event['offside_at_kick']==[]
        assert pitch.in_bounds(f.start) and pitch.in_bounds(f.target)
        for _ in range(5):
            e.step_ball();e.s.t+=.1
            assert pitch.in_bounds(e.s.ball), 'throw immediately left the field'
            if e.s.mode!='flight':break


def test_throw_in_setup_and_flight_roundtrip_and_commentary():
    s=make_match_for_changes();m=s['match'];e=spatial._restore(m);e.kick_plan=None;e.kickoff_passes=0
    e.s.ball=np.array([45.,-.2]);e.go_dead('throw_in',0,np.array([45.,.2]));e.activate_restart()
    m['spatial_private']=spatial._serialize(e,50)
    a=copy.deepcopy(s);b=json.loads(json.dumps(s))
    for _ in range(150):
        spatial.advance(a,.5);spatial.advance(b,.5)
        assert a['match']['spatial_private']==b['match']['spatial_private']
        throws=[v for v in a['match']['events'] if v['type']=='pass' and v.get('set_piece')=='throw_in']
        if throws:break
    assert throws and 'takes the throw-in' in throws[-1]['text']
    assert not any(e['type']=='throw_in' for e in a['match']['events'][a['match']['events'].index(throws[-1])+1:])


def test_goal_assist_and_ratings_use_recorded_events_across_batches():
    s=make_match_for_changes();m=s['match'];e=spatial._restore(m);uid=m['home'];passer=m['lineups'][uid][8];shooter=m['lineups'][uid][10]
    # Simulate a pass completing in a later batch, then a shot and goal in separate batches.
    ev={'type':'pass','uid':uid,'pid':passer,'recipient':10,'receiver':10,'outcome':'complete','t':10}
    spatial._translate_events(m,[],previous_pass=ev)
    spatial._translate_events(m,[{'type':'shot','uid':uid,'pid':shooter,'xg':.3,'t':12,'period':1}])
    restored=json.loads(json.dumps(m));spatial._translate_events(restored,[{'type':'goal','uid':uid,'pid':shooter,'t':13,'period':1}])
    goal=restored['events'][-1];assert goal['assist']==passer
    assert restored['performance'][uid][passer]['assists']==1
    assert restored['performance'][uid][passer]['completed_passes']==1
    assert restored['performance'][uid][shooter]['goals']==1
    assert 'performance' not in public_match(restored) and 'spatial_shot_assist' not in public_match(restored)
    sim.finish_match(s,restored,123)
    ratings={r['player']:r for r in restored['ratings'][uid]}
    assert ratings[shooter]['rating']==7.6 and ratings[passer]['rating']==7.6
    assert ratings[passer]['events']['assists']==1
    assert s['match_history'][-1]['events'][-2]['assist']==passer


def test_no_assist_from_previous_unrelated_shot():
    s=make_match_for_changes();m=s['match'];uid=m['home'];p1,p2=m['lineups'][uid][8:10]
    m['spatial_shot_assist']={'player':p1,'team':uid,'assist':p2}
    spatial._translate_events(m,[{'type':'goal','uid':uid,'pid':p2,'t':13,'period':1}])
    assert 'assist' not in m['events'][-1]


def test_ratings_track_substitutes_not_unused_bench_and_legacy_has_no_fabricated_ratings():
    s=make_match_for_changes();m=s['match'];uid=m['home'];old=m['lineups'][uid][:];on=m['bench'][uid][1];off=old[4]
    new=old[:];new[4]=on;sim.request_lineup_change(s,uid,new,old);sim.apply_subs(m)
    sim.record_performance(m,uid,on,'goals');sim.finish_match(s,m,1)
    rows={r['player']:r for r in m['ratings'][uid]}
    assert rows[off]['starter'] and not rows[on]['starter'] and rows[on]['rating']==7.6
    assert all(pid not in rows for pid in m['bench'][uid])
    legacy=make_match_for_changes();m=legacy['match'];m.pop('performance');sim.finish_match(legacy,m,1)
    assert 'ratings' not in m and 'ratings' not in legacy['match_history'][-1]


def test_old_spatial8_engine_retains_dispatch():
    s=make_match_for_changes();m=s['match'];spatial.initialize(m,version='spatial-8')
    assert type(spatial._restore(m)) is spatial.MatchRealismEngine


def test_complete_varied_match_report_matches_simulated_events():
    from app.store import initial
    from scripts.tactical_demo_data import populate_varied
    s=initial();populate_varied(s);sim.start(s,s['fixtures'][0]['id']);m=s['match'];m['seed']=17;spatial.initialize(m);m['speed']=4
    for _ in range(300):
        spatial.advance(s,4)
        if m['status']=='finished':break
    assert m['status']=='finished'
    for n,uid in enumerate((m['home'],m['away'])):
        goals=[e for e in m['events'] if e['type']=='goal' and e['team']==uid]
        rows=m['ratings'][uid]
        assert len(goals)==m['score'][n]==sum(r['events'].get('goals',0) for r in rows)
        assert sum(bool(e.get('assist')) for e in goals)==sum(r['events'].get('assists',0) for r in rows)
        assert sum(r['events'].get('completed_passes',0) for r in rows)==m['stats'][uid]['completed_passes']
        assert sum(r['events'].get('shots',0) for r in rows)==m['stats'][uid]['shots']
        assert sum(r['events'].get('shots_on_target',0) for r in rows)==m['stats'][uid]['on_target']
        assert sum(r['events'].get('xg',0) for r in rows)==pytest.approx(m['stats'][uid]['xg'],abs=.001)
        assert sum(r['events'].get('xa',0) for r in rows)==pytest.approx(m['stats'][uid]['xa'],abs=.001)
        assert sum(r['events'].get('offsides',0) for r in rows)==m['stats'][uid]['offsides']
        assert all(r['events'].get('completed_passes',0)+r['events'].get('failed_passes',0)<=r['events'].get('passes',0) for r in rows)
    assert s['match_history'][-1]['ratings']==m['ratings']


@pytest.mark.parametrize('side',[0,68])
def test_throw_in_ball_offset_stays_on_field_before_release(side):
    s=make_match_for_changes();e=spatial._restore(s['match']);e.kick_plan=None;e.kickoff_passes=0
    spot=np.array([40.,.2 if side==0 else 67.8]);e.s.ball=spot.copy();e.go_dead('throw_in',0,spot);e.activate_restart()
    taker=e.s.dead_taker;e.s.mode='owned';e.s.owner=taker;e.s.dead_kind='throw_in';e.s.decide_at=e.s.t+1
    e.pos[taker]=spot.copy();e.vel[taker]=[0.,-3. if side==0 else 3.]
    e.step_ball();assert e.s.mode=='owned' and pitch.in_bounds(e.s.ball)


def test_turnover_recovery_clears_assist_candidate():
    s=make_match_for_changes();m=s['match'];uid=m['home'];passer,shooter=m['lineups'][uid][8:10]
    m['spatial_last_pass']={uid:{'passer':passer,'receiver':shooter,'time':10}}
    spatial._translate_events(m,[{'type':'ball_recovery','uid':m['away'],'pid':m['lineups'][m['away']][3],'t':11}])
    spatial._translate_events(m,[{'type':'shot','uid':uid,'pid':shooter,'xg':.2,'t':12,'period':1},
                                 {'type':'goal','uid':uid,'pid':shooter,'t':13,'period':1}])
    assert 'assist' not in m['events'][-1] and m['stats'][uid]['xa']==0
