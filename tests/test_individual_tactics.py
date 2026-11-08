import copy
import json
import numpy as np
import pytest

from app import domain, simulation, spatial, tactics
from test_domain import make_match_for_changes


def make():
    s=make_match_for_changes();m=s['match'];m['seed']=31;spatial.initialize(m)
    e=spatial._restore(m);e.kick_plan=None;e.kickoff_passes=0;e.setpiece=None;e.s.t=50
    e.s.mode='owned';e.s.owner=5;e.s.poss_team=0;e.s.dead_kind=None;e.pos[5]=[70.,10.];e.s.ball=e.pos[5].copy()
    return s,e


@pytest.mark.parametrize('instruction,slot',[('anchoring','adv_attack_1'),('defensive','adv_attack_1'),('centering_targets','adv_attack_1'),('counter_target','adv_defence_1')])
def test_assigned_instruction_changes_only_selected_players_targets(instruction,slot):
    s,e=make();t=e.tactics[0];chosen=2
    if instruction=='counter_target':e.s.owner=18;e.s.poss_team=1;e.pos[18]=[27.,20.];e.s.ball=e.pos[18].copy()
    t[slot]=instruction;t['player_assignments']={slot:[e.ids[chosen]]}
    idx,targets,_=e.team_targets(0)
    t[slot]='off';t.pop('player_assignments');_,baseline,_=e.team_targets(0)
    diffs=np.linalg.norm(targets-baseline,axis=1)
    assert diffs[chosen]>.1, (instruction, targets[chosen],baseline[chosen])
    assert all(diffs[k]<1e-8 for k in range(11) if k!=chosen)
    assert e.s.owner==(18 if instruction=='counter_target' else 5)  # no scripted outcome


def test_two_slots_can_assign_distinct_players_and_substitution_does_not_transfer():
    s,e=make();t=e.tactics[0];ids=[e.ids[1],e.ids[2]]
    t.update({'adv_attack_1':'defensive','adv_attack_2':'defensive','player_assignments':{'adv_attack_1':[ids[0]],'adv_attack_2':[ids[1]]}})
    _,both,_=e.team_targets(0)
    t['adv_attack_1']=t['adv_attack_2']='off';t.pop('player_assignments');_,base,_=e.team_targets(0)
    assert both[1,0]==pytest.approx(base[1,0]-7) and both[2,0]==pytest.approx(base[2,0]-7)
    t.update({'adv_attack_1':'defensive','adv_attack_2':'off','player_assignments':{'adv_attack_1':[ids[0]]}})
    e.ids[1]=s['match']['bench'][s['match']['home']][0]
    _,subbed,_=e.team_targets(0);t['adv_attack_1']='off';t.pop('player_assignments');_,normal,_=e.team_targets(0)
    assert np.allclose(subbed,normal)  # incoming player does not inherit the role


def test_assignment_stays_with_player_after_pitch_swap_and_is_inactive_at_restarts():
    s,e=make();pid=e.ids[2];e.ids[2],e.ids[3]=e.ids[3],e.ids[2];t=e.tactics[0]
    t.update({'adv_attack_1':'defensive','player_assignments':{'adv_attack_1':[pid]}})
    _,target,_=e.team_targets(0);t['adv_attack_1']='off';_,base,_=e.team_targets(0)
    assert target[3,0]==pytest.approx(base[3,0]-7) and target[2,0]==pytest.approx(base[2,0])
    t['adv_attack_1']='defensive';e.go_dead('free_kick',0,np.array([50.,20.]))
    # Set-piece choreography remains authoritative.
    _,target,_=e.team_targets(0);t['adv_attack_1']='off';_,base,_=e.team_targets(0)
    assert np.allclose(target,base)


def test_selection_validation_persistence_and_legacy_compatibility():
    s=make_match_for_changes();m=s['match'];uid=m['home'];manager=s['managers'][uid];lineup=manager['lineup'][:];s['match']=None
    t=tactics.default_tactics();t['adv_attack_1']='anchoring';t['adv_attack_2']='centering_targets';t['adv_defence_1']='counter_target'
    # Previous saves without assignments remain valid and retain automatic roles.
    domain.save_lineup(s,uid,manager['formation'],lineup,t);assert 'player_assignments' not in manager['tactics']
    t['player_assignments']={'adv_attack_1':[lineup[2]],'adv_attack_2':[lineup[8],lineup[9]],'adv_defence_1':[lineup[10]]}
    domain.save_lineup(s,uid,manager['formation'],lineup,t)
    assert manager['tactics']['player_assignments']==t['player_assignments']
    assert tactics.from_saved(json.loads(json.dumps(manager['tactics'])))['player_assignments']==t['player_assignments']
    for bad in ({'adv_attack_1':[lineup[2]]}, {'adv_attack_1':[lineup[0]],'adv_attack_2':[lineup[8]],'adv_defence_1':[lineup[10]]},
                {'adv_attack_1':[lineup[2]],'adv_attack_2':[lineup[8],lineup[8]],'adv_defence_1':[lineup[10]]},
                {'adv_attack_1':[lineup[2]],'adv_attack_2':['not-owned'],'adv_defence_1':[lineup[10]]}):
        broken={**t,'player_assignments':bad}
        with pytest.raises(domain.RuleError):domain.save_lineup(s,uid,manager['formation'],lineup,broken)
    assert manager['tactics']['player_assignments']==t['player_assignments']


