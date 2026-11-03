import asyncio
import copy

from app import main


def match(score=(2, 1), events=None, model=None):
    return {'home': 'a', 'away': 'b', 'score': list(score),
            'events': events if events is not None else [], 'performance_model': model}


def test_model_two_sparse_counters_are_known_zero_and_independent_of_events():
    m=match(model=2)
    assert main.recorded_contributions(m,'a','p',{'events':{'starter':True,'goals':2}})=={
        'goals':{'value':2,'complete':True},'assists':{'value':0,'complete':True}}
    invalid=main.recorded_contributions(m,'a','p',{'events':{'goals':None,'assists':-1}})
    assert invalid=={'goals':{'value':None,'complete':False},'assists':{'value':None,'complete':False}}


def test_older_recorded_goal_and_assist_are_counted_once_and_not_invented():
    events=[{'type':'shot','team':'a','player':'scorer','assist':'creator'},
            {'type':'goal','team':'a','player':'scorer','assist':'creator'},
            {'type':'goal','team':'a','player':'other'},
            {'type':'goal','team':'b','player':'other'}]
    m=match(events=events)
    assert main.recorded_contributions(m,'a','scorer',None)=={
        'goals':{'value':1,'complete':True},'assists':{'value':None,'complete':False}}
    assert main.recorded_contributions(m,'a','creator',{'events':{'assists':1}})=={
        'goals':{'value':0,'complete':True},'assists':{'value':1,'complete':False}}
    assert main.recorded_contributions(m,'b','other',None)['goals']=={'value':1,'complete':True}
    assert main.recorded_contributions(m,'b','scorer',None)['goals']=={'value':0,'complete':True}


def test_old_shot_assist_requires_matching_uninterrupted_goal():
    shot={'type':'shot','team':'a','player':'striker','assist':'creator'}
    goal={'type':'goal','team':'a','player':'striker'}
    m=match(score=(1,0),events=[shot,goal])
    stats=main.recorded_contributions(m,'a','creator',None)
    assert stats['assists']=={'value':1,'complete':True}
    for interruption in ('save','pass','interception','ball_recovery','substitution'):
        blocked=match(score=(1,0),events=[shot,{'type':interruption},goal])
        assert main.recorded_contributions(blocked,'a','creator',None)['assists']=={'value':None,'complete':False}
    wrong=match(score=(1,0),events=[shot,{'type':'goal','team':'a','player':'other'}])
    assert main.recorded_contributions(wrong,'a','creator',None)['assists']['value'] is None


def test_unknown_incomplete_and_known_zero_are_distinct():
    assert main.recorded_contributions(match(score=(0,0)),'a','p',None)=={
        'goals':{'value':0,'complete':True},'assists':{'value':0,'complete':True}}
    partial=match(score=(2,0),events=[{'type':'goal','team':'a','player':'p'}])
    assert main.recorded_contributions(partial,'a','p',None)=={
        'goals':{'value':1,'complete':False},'assists':{'value':None,'complete':False}}
    unknown=match(score=(2,0))
    assert main.recorded_contributions(unknown,'a','p',None)=={
        'goals':{'value':None,'complete':False},'assists':{'value':None,'complete':False}}
    # Contradictory partial counters are displayed as observed, not falsely complete.
    stats=main.recorded_contributions(match(score=(0,0)),'a','p',{'events':{'goals':1}})
    assert stats['goals']=={'value':1,'complete':False}
    contradictory=match(score=(0,0),events=[{'type':'goal','team':'a','player':'p'}])
    assert main.recorded_contributions(contradictory,'a','p',None)['goals']=={'value':1,'complete':False}


def test_api_includes_assister_appearance_without_rating_and_does_not_mutate(monkeypatch):
    pid=next(iter(main.CATALOG));scorer=next(x for x in main.CATALOG if x!=pid)
    m=match(score=(1,0),events=[{'type':'shot','team':'a','player':scorer,'assist':pid},
                                 {'type':'goal','team':'a','player':scorer}])
    m.update(fixture_id='f',lineups={'a':[],'b':[]})
    state={'match_history':[m], 'fixtures':[{'id':'f','round':1,'stage':'League'}]}
    before=copy.deepcopy(state);monkeypatch.setattr(main.store,'read',lambda:state)
    rows=asyncio.run(main.player_match_history(pid))
    assert len(rows)==1 and rows[0]['rating'] is None
    assert rows[0]['contributions']['assists']=={'value':1,'complete':True}
    assert state==before
