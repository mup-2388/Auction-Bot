import copy
import json
import re

import numpy as np
import pytest

from app import spatial
from app.vendor.betterball import pitch
from app.vendor.betterball.sim.engine import Flight
from test_domain import make_match_for_changes


def balanced():
    s=make_match_for_changes();m=s['match'];m['seed']=17
    e=spatial.BalancedMatchEngine(seed=17);spatial._configure(e,m);e.kickoff(0)
    m['engine_version']='spatial-5';m['spatial_private']=spatial._serialize(e,0);m['world']={'frames':[spatial._frame(e)],'duration':0,'sequence':0}
    return s,e


def test_defenders_close_down_cover_and_mark_without_everyone_chasing():
    s,e=balanced();e.kickoff_passes=0;e.pos[:]=[40.,5.]
    # Away team defending its own goal at x=105.
    e.s.mode='owned';e.s.owner=10;e.s.poss_team=0;e.pos[10]=[76.,34.];e.s.ball=e.pos[10].copy()
    e.pos[12]=[79.,34.];e.pos[13]=[83.,36.];e.pos[14]=[77.,43.];e.pos[8]=[80.,43.]
    idx,target,cap=e.team_targets(1)
    first=np.where(idx==12)[0][0];second=np.where(idx==13)[0][0]
    assert np.linalg.norm(target[first]-e.s.ball)<1
    assert np.linalg.norm(target[second]-e.s.ball)>2
    assert cap[first]==e.pace[12]
    assert sum(np.linalg.norm(point-e.s.ball)<2 for point in target)<=1
    assert any(np.linalg.norm(target[k]-e.pos[i])>2 for k,i in enumerate(idx) if i not in (11,12,13))
    # Move the primary presser: it genuinely closes the space.
    before=np.linalg.norm(e.pos[12]-e.s.ball)
    for _ in range(5):e.move_players()
    assert np.linalg.norm(e.pos[12]-e.s.ball)<before


@pytest.mark.parametrize('team,period',[ (0,1),(1,1),(0,2),(1,2) ])
@pytest.mark.parametrize('side,inside',[(1,True),(-1,True),(1,False),(-1,False)])
def test_goal_line_and_posts_are_consistent_for_both_teams_and_halves(team,period,side,inside):
    _,e=balanced();e.s.period=period;e.attack_dir=[1,-1] if period==1 else [-1,1]
    e.pos[:]=[52.5,5.];e.s.last_touch=team;e.s.mode='flight';e.s.owner=None
    y=34+side*(pitch.GOAL_WIDTH/2 + (-.05 if inside else .05))
    e.s.ball=e.raw(np.array([105.2,y]),team)
    e.s.ball_v=e.raw(np.array([24.,34.]),team)-e.raw(np.array([0.,34.]),team)
    passer=10 if team==0 else 21;event={'type':'shot','outcome':None}
    e.s.flight=Flight(passer,None,e.s.ball.copy(),False,e.s.ball.copy(),3.,event,kind='shot')
    e.step_shot()
    assert event['outcome']==('goal' if inside else 'off_target')
    assert e.score[team]==int(inside)


def test_shot_aim_is_at_goal_line_and_shorter_shots_are_more_accurate():
    _,e=balanced();counts=[]
    for distance in (12,28):
        on_target=0
        for seed in range(200):
            e.rng=np.random.default_rng(seed);e.pos[:]=[30.,5.];e.pos[10]=[105.-distance,38.]
            e.s.ball=e.pos[10].copy();e.s.owner=10;e.s.mode='owned'
            e.shoot(10);f=e.s.flight
            start=e.att(f.start,0);aim=e.att(f.target,0)
            crossing=start[1]+(aim[1]-start[1])*(105-start[0])/(aim[0]-start[0])
            on_target+=abs(crossing-34)<=pitch.GOAL_WIDTH/2
        counts.append(on_target)
    assert 110 < counts[0] < 195 and 60 < counts[1] < counts[0]


def test_renderer_goal_width_matches_the_pitch_model():
    # The visible posts and the goal-line test must describe the same mouth.
    js=open('static/app.js',encoding='utf-8').read()
    match=re.search(r'goalTop=\.5-([\d.]+)/([\d.]+)/2,goalBottom=\.5\+([\d.]+)/([\d.]+)/2',js)
    assert match and [float(x) for x in match.groups()]==[pitch.GOAL_WIDTH,pitch.WIDTH,pitch.GOAL_WIDTH,pitch.WIDTH]


def test_legacy_spatial_4_restores_without_new_defence_or_shooting():
    s,_=balanced();m=s['match'];old=spatial.StagedMatchEngine(seed=m['seed']);spatial._configure(old,m);old.kickoff(0)
    m['engine_version']='spatial-4';m['spatial_private']=spatial._serialize(old,0)
    assert type(spatial._restore(m)) is spatial.StagedMatchEngine
    a=copy.deepcopy(s);b=json.loads(json.dumps(s))
    for _ in range(5):spatial.advance(a,1);spatial.advance(b,1)
    assert a['match']['spatial_private']==b['match']['spatial_private']
    assert type(spatial._restore(a['match'])) is spatial.StagedMatchEngine
