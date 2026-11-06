import pytest
from app import main


@pytest.mark.asyncio
async def test_leaderboards_use_recorded_counters_and_conservative_old_events(monkeypatch):
    matches=[
        {'home':'a','away':'b','score':[2,0],'performance_model':2,
         'events':[{'type':'goal','team':'a','player':'p','assist':'q'}, {'type':'goal','team':'a','player':'p','assist':'q'}],
         'ratings':{'a':[{'player':'p','events':{'goals':2,'tackles_won':3}}, {'player':'q','events':{'assists':2}}],
                    'b':[{'player':'g','events':{'saves':4}}]}},
        {'home':'a','away':'b','score':[1,0],
         'events':[{'type':'shot','team':'a','player':'p','assist':'q'}, {'type':'goal','team':'a','player':'p'}]},
    ]
    monkeypatch.setattr(main.store,'read',lambda:{'match_history':matches})
    result=await main.leaderboards()
    assert result['metrics']['goals']==[{'player_id':'p','manager_id':'a','value':3}]
    assert result['metrics']['assists']==[{'player_id':'q','manager_id':'a','value':3}]
    assert result['metrics']['tackles']==[{'player_id':'p','manager_id':'a','value':3}]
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
