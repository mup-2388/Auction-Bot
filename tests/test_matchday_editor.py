import copy
import json

import numpy as np
import pytest

from app import simulation as sim, spatial
from test_domain import make_match_for_changes


def queue(m, s, uid, count=1):
    old=m['lineups'][uid][:]
    new=old[:]
    new[1:1+count]=m['bench'][uid][1:1+count]
    sim.request_lineup_change(s,uid,new,old)
    return old,new


def make_throw(s):
    m=s['match'];e=spatial._restore(m);e.kickoff_passes=0
    e.s.ball=np.array([55.,68.2]);e.go_dead('throw_in',0,e.s.ball.copy())
    m['spatial_private']=spatial._serialize(e,100)


def advance_until(s, kind, seconds=1):
    for _ in range(30):
        if s['match'].get('presentation',{}).get('kind')==kind:return
        spatial.advance(s,seconds)
    pytest.fail(f'{kind} did not appear')


def test_public_live_snapshot_keeps_early_real_incidents_and_ratings_without_private_state(monkeypatch):
    monkeypatch.setenv('DEMO_MODE','true')
    from app.main import public_match
    s=make_match_for_changes();m=s['match'];uid=m['home'];pid=m['lineups'][uid][1]
    sim.record_performance(m,uid,pid,'goals')
    sim.add(m,'goal','actual goal',uid,pid,assist=m['lineups'][uid][2])
    for _ in range(25):sim.add(m,'pass','later pass',uid,pid)
    m['_substitution_notice']=[{'team':uid,'players_in':['private']}]
    before=copy.deepcopy(m)
    result=public_match(m)
    assert m==before and 'performance' not in result and 'spatial_private' not in result
    assert '_substitution_notice' not in result
    assert len(result['events'])==20 and not any(e['type']=='goal' for e in result['events'])
    assert any(e['type']=='goal' and e['assist']==m['lineups'][uid][2] for e in result['live_incidents'])
    assert next(r for r in result['live_ratings'][uid] if r['player']==pid)['events']['goals']==1
    assert all(r['player'] not in m['bench'][uid] for r in result['live_ratings'][uid])


@pytest.mark.parametrize('speed',[1,2,4])
def test_both_teams_group_at_stoppage_and_resume_restart(speed):
    s=make_match_for_changes();m=s['match'];m['speed']=speed
    selections={uid:queue(m,s,uid,2) for uid in (m['home'],m['away'])}
    make_throw(s);spatial.advance(s,speed)
    assert m['presentation']['kind']=='restart_pending'
    assert m['world']['frames'][-1]['ball'][1]>1
    assert all(m['subs'][uid]==2 for uid in selections)
    # Saving and reloading mid-stoppage preserves the same grouped presentation.
    restored=json.loads(json.dumps(s));advance_until(s,'substitution',speed);advance_until(restored,'substitution',speed)
    assert restored['match']['presentation']==m['presentation']
    p=m['presentation'];assert [x['team'] for x in p['changes']]==[m['home'],m['away']]
    for change in p['changes']:
        old,new=selections[change['team']]
        assert set(change['players_in'])==set(new)-set(old)
        assert set(change['players_out'])==set(old)-set(new)
    assert p['next']['kind']=='restart'
    steps=m['spatial_private']['steps'];spatial.advance(s,3*speed)
    assert m['presentation']['kind']=='substitution' and m['spatial_private']['steps']==steps
    spatial.advance(s,speed);assert m['presentation']['kind']=='restart'
    assert m['spatial_private']['steps']==steps


def test_position_only_changes_have_no_substitution_popup():
    s=make_match_for_changes();m=s['match'];uid=m['home'];old=m['lineups'][uid][:];new=old[:]
    new[1],new[2]=new[2],new[1];sim.request_lineup_change(s,uid,new,old);make_throw(s)
    spatial.advance(s,1);advance_until(s,'restart')
    assert m['subs'][uid]==0 and m['lineups'][uid]==new
    assert not any(e['type']=='substitution' for e in m['events'])
    assert not m.get('_substitution_notice')


def test_late_submission_during_popup_is_applied_before_restart():
    s=make_match_for_changes();m=s['match'];queue(m,s,m['home']);make_throw(s)
    advance_until(s,'substitution');queue(m,s,m['away']);spatial.advance(s,4)
    assert m['presentation']['kind']=='substitution'
    assert [x['team'] for x in m['presentation']['changes']]==[m['home'],m['away']]
    assert m['presentation']['next']['kind']=='restart'
    spatial.advance(s,4);assert m['presentation']['kind']=='restart'
    assert m['subs'][m['home']]==m['subs'][m['away']]==1


@pytest.mark.parametrize('presentation',['goal','halftime'])
def test_goal_and_halftime_group_queued_substitutions_before_resuming(presentation):
    s=make_match_for_changes();m=s['match']
    for uid in (m['home'],m['away']):queue(m,s,uid)
    m['presentation']={'kind':presentation,'remaining':.2}
    if presentation=='goal':m['presentation'].update(team=m['home'],player=m['lineups'][m['home']][1],score=[1,0])
    spatial.advance(s,1)
    assert m['presentation']['kind']=='substitution'
    assert {x['team'] for x in m['presentation']['changes']}=={m['home'],m['away']}
    assert len(m['world']['frames'])==1 and m['world']['frames'][0]['ball']==[.5,.5]
    spatial.advance(s,4);assert not m.get('presentation')


def test_stale_or_sent_off_requests_never_produce_false_substitution():
    s=make_match_for_changes();m=s['match'];uid=m['home'];old,new=queue(m,s,uid)
    m.setdefault('dismissed',{}).setdefault(uid,[]).append(old[1])
    make_throw(s);m['spatial_private']['dismissed_ids']=[old[1]]
    spatial.advance(s,1);advance_until(s,'restart')
    assert m['subs'][uid]==0 and m['lineups'][uid]==old
    assert not any(e['type']=='substitution' for e in m['events'])


def test_submission_while_dead_ball_frame_is_buffered_is_grouped():
    s=make_match_for_changes();m=s['match'];queue(m,s,m['home']);make_throw(s)
    e=spatial._restore(m);e.activate_restart();m['spatial_private']=spatial._serialize(e,100)
    spatial.advance(s,1);assert m['presentation']['kind']=='substitution_pending'
    queue(m,s,m['away']);advance_until(s,'substitution')
    assert {x['team'] for x in m['presentation']['changes']}=={m['home'],m['away']}
    assert m['subs'][m['home']]==m['subs'][m['away']]==1
