import pytest
from app import main


@pytest.mark.asyncio
async def test_leaderboards_use_recorded_counters_and_conservative_old_events(monkeypatch):
    matches=[
        {'home':'a','away':'b','score':[2,0],'performance_model':2,
         'events':[{'type':'goal','team':'a','player':'p','assist':'q'}, {'type':'goal','team':'a','player':'p','assist':'q'}],
         'ratings':{'a':[{'player':'p','events':{'goals':2,'tackles':5,'tackles_won':3}}, {'player':'q','events':{'assists':2}}],
                    'b':[{'player':'g','events':{'saves':4}}]}},
        {'home':'a','away':'b','score':[1,0],
         'events':[{'type':'shot','team':'a','player':'p','assist':'q'}, {'type':'goal','team':'a','player':'p'}]},
    ]
    monkeypatch.setattr(main.store,'read',lambda:{'match_history':matches})
    result=await main.leaderboards()
    assert result['metrics']['goals']==[{'player_id':'p','manager_id':'a','value':3}]
    assert result['metrics']['assists']==[{'player_id':'q','manager_id':'a','value':3}]
    assert result['metrics']['tackles']==[{'player_id':'p','manager_id':'a','value':5}]
    assert result['metrics']['saves']==[{'player_id':'g','manager_id':'b','value':4}]
    assert result['partial']['tackles'] and result['partial']['saves']
    assert result['matches']==2


@pytest.mark.asyncio
async def test_leaderboards_incomplete_records_and_team_specific_totals(monkeypatch):
    matches=[{'home':'a','away':'b','score':[2,1], 'events':[{'type':'goal','team':'a','player':'p'}]},
             {'home':'b','away':'a','score':[1,0], 'events':[{'type':'goal','team':'b','player':'p','assist':'q'}]}]
    monkeypatch.setattr(main.store,'read',lambda:{'match_history':matches})
    data=await main.leaderboards()
    assert data['metrics']['goals']==[{'player_id':'p','manager_id':'a','value':1},{'player_id':'p','manager_id':'b','value':1}]
    assert data['metrics']['assists']==[{'player_id':'q','manager_id':'b','value':1}]
    assert data['partial']['goals'] and data['partial']['assists']
    assert data['metrics']['saves']==[] and data['metrics']['tackles']==[]


@pytest.mark.asyncio
async def test_recorded_tackles_include_loose_ball_once_and_not_interceptions(monkeypatch):
    from app import simulation, spatial
    from test_domain import make_match_for_changes

    state=make_match_for_changes(); match=state['match']; uid=match['home']
    pid=match['lineups'][uid][4]
    spatial._translate_events(match,[
        {'type':'tackle','uid':uid,'pid':pid,'won':True,'t':1,'period':1},
        {'type':'tackle','uid':uid,'pid':pid,'won':False,'t':2,'period':1},
        {'type':'interception','uid':uid,'pid':pid,'t':3,'period':1},
    ])
    match['ratings']=simulation.player_ratings(match)
    row=next(row for row in match['ratings'][uid] if row['player']==pid)
    assert row['events']['tackles']==2 and row['events']['tackles_won']==1
    assert row['events']['interceptions']==1 and match['stats'][uid]['tackles']==2
    monkeypatch.setattr(main.store,'read',lambda:{'match_history':[match]})
    result=await main.leaderboards()
    assert result['metrics']['tackles']==[{'player_id':pid,'manager_id':uid,'value':2}]
    assert not result['partial']['tackles']


@pytest.mark.asyncio
async def test_tackles_sparse_and_invalid_counters_are_handled_conservatively(monkeypatch):
    match={'home':'a','away':'b','score':[0,0],'performance_model':2,'events':[],
           'ratings':{'a':[{'player':'p','events':{'tackles':-1}},
                           {'player':'q','events':{'tackles_won':2}},
                           {'player':'r','events':{'tackles':3,'tackles_won':1}}],
                      'b':[{'player':'g','events':{}}]}}
    monkeypatch.setattr(main.store,'read',lambda:{'match_history':[match]})
    result=await main.leaderboards()
    assert result['metrics']['tackles']==[{'player_id':'r','manager_id':'a','value':3},
                                          {'player_id':'q','manager_id':'a','value':2}]
    assert result['partial']['tackles']
