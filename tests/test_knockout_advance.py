"""Automatic, deterministic knockout progression without changing old results."""
import asyncio
import copy
import random
from contextlib import contextmanager

import pytest
from app import domain as d, simulation as sim, spatial, store
from scripts.tactical_demo_data import populate_varied


def groups_bracket():
    s=store.initial();populate_varied(s,mode='groups')
    for f in s['fixtures']:
        f.update(status='finished',home_goals=1,away_goals=0,winner=f['home'])
    d.advance(s)
    return s


def knockout(s,round_no):
    return [f for f in s['fixtures'] if f['stage']=='Knockout' and f['round']==round_no]


def finish(s,f,score=(1,0)):
    sim.start(s,f['id']);m=s['match'];m['score']=list(score)
    if score[0]==score[1]:
        m['minute']=120;m['clock']['half']=4;m['spatial_private']['score']=list(score)
        spatial._begin_shootout(s)
        for _ in range(500):
            spatial.advance(s,4)
            if m['status']=='finished':break
        assert m['status']=='finished'
    else:sim.finish_match(s,m,42,random.Random(42))
    return f['winner']


def test_winners_are_authoritative_and_next_round_auto_created_once():
    s=groups_bracket();first=knockout(s,4);original_ids=[f['id'] for f in first]
    # Matches may finish in any order. No new round is created prematurely.
    for i in (1,0,7,3,6,2,4):
        finish(s,first[i],(0,0) if i==1 else (1,0))
        assert not knockout(s,5)
    finish(s,first[5],(0,0));quarter=knockout(s,5)
    assert len(quarter)==4
    assert [(f['home'],f['away']) for f in quarter]==[(first[i]['winner'],first[i+1]['winner']) for i in range(0,8,2)]
    assert [f['id'] for f in first]==original_ids and len(s['match_history'])==8
    assert not d.auto_advance_knockout(s) and len(knockout(s,5))==4
    with pytest.raises(d.RuleError):d.advance(s)
    # Continue automatically to the final; only existing recorded winners move on.
    for r,expected in ((5,2),(6,1)):
        previous=knockout(s,r)
        for f in previous:finish(s,f)
        following=knockout(s,r+1)
        assert len(following)==expected
        assert [(f['home'],f['away']) for f in following]==[(previous[i]['winner'],previous[i+1]['winner']) for i in range(0,len(previous),2)]
    final=knockout(s,7)[0];winner=finish(s,final,(0,0))
    assert winner in (final['home'],final['away']) and not knockout(s,8)
    assert not d.auto_advance_knockout(s)


def test_incomplete_invalid_or_conflicting_history_is_never_rewritten():
    s=groups_bracket();fs=knockout(s,4)
    for f in fs:f.update(status='finished',home_goals=1,away_goals=0,winner=f['home'])
    variants=[]
    incomplete=copy.deepcopy(s);knockout(incomplete,4)[1]['status']='scheduled';variants.append(incomplete)
    unknown=copy.deepcopy(s);knockout(unknown,4)[1].pop('winner');variants.append(unknown)
    wrong=copy.deepcopy(s);knockout(wrong,4)[1]['winner']='not-a-team';variants.append(wrong)
    duplicate=copy.deepcopy(s);knockout(duplicate,4)[1]['home']=knockout(duplicate,4)[0]['home'];variants.append(duplicate)
    badround=copy.deepcopy(s);knockout(badround,4)[1]['round']=None;variants.append(badround)
    conflict=copy.deepcopy(s);conflict['fixtures'].append({'id':'unexpected','stage':'Knockout','round':5,'home':fs[0]['winner'],'away':fs[2]['winner'],'status':'scheduled'});variants.append(conflict)
    for state in variants:
        before=copy.deepcopy(state)
        assert d.knockout_advance_plan(state) is None
        assert d.auto_advance_knockout(state) is False
        assert state==before


def test_restart_recovers_complete_legacy_round_without_duplicate_or_reset(monkeypatch):
    from app import main
    state=groups_bracket();first=knockout(state,4)
    for f in first:f.update(status='finished',home_goals=1,away_goals=0,winner=f['home'])
    original=copy.deepcopy(first)
    monkeypatch.setattr(main.store,'setup',lambda:None)
    monkeypatch.setattr(main.store,'read',lambda:state)
    @contextmanager
    def transaction():yield state
    monkeypatch.setattr(main.store,'transaction',transaction)
    async def restart():
        async with main.lifespan(main.app):pass
    asyncio.run(restart());quarter=knockout(state,5)
    assert len(quarter)==4 and first==original
    ids=[f['id'] for f in quarter]
    asyncio.run(restart());assert [f['id'] for f in knockout(state,5)]==ids


def test_real_store_quick_sim_persists_progress_and_restart_is_idempotent(tmp_path,monkeypatch):
    from sqlalchemy import create_engine
    from app import main
    engine=create_engine('sqlite:///'+str(tmp_path/'event.db'),connect_args={'check_same_thread':False})
    monkeypatch.setattr(store,'engine',engine)
    store.setup()
    seeded=groups_bracket();first=knockout(seeded,4)
    for f in first[:-1]:f.update(status='finished',home_goals=1,away_goals=0,winner=f['home'])
    last_id=first[-1]['id']
    with store.transaction() as state:
        state.clear();state.update(seeded)
        match_id=main.perform(state,'quick_sim',{'fixture_id':last_id},{'id':'1'},True)['match_id']
    for _ in range(251):
        result=main.quick_sim_batch(match_id)
        if result!='running':break
    assert result=='finished'
    saved=store.read();played=knockout(saved,4);quarter=knockout(saved,5)
    assert len(quarter)==4 and saved['match']['quick_sim']['status']=='complete'
    assert [(f['home'],f['away']) for f in quarter]==[(played[i]['winner'],played[i+1]['winner']) for i in range(0,8,2)]
    ids=[f['id'] for f in quarter]
    async def restart():
        async with main.lifespan(main.app):pass
    asyncio.run(restart())
    assert [f['id'] for f in knockout(store.read(),5)]==ids
    engine.dispose()


@pytest.mark.parametrize('mode',['knockout','playoffs'])
def test_other_competition_formats_advance(mode):
    s=groups_bracket();s['format']=mode
    if mode=='knockout':
        s['fixtures']=knockout(s,4)
        for f in s['fixtures']:f['round']=1
        first_round=1
    else:
        for f in s['fixtures']:
            if f['stage']=='Group':f['stage']='League'
        first_round=4
    first=knockout(s,first_round)
    for f in first:f.update(status='finished',home_goals=1,away_goals=0,winner=f['home'])
    assert d.auto_advance_knockout(s)
    assert len(knockout(s,first_round+1))==4


def test_real_store_restart_backfills_completed_old_round_once(tmp_path,monkeypatch):
    from sqlalchemy import create_engine
    from app import main
    engine=create_engine('sqlite:///'+str(tmp_path/'legacy.db'),connect_args={'check_same_thread':False})
    monkeypatch.setattr(store,'engine',engine);store.setup()
    seeded=groups_bracket();first=knockout(seeded,4)
    for f in first:f.update(status='finished',home_goals=1,away_goals=0,winner=f['home'])
    with store.transaction() as state:state.clear();state.update(seeded)
    async def restart():
        async with main.lifespan(main.app):pass
    asyncio.run(restart());saved=store.read();quarter=knockout(saved,5)
    assert knockout(saved,4)==first and len(quarter)==4
    ids=[f['id'] for f in quarter]
    asyncio.run(restart());assert [f['id'] for f in knockout(store.read(),5)]==ids
    engine.dispose()
