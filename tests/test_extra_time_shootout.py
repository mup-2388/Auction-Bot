import copy
import json
import numpy as np
import pytest
from app import spatial, simulation as sim, domain as d, main
from test_domain import make_match_for_changes


def match(stage='Knockout'):
    s=make_match_for_changes();s['fixtures'][0]['stage']=stage;s['format']='knockout' if stage=='Knockout' else 'league'
    return s


def whistle(s,half,score=(0,0)):
    m=s['match'];e=spatial._restore(m);steps=m['spatial_private']['steps']+200
    e.s.period=half;e.s.mode='dead';e.s.dead_kind='throw_in';e.s.flight=None;e.s.poss_team=0;e.s.ball=np.array([20.,0.]);e.score=list(score)
    m['score']=list(score);length=spatial._period_clock(half)[1];start=steps-int((length+1)*spatial._timing(m)[1]/spatial.DT)
    m['clock']={'half':half,'start':start,'lost':0.,'announced':1,'deadline':steps}
    m['spatial_private']=spatial._serialize(e,steps)
    spatial.advance(s,.1)


def test_tied_knockout_plays_two_extra_halves_before_shootout():
    s=match();m=s['match'];whistle(s,2)
    assert m['status']=='live' and m['presentation']['kind']=='extra_time_break'
    assert not m.get('shootout') and s['fixtures'][0]['status']=='live'
    spatial.advance(s,4);assert m['clock']['half']==3 and m['minute']==90
    start=m['clock']['start'];length=int(15*spatial._timing(m)[1]/spatial.DT)
    spatial._set_clock(m,start+length-1);assert m['minute']==104
    spatial._set_clock(m,start+length);assert m['minute']==105 and m['clock_label']=='105+1'
    whistle(s,3,(1,0));assert m['presentation']['kind']=='extra_time_halftime' and m['status']=='live'
    spatial.advance(s,4);assert m['clock']['half']==4 and m['minute']==105
    # Even a lead at the interval must play the second period in full.
    whistle(s,4,(1,1));assert m['status']=='live' and m['shootout']['phase']=='intro'
    assert m['minute']==120 and m['score']==[1,1] and not m.get('ratings')


def test_league_draw_and_knockout_regulation_win_finish_normally():
    league=match('League');whistle(league,2)
    assert league['match']['status']=='finished' and not league['match'].get('extra_time') and league['fixtures'][0]['winner'] is None
    win=match();whistle(win,2,(1,0));assert win['match']['status']=='finished' and win['fixtures'][0]['winner']==win['match']['home']


def test_non_tied_extra_time_finishes_at_120_without_shootout():
    s=match();m=s['match'];whistle(s,2);spatial.advance(s,4);whistle(s,3,(1,0));spatial.advance(s,4)
    whistle(s,4,(1,0));assert m['status']=='finished' and m['minute']==120 and 'shootout' not in m
    assert s['fixtures'][0]['winner']==m['home'] and any(e['type']=='fulltime' and e['minute']==120 for e in m['events'])


def kicks(values):return [{'team':team,'outcome':result} for team,result in values]


def test_early_clinch_and_sudden_death_rules():
    teams=['a','b'];seq=[]
    for a,b in [('goal','off_target'),('goal','saved'),('goal','off_target')]:
        seq.append(('a',a));seq.append(('b',b))
    assert spatial.shootout_winner(teams,kicks(seq[:-1])) is None
    assert spatial.shootout_winner(teams,kicks(seq))=='a'
    draw=[('a','goal'),('b','goal')]*5
    assert spatial.shootout_winner(teams,kicks(draw)) is None
    assert spatial.shootout_winner(teams,kicks(draw+[('a','goal')])) is None
    assert spatial.shootout_winner(teams,kicks(draw+[('a','goal'),('b','saved')]))=='a'
    assert spatial.shootout_winner(teams,kicks(draw+[('a','saved'),('b','goal')]))=='b'


def test_shootout_is_sequential_physical_saved_and_separate_from_match_stats():
    s=match();m=s['match'];m['minute']=120;m['clock']['half']=4;spatial._begin_shootout(s)
    stats=copy.deepcopy(m['stats']);score=m['score'][:];prev=0;phases=set();teams=[m['home'],m['away']]
    e=spatial._restore(m);dismissed=m['lineups'][m['away']][2];e.dismissed_ids.add(dismissed);m['dismissed']={m['away']:[dismissed]}
    # Reinitialise after dismissal so the eligibility list reduces equally.
    m['spatial_private']=spatial._serialize(e,m['spatial_private']['steps']);m.pop('shootout');m.pop('_shootout_private');spatial._begin_shootout(s)
    eligible=m['_shootout_private']['eligible'];assert len(eligible[teams[0]])==len(eligible[teams[1]])==10
    assert dismissed not in eligible[teams[1]]
    for _ in range(200):
        spatial.advance(s,3);so=m['shootout'];phases.add(so['phase'])
        assert m['score']==score and m['stats']==stats
        public=main.public_match(m);assert '_shootout_private' not in public
        if so['phase']=='flight':
            assert len(m['world']['frames'])>2
            assert len(so['kicks'])==prev  # no result revealed before flight finishes
        if len(so['kicks'])>prev:
            assert len(so['kicks'])==prev+1;prev+=1
            assert so['kicks'][-1]['player'] in eligible[so['kicks'][-1]['team']]
            if prev>1:assert so['kicks'][-1]['team']!=so['kicks'][-2]['team']
        if m['status']=='finished':break
    assert m['status']=='finished' and {'setup','runup','flight','result','complete'}<=phases
    assert so['winner']==s['fixtures'][0]['winner'] and len(s['match_history'])==1
    assert [s['fixtures'][0]['home_penalties'],s['fixtures'][0]['away_penalties']]==so['score']
    assert len([e for e in m['events'] if e['type']=='shootout_kick'])==len(so['kicks'])
    assert all(e['type']!='goal' for e in m['events'])
    assert 'shootout' in s['match_history'][0] and '_shootout_private' not in s['match_history'][0]


