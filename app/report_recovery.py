"""Recover information already recorded by this app's older match engine.

The original performance ledger was inserted in starting-slot order at kickoff;
substitutes were appended later. JSON storage preserves that order. Never write
these derived fields back to the saved match or guess from a final lineup.
"""
from app.catalog import CATALOG


def _starting_xi(match, uid):
    engine=match.get('engine_version', '')
    if engine != '0.2' and engine not in {f'spatial-{n}' for n in range(1,14)}:
        return None
    ledger=match.get('performance',{}).get(uid)
    rows=match.get('ratings',{}).get(uid)
    final=match.get('lineups',{}).get(uid)
    if not isinstance(ledger,dict) or not isinstance(rows,list) or not isinstance(final,list):
        return None
    if len(final)!=11 or not all(isinstance(p,str) and p for p in final) or len(set(final))!=11:
        return None
    entries=list(ledger.items())
    if len(entries)<11 or any(not isinstance(v,dict) for _,v in entries):
        return None
    if not all(v.get('starter') is True for _,v in entries[:11]) or not all(v.get('starter') is False for _,v in entries[11:]):
        return None
    # Both representations were produced from the same ordered ledger. Reject
    # incomplete or reordered records, including ambiguous starter flags.
    if len(rows)!=len(entries) or any(not isinstance(row,dict) or row.get('player')!=pid or row.get('starter') is not counts['starter'] for row,(pid,counts) in zip(rows,entries)):
        return None
    starters=[pid for pid,_ in entries[:11]]
    if len(set(starters))!=11 or any(not isinstance(p,str) or not p for p in starters) or not set(final)<=set(ledger):
        return None
    changes=[e for e in match.get('events',[]) if e.get('team')==uid and e.get('type')=='lineup_change']
    if not changes and any(pid in starters and starters[i]!=pid for i,pid in enumerate(final)):
        return None
    return starters


def _legacy_substitution(event, ledger):
    """Resolve old exact commentary names only when all identities are unique."""
    if not isinstance(ledger,dict) or 'players_in' in event or 'players_out' in event:
        return event
    text=event.get('text')
    if not isinstance(text,str) or not text.endswith('.'):
        return event
    text=text[:-1]
    sep=' replaces ' if ' replaces ' in text else ' replace ' if ' replace ' in text else None
    if not sep or text.count(sep)!=1:
        return event
    before,after=text.split(sep)
    names_in,names_out=before.split(', '),after.split(', ')
    if not names_in or len(names_in)!=len(names_out):
        return event
    by_name={}
    for pid in ledger:
        name=CATALOG.get(pid,{}).get('name')
        if name:by_name.setdefault(name,[]).append(pid)
    names=names_in+names_out
    if any(len(by_name.get(name,[]))!=1 for name in names):
        return event
    incoming=[by_name[name][0] for name in names_in]
    outgoing=[by_name[name][0] for name in names_out]
    if len(set(incoming+outgoing))!=len(incoming+outgoing) or (event.get('player') is not None and event['player']!=incoming[0]):
        return event
    return {**event,'players_in':incoming,'players_out':outgoing}


def recover_report(match):
    """Return derived display data, preserving any original snapshots unchanged."""
    snapshots=dict(match.get('starting_lineups') or {})
    recovered=[]
    for uid in (match['home'],match['away']):
        if uid not in snapshots:
            starters=_starting_xi(match,uid)
            if starters is not None:
                snapshots[uid]=starters
                recovered.append(uid)
    result={}
    if recovered:
        result['starting_lineups']=snapshots
        result['recovered_starting_lineups']=recovered
    ledgers=match.get('performance',{})
    events=match.get('events',[])
    # Only exact, unambiguous names already stored in the event can supply
    # outgoing identities and times. Never infer pairings for multiple changes.
    result['events']=[_legacy_substitution(e,ledgers.get(e.get('team'))) if e.get('type')=='substitution' else e for e in events]
    return result
