import asyncio
import copy

from app import main


def sample_match():
    starters=[f'p{i}' for i in range(11)]
    return {'fixture_id':'f','home':'a','away':'b','score':[0, 0],
            'starting_lineups':{'a':starters},'lineups':{'a':starters[:]},
            'events':[{'type':'fulltime','team':None,'minute':90}], 'ratings':{'a':[]}}


def test_regulation_minutes_for_starters_substitutes_and_send_off():
    match=sample_match()
    assert main.recorded_appearance(match,'a','p0',{'starter':True})=={'started':True,'minutes':90}
    match['events'].insert(0,{'type':'substitution','team':'a','minute':68,'players_out':['p0','p1'], 'players_in':['sub0','sub1']})
    match['lineups']['a'][:2]=['sub0','sub1']
    assert main.recorded_appearance(match,'a','p0',{'starter':True})=={'started':True,'minutes':68}
    assert main.recorded_appearance(match,'a','sub0',{'starter':False})=={'started':False,'minutes':22}
    assert main.recorded_appearance(match,'a','sub1',{'starter':False})=={'started':False,'minutes':22}
    match['events'].insert(1,{'type':'red_card','team':'a','player':'sub1','minute':75})
    assert main.recorded_appearance(match,'a','sub1',{'starter':False})['minutes']==7


def test_ambiguous_and_inconsistent_historical_records_remain_unknown():
    match=sample_match()
    match['events'].insert(0,{'type':'substitution','team':'a','minute':50})
    assert main.recorded_appearance(match,'a','p0',{'starter':True})['minutes'] is None
    match=sample_match();match['events'][0]['minute']=89
    assert main.recorded_appearance(match,'a','p0',{'starter':True})['minutes'] is None
    match=sample_match();match['lineups']['a'][0]='unknown'
    assert main.recorded_appearance(match,'a','p0',{'starter':True})['minutes'] is None
    match=sample_match();match.pop('starting_lineups')
    assert main.recorded_appearance(match,'a','p0',{'starter':True})=={'started':True,'minutes':None}


def test_api_finds_all_substitutes_and_preserves_saved_match(monkeypatch):
    pids=list(main.CATALOG)[:13];match=sample_match();match['starting_lineups']['a']=pids[:11];match['lineups']['a']=pids[:11]
    match['events'].insert(0,{'type':'substitution','team':'a','minute':68,'players_out':pids[:2], 'players_in':pids[11:13], 'player':pids[11]})
    match['lineups']['a'][:2]=pids[11:13]
    state={'fixtures':[], 'match_history':[match]};before=copy.deepcopy(state)
    monkeypatch.setattr(main.store,'read',lambda:state)
    result=asyncio.run(main.player_match_history(pids[12]))
    assert result[0]['appearance']=={'started':False,'minutes':22}
    assert state==before