def test_shootout_roundtrip_resume_and_no_lineup_changes():
    a=match();m=a['match'];m['minute']=120;m['clock']['half']=4;spatial._begin_shootout(a)
    for _ in range(3):spatial.advance(a,3)
    b=json.loads(json.dumps(a));uid=m['home']
    with pytest.raises(d.RuleError,match='closed during the shootout'):
        sim.request_lineup_change(a,uid,m['lineups'][uid],m['lineups'][uid])
    for _ in range(100):
        spatial.advance(a,3);spatial.advance(b,3)
        assert a['match']['shootout']==b['match']['shootout']
        if a['match']['status']=='finished':break
    assert a['match']['status']==b['match']['status']=='finished'


def test_actual_extra_time_engine_runs_both_full_periods():
    s=match();m=s['match'];whistle(s,2);seen=set();furthest={3:0,4:0}
    for _ in range(1000):
        sim.step(s)
        half=m['clock']['half'];seen.add(half)
        if half in furthest:furthest[half]=max(furthest[half],m['minute'])
        if m['status']=='finished':break
    assert m['status']=='finished' and {3,4}<=seen
    assert furthest[3]>=104 and furthest[4]>=119
    assert any(e['type']=='extra_time_halftime' for e in m['events'])
    assert any(e['type']=='fulltime' and e['minute']==120 for e in m['events'])
    if m['score'][0]==m['score'][1]:assert m['shootout']['status']=='complete'


def test_goal_at_expired_regulation_goes_to_extra_time_not_random_winner():
    s=match();m=s['match'];e=spatial._restore(m);e.s.period=2
    steps=3000;m['score']=[1,1];e.score=[1,1]
    m['clock']={'half':2,'start':500,'deadline':steps,'lost':1,'announced':1}
    m['spatial_private']=spatial._serialize(e,steps);m['presentation']={'kind':'goal','remaining':.01}
    spatial.advance(s,1)
    assert m['status']=='live' and m['presentation']['kind']=='extra_time_break' and not m.get('shootout')


def test_completed_shootout_reports_120_minutes():
    s=match();m=s['match'];uid=m['home'];pid=m['lineups'][uid][1];m['minute']=120;m['clock']['half']=4
    spatial._begin_shootout(s)
    for _ in range(200):
        spatial.advance(s,3)
        if m['status']=='finished':break
    report=s['match_history'][0]
    assert main.recorded_appearance(report,uid,pid,{'starter':True})['minutes']==120


def test_quick_sim_runs_each_shootout_kick_and_saves_report(monkeypatch):
    from contextlib import contextmanager
    s=match();m=s['match'];m['minute']=120;m['clock']['half']=4;spatial._begin_shootout(s);m['status']='paused'
    main.perform(s,'quick_sim',{'match_id':m['id']},{'id':'1'},True)
    @contextmanager
    def transaction():yield s
    monkeypatch.setattr(main.store,'transaction',transaction)
    for _ in range(100):
        result=main.quick_sim_batch(m['id'])
        if result!='running':break
    assert result=='finished' and m['quick_sim']['status']=='complete'
    so=m['shootout'];assert len(so['kicks'])>=6 and so['winner']==s['fixtures'][0]['winner']
    assert len([e for e in s['match_history'][0]['events'] if e['type']=='shootout_kick'])==len(so['kicks'])
    assert m['score']==[0,0] and so['score'][0]!=so['score'][1]


def test_quick_sim_from_regulation_plays_extra_time_before_finishing(monkeypatch):
    from contextlib import contextmanager
    s=match();m=s['match'];whistle(s,2);m['status']='paused'
    main.perform(s,'quick_sim',{'match_id':m['id']},{'id':'1'},True)
    @contextmanager
    def transaction():yield s
    monkeypatch.setattr(main.store,'transaction',transaction)
    for _ in range(200):
        result=main.quick_sim_batch(m['id'])
        if result!='running':break
    assert result=='finished' and m['minute']==120 and m['extra_time']
    assert any(e['type']=='extra_time_halftime' for e in m['events'])
    assert s['fixtures'][0]['winner'] in (m['home'],m['away'])
    if m['score'][0]==m['score'][1]:assert m['shootout']['status']=='complete'
