import json
import asyncio

from app import simulation as sim
from test_domain import make_match_for_changes


def test_starting_squads_and_structured_substitutions_survive_match_report():
    s=make_match_for_changes();m=s['match'];uid=m['home']
    starters=m['lineups'][uid][:];bench=m['bench'][uid][:]
    assert m['starting_lineups'][uid]==starters and m['starting_bench'][uid]==bench
    m['minute']=66;m['clock_label']='66'
    lineup=starters[:];lineup[3]=bench[0];lineup[5]=bench[1]
    sim.request_lineup_change(s,uid,lineup,starters);sim.apply_subs(m)
    event=next(e for e in m['events'] if e['type']=='substitution')
    assert event['players_in']==bench[:2] and event['players_out']==[starters[3],starters[5]]
    assert event['minute']==66 and event['minute_label']=='66'
    assert m['starting_lineups'][uid]==starters and m['starting_bench'][uid]==bench
    saved=json.loads(json.dumps(s));sim.finish_match(saved,saved['match'],1)
    report=saved['match_history'][-1]
    assert report['starting_lineups'][uid]==starters and report['starting_bench'][uid]==bench
    assert next(e for e in report['events'] if e['type']=='substitution')['players_out']==[starters[3],starters[5]]


def test_position_swap_is_structured_but_never_mutates_starting_xi():
    s=make_match_for_changes();m=s['match'];uid=m['home'];before=m['lineups'][uid][:];after=before[:]
    after[1],after[2]=after[2],after[1]
    sim.request_lineup_change(s,uid,after,before);sim.apply_subs(m)
    event=next(e for e in m['events'] if e['type']=='lineup_change')
    assert event['lineup_before']==before and event['lineup_after']==after
    assert m['starting_lineups'][uid]==before and not m['subs'][uid]


def test_legacy_live_match_does_not_fabricate_starting_lineup_or_old_sub_pairs():
    s=make_match_for_changes();m=s['match'];uid=m['home'];m.pop('starting_lineups');m.pop('starting_bench')
    before=m['lineups'][uid][:];after=before[:];after[3]=m['bench'][uid][0]
    sim.request_lineup_change(s,uid,after,before);sim.apply_subs(m)
    event=next(e for e in m['events'] if e['type']=='substitution')
    assert 'players_in' not in event and 'players_out' not in event
    assert 'starting_lineups' not in m and 'starting_bench' not in m


def test_history_api_keeps_recorded_starting_squad_and_multi_subs(monkeypatch):
    from app import main
    s=make_match_for_changes();m=s['match'];uid=m['home'];starters=m['lineups'][uid][:];bench=m['bench'][uid][:]
    after=starters[:];after[2]=bench[0];after[4]=bench[1]
    sim.request_lineup_change(s,uid,after,starters);sim.apply_subs(m);sim.finish_match(s,m,4)
    monkeypatch.setattr(main.store,'read',lambda:s)
    report=asyncio.run(main.match_report(m['fixture_id']))
    assert report['starting_lineups'][uid]==starters and report['starting_bench'][uid]==bench
    event=next(e for e in report['events'] if e['type']=='substitution')
    assert event['players_in']==bench[:2] and event['players_out']==[starters[2],starters[4]]


def test_legacy_ordered_ledger_recovers_starters_and_single_substitution_without_mutating_history(monkeypatch):
    import copy
    from app import main
    s=make_match_for_changes();m=s['match'];uid=m['home'];starters=m['lineups'][uid][:];other=m['lineups'][m['away']][:]
    m.pop('starting_lineups');m.pop('starting_bench');m['minute']=66
    lineup=starters[:];on=m['bench'][uid][0];off=starters[3];lineup[3]=on
    sim.request_lineup_change(s,uid,lineup,starters);sim.apply_subs(m);sim.finish_match(s,m,4)
    saved=json.loads(json.dumps(s));before=copy.deepcopy(saved)
    monkeypatch.setattr(main.store,'read',lambda:saved)
    report=asyncio.run(main.match_report(m['fixture_id']))
    assert report['starting_lineups'][uid]==starters and report['starting_lineups'][m['away']]==other
    sub=next(e for e in report['events'] if e['type']=='substitution')
    assert sub['players_in']==[on] and sub['players_out']==[off] and sub['minute']==66
    assert on not in report['starting_lineups'][uid] and saved==before


def test_legacy_recovery_handles_swaps_multiple_subs_and_rejects_untrusted_order(monkeypatch):
    import copy
    from app import main
    from app.report_recovery import recover_report
    s=make_match_for_changes();m=s['match'];uid=m['away'];starters=m['lineups'][uid][:];bench=m['bench'][uid][:]
    m.pop('starting_lineups');m.pop('starting_bench');after=starters[:];after[2]=bench[0];after[4]=bench[1];after[5],after[6]=after[6],after[5]
    sim.request_lineup_change(s,uid,after,starters);sim.apply_subs(m);sim.finish_match(s,m,5)
    monkeypatch.setattr(main.store,'read',lambda:s)
    report=asyncio.run(main.match_report(m['fixture_id']))
    assert report['starting_lineups'][uid]==starters
    sub=next(e for e in report['events'] if e['type']=='substitution')
    assert sub['players_in']==bench[:2] and sub['players_out']==[starters[2],starters[4]]
    # No pairwise inference: only the sets of players in and out are retained.
    broken=copy.deepcopy(m);broken['ratings'][uid][0],broken['ratings'][uid][1]=broken['ratings'][uid][1],broken['ratings'][uid][0]
    assert uid not in recover_report(broken).get('starting_lineups',{})
    broken=copy.deepcopy(m);broken['performance'][uid].pop(starters[0])
    assert uid not in recover_report(broken).get('starting_lineups',{})
    broken=copy.deepcopy(m);broken['engine_version']='external'
    assert not recover_report(broken).get('starting_lineups')
    broken=copy.deepcopy(m);broken['events']=[e for e in broken['events'] if e['type']!='lineup_change']
    assert uid not in recover_report(broken).get('starting_lineups',{}), 'unexplained changes to surviving slots are unsafe'


def test_legacy_substitution_name_ambiguity_remains_unknown(monkeypatch):
    from app import main
    from app.report_recovery import recover_report
    s=make_match_for_changes();m=s['match'];uid=m['home'];starters=m['lineups'][uid][:];on=m['bench'][uid][0]
    m.pop('starting_lineups');m.pop('starting_bench');after=starters[:];after[3]=on
    sim.request_lineup_change(s,uid,after,starters);sim.apply_subs(m);sim.finish_match(s,m,4)
    # Duplicate a name in the match ledger; the text cannot distinguish them.
    from app.report_recovery import CATALOG
    monkeypatch.setitem(CATALOG,starters[4],{**CATALOG[starters[4]],'name':CATALOG[starters[3]]['name']})
    recovered=recover_report(m);event=next(e for e in recovered['events'] if e['type']=='substitution')
    assert 'players_out' not in event and 'players_in' not in event
    assert recovered['starting_lineups'][uid]==starters
