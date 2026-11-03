import copy
import json

import pytest
from app import simulation as sim, spatial
from test_domain import make_match_for_changes


def rating(**counts):
    return sim.player_ratings({'rating_model':2,'performance':{'a':{'p':counts}}})['a'][0]['rating']


def test_rating_reflects_both_positive_and_negative_contributions():
    assert rating()==6.0
    assert rating(failed_passes=4,missed_shots=2) < 6
    assert rating(missed_penalties=1)==5.5
    assert rating(fouls=2,yellow_cards=1,red_cards=1)<6
    assert rating(goals=2,assists=1,failed_passes=2)>7
    assert rating(saves=3)>rating()
    assert rating(failed_passes=200,red_cards=30)==3
    assert rating(goals=30)==10


def test_only_resolved_pass_and_shot_outcomes_are_recorded_once_across_batches():
    s=make_match_for_changes();m=s['match'];uid=m['home'];pid=m['lineups'][uid][5]
    flight={'type':'pass','uid':uid,'pid':pid,'recipient':6,'outcome':None,'t':1}
    spatial._translate_events(m,[flight]);spatial._translate_events(m,[],copy.deepcopy(flight))
    assert not m['performance'][uid][pid].get('failed_passes')
    saved=json.loads(json.dumps(m));flight['outcome']='intercepted';spatial._translate_events(saved,[],flight)
    assert saved['performance'][uid][pid]['passes']==1 and saved['performance'][uid][pid]['failed_passes']==1
    shot={'type':'shot','uid':uid,'pid':pid,'xg':.2,'outcome':None,'t':2}
    spatial._translate_events(saved,[shot]);shot['outcome']='off_target';spatial._translate_events(saved,[],shot)
    assert saved['performance'][uid][pid]['missed_shots']==1
    penalty={'type':'shot','uid':uid,'pid':pid,'xg':.76,'set_piece':'penalty','outcome':'saved','t':3}
    spatial._translate_events(saved,[penalty]);assert saved['performance'][uid][pid]['missed_penalties']==1
    assert saved['performance'][uid][pid]['missed_shots']==1
    assert sim.player_ratings(saved)[uid][5]['rating'] < 6


def test_loose_ball_challenge_and_saved_or_blocked_non_penalty_are_not_penalized():
    s=make_match_for_changes();m=s['match'];uid=m['home'];pid=m['lineups'][uid][3]
    spatial._translate_events(m,[{'type':'tackle','uid':uid,'pid':pid,'won':False,'t':1},
      {'type':'shot','uid':uid,'pid':pid,'xg':.1,'outcome':'saved','t':2},
      {'type':'shot','uid':uid,'pid':pid,'xg':.1,'outcome':'blocked','t':3}])
    row=m['performance'][uid][pid];assert not row.get('tackles_lost')
    assert row.get('missed_shots',0)==0 and row.get('missed_penalties',0)==0
    assert sim.player_ratings(m)[uid][3]['rating']==6.4


def test_unfinished_and_offside_passes_not_charged_as_failed_passes():
    s=make_match_for_changes();m=s['match'];uid=m['home'];pid=m['lineups'][uid][3]
    for outcome in (None,'offside'):
        spatial._translate_events(m,[{'type':'pass','uid':uid,'pid':pid,'recipient':4,'outcome':outcome,'t':1}])
    assert not m['performance'][uid][pid].get('failed_passes')


def test_in_progress_legacy_match_keeps_its_original_rating_formula():
    m={'performance':{'a':{'p':{'failed_passes':8,'goals':1}}}}
    assert sim.player_ratings(m)['a'][0]['rating']==6.8
    m['rating_model']=2
    assert sim.player_ratings(m)['a'][0]['rating']==6.0


def test_physical_wide_shot_is_penalized_after_serialized_flight_once():
    import numpy as np
    from test_finishing import setup
    s,e,shooter,keeper=setup(0,1);m=s['match'];uid=m['home'];pid=e.ids[shooter]
    e.pos[shooter]=[90.,34.];e.pos[keeper]=[100.,5.]
    e.s.ball=e.pos[shooter].copy();e.s.mode='owned';e.s.owner=shooter;e.s.poss_team=0
    e.shoot(shooter);f=e.s.flight;f.target=np.array([106.,46.]);v=f.target-f.start;e.s.ball_v=24*v/np.linalg.norm(v)
    spatial._translate_events(m,e.events);m['spatial_private']=spatial._serialize(e,0)
    s=json.loads(json.dumps(s));m=s['match']
    for _ in range(10):
        spatial.advance(s,.2)
        if m['performance'][uid][pid].get('missed_shots'):break
    assert m['performance'][uid][pid]['missed_shots']==1
    for _ in range(5):spatial.advance(s,.2)
    assert m['performance'][uid][pid]['missed_shots']==1


def test_new_rating_model_rewards_wins_and_goal_contributions_without_inventing_events():
    m={'rating_model':3,'home':'a','away':'b','score':[2,1],
       'performance':{'a':{'quiet':{'starter':True},'goal':{'goals':1},'assist':{'assists':1},
                           'two_goals':{'goals':2},'two_assists':{'assists':2},
                           'hat_trick':{'goals':3},'involved':{'goals':2,'assists':1},
                           'poor':{'red_cards':1,'failed_passes':8,'missed_penalties':1},
                           'sub':{'starter':False}},
                      'b':{'quiet':{'starter':True}}}}
    rows={uid:{r['player']:r for r in players} for uid,players in sim.player_ratings(m).items()}
    assert rows['a']['quiet']['rating']==7.0 and rows['b']['quiet']['rating']==6.4
    assert rows['a']['goal']['rating']>=8 and rows['a']['assist']['rating']>=8
    assert rows['a']['two_goals']['rating']>=9 and rows['a']['two_assists']['rating']>=9
    assert rows['a']['hat_trick']['rating']==10 and rows['a']['involved']['rating']==10
    assert rows['a']['poor']['rating']<6 and rows['a']['sub']['rating']==7.0
    assert rows['a']['quiet']['events']=={'starter':True}
    m['score']=[1,1];rows={uid:{r['player']:r for r in players} for uid,players in sim.player_ratings(m).items()}
    assert rows['a']['quiet']['rating']==rows['b']['quiet']['rating']==6.4
    m['score']=[1,2];rows={uid:{r['player']:r for r in players} for uid,players in sim.player_ratings(m).items()}
    assert rows['a']['quiet']['rating']==6.4 and rows['b']['quiet']['rating']==7.0


def test_already_running_v2_keeps_formula_after_new_model_is_introduced():
    m={'rating_model':2,'home':'a','away':'b','score':[3,0],
       'performance':{'a':{'p':{'goals':1,'assists':1,'failed_passes':2}}}}
    assert sim.player_ratings(m)['a'][0]['rating']==7.1
    m['rating_model']=3
    assert sim.player_ratings(m)['a'][0]['rating']==9.2
