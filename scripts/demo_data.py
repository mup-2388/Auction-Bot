"""Shared fictional 32-manager demo state builder. Never use with real event data."""
from app import domain as d, store
from app.catalog import CATALOG, CLUBS
from app.simulation import formation_slots, fit


def populate(s, mode='league'):
    s.clear();s.update(store.initial());s['demo_seed']='full-32-v1'
    available=sorted(CATALOG.values(),key=lambda p:(-int(p.get('ovr') or 0),p['name'],p['id']))
    used=set()
    # Snake draft each position across all 32 clubs, rather than giving all the
    # highest-rated players to the first team. Demo values are illustrative.
    for i,club in enumerate(CLUBS,1):
        d.register(s,str(i),f'Demo Manager {i:02d}');s['managers'][str(i)]['club']=club
    roles=('GK','GK','LB','CB','CB','RB','CDM','CM','CM','CAM','LW','RW','ST','ST','LB','CM')
    for round_no,position in enumerate(roles):
        order=list(range(1,33))
        if round_no%2:order.reverse()
        for i in order:
            uid=str(i);m=s['managers'][uid]
            def suitable(p):
                if p['id'] in used:return False
                pos=p.get('position','')
                if position=='GK':return pos=='GK'
                if position=='CDM':return pos in ('CDM','DM')
                if position=='CAM':return pos in ('CAM','AM')
                return pos==position
            candidate=next(p for p in available if suitable(p));pid=candidate['id'];used.add(pid)
            m['players'].append(pid);m['budget']-=25
            s['sold'].append({'player_id':pid,'manager_id':uid,'price':25,'at':d.now(),'lot_id':f'demo-{uid}-{pid}'})
    for m in s['managers'].values():
        slots=formation_slots(m['formation']);remaining=[pid for pid in m['players'] if not d.is_gk(pid)]
        lineup=[next(pid for pid in m['players'] if d.is_gk(pid))]
        for role in slots[1:]:
            best=max(remaining,key=lambda pid:(fit(pid,role),int(CATALOG[pid].get('ovr') or 0)))
            lineup.append(best);remaining.remove(best)
        d.save_lineup(s,m['id'],m['formation'],lineup,m['tactics'])
    d.league_fixtures(s,mode)
    d.note(s,'32-manager demonstration data; no real accounts or budgets were imported.','info')