def test_version_roundtrip_and_previous_engine_unchanged():
    s,e=make();m=s['match'];uid=m['home'];pid=m['lineups'][uid][2]
    m['tactics'][uid].update({'adv_attack_1':'anchoring','player_assignments':{'adv_attack_1':[pid]}})
    assert isinstance(spatial._restore(json.loads(json.dumps(m))),spatial.IndividualTacticsMatchEngine)
    previous=copy.deepcopy(m);spatial.initialize(previous,version='spatial-16')
    assert type(spatial._restore(previous)) is spatial.PitchAlignedMatchEngine
    a=copy.deepcopy(s);b=json.loads(json.dumps(s))
    for _ in range(8):simulation.step(a);simulation.step(b)
    assert a['match']['spatial_private']==b['match']['spatial_private']
    assert a['match']['events']==b['match']['events']


def test_duplicate_instruction_on_same_player_does_not_stack():
    _,e=make();t=e.tactics[0];pid=e.ids[2]
    t.update({'adv_attack_1':'defensive','adv_attack_2':'defensive','player_assignments':{'adv_attack_1':[pid],'adv_attack_2':[pid]}})
    _,twice,_=e.team_targets(0)
    t['adv_attack_2']='off';t['player_assignments'].pop('adv_attack_2');_,once,_=e.team_targets(0)
    assert np.allclose(twice,once)


def test_legacy_tactics_produce_same_targets_with_new_or_old_engine():
    s,e=make();m=s['match'];uid=m['home'];m['tactics'][uid]['adv_attack_1']='anchoring'
    old=copy.deepcopy(m);old['engine_version']='spatial-16'
    a=spatial._restore(m);b=spatial._restore(old)
    for engine in (a,b):
        engine.kick_plan=None;engine.kickoff_passes=0;engine.setpiece=None;engine.s.t=50
        engine.s.mode='owned';engine.s.owner=5;engine.s.poss_team=0;engine.s.dead_kind=None;engine.pos[5]=[70.,10.];engine.s.ball=engine.pos[5].copy()
    assert np.allclose(a.team_targets(0)[1],b.team_targets(0)[1])


@pytest.mark.parametrize('team,direction',[(0,1),(0,-1),(1,1),(1,-1)])
def test_defensive_assignment_uses_correct_attack_direction(team,direction):
    _,e=make();e.attack_dir[team]=direction;selected=team*11+2;owner=team*11+5
    e.s.owner=owner;e.s.poss_team=team;e.s.mode='owned';e.pos[owner]=[70.,10.] if direction==1 else [35.,58.];e.s.ball=e.pos[owner].copy()
    t=e.tactics[team];t.update({'adv_attack_1':'defensive','player_assignments':{'adv_attack_1':[e.ids[selected]]}})
    _,target,_=e.team_targets(team);t['adv_attack_1']='off';_,base,_=e.team_targets(team)
    assert (target[2,0]-base[2,0])*direction==pytest.approx(-7)


def test_owner_and_dismissed_players_do_not_get_new_targets():
    _,e=make();t=e.tactics[0];selected=5
    t.update({'adv_attack_1':'defensive','player_assignments':{'adv_attack_1':[e.ids[selected]]}})
    _,target,_=e.team_targets(0);t['adv_attack_1']='off';_,base,_=e.team_targets(0)
    assert np.allclose(target,base)
    t['adv_attack_1']='defensive';e.s.owner=3;e.dismissed_ids.add(e.ids[selected])
    _,target,cap=e.team_targets(0);t['adv_attack_1']='off';_,base,normal_cap=e.team_targets(0)
    assert np.allclose(target,base) and cap[selected]==normal_cap[selected]==0


def test_assignments_cannot_be_changed_during_own_live_match():
    s=make_match_for_changes();uid=s['match']['home'];manager=s['managers'][uid];t=tactics.default_tactics()
    t.update({'adv_attack_1':'anchoring','player_assignments':{'adv_attack_1':[manager['lineup'][1]]}})
    with pytest.raises(domain.RuleError):domain.save_lineup(s,uid,manager['formation'],manager['lineup'],t)


def test_pass_recipient_is_not_diverted_from_receiving_the_ball():
    _,e=make();recipient=2;t=e.tactics[0]
    t.update({'adv_attack_1':'defensive','player_assignments':{'adv_attack_1':[e.ids[recipient]]}})
    e.s.owner=None;e.s.mode='flight';e.s.flight=spatial.Flight(5,recipient,e.pos[recipient].copy(),False,e.pos[5].copy(),10.,{'type':'pass','outcome':None},kind='pass')
    _,target,_=e.team_targets(0);t['adv_attack_1']='off';_,base,_=e.team_targets(0)
    assert np.allclose(target,base)
