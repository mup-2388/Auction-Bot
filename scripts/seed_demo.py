"""Seed a clearly labelled throwaway demo. Never run against a real event database."""
import os
os.environ.setdefault('DEMO_MODE','true')
if os.environ.get('DEMO_MODE') != 'true': raise SystemExit('Requires DEMO_MODE=true')
from app import domain as d, store
from app.catalog import CATALOG
store.setup()
with store.transaction() as s:
    s.clear();s.update(store.initial())
    for uid,name,club in [('1','Aarav','Real Madrid'),('2','Zain','Liverpool'),('3','Maya','AC Milan'),('4','Rohan','Arsenal')]:
        d.register(s,uid,name);s['managers'][uid]['club']=club
    ids=list(CATALOG)
    for uid,pid,price in [('1',ids[1],80),('2',ids[10],65),('3',ids[2],55),('4',ids[25],45)]:
        d.nominate(s,pid);d.bid(s,uid,price,s['lot']['id'],'demo-'+uid+'-123456');d.settle(s)
    # Give each demo manager a usable XI and a small bench while leaving three
    # roster places open, so the auction and squad editor can both be tried immediately.
    queued = [ids[i] for i in (3,4,5,6,7,8,9)]
    used = {x['player_id'] for x in s['sold']} | set(queued) | {ids[0]}
    from app.simulation import formation_slots, fit
    for uid in ('1','2','3','4'):
        for pos in ('GK','GK','LB','CB','CB','RB','CM','CM','CM','LW','ST','RW'):
            candidate = next(p for p in CATALOG.values() if p['id'] not in used and p['position']==pos and 72 <= p['ovr'] <= 82)
            used.add(candidate['id'])
            d.nominate(s,candidate['id']); d.bid(s,uid,25,s['lot']['id'],'demo-roster-'+candidate['id']); d.settle(s)
        m=s['managers'][uid]
        keeper=next(pid for pid in m['players'] if d.is_gk(pid))
        remaining=[pid for pid in m['players'] if not d.is_gk(pid)]
        xi=[keeper]
        for role in formation_slots(m['formation'])[1:]:
            best=max(remaining,key=lambda pid:(fit(pid,role),CATALOG[pid]['ovr']))
            xi.append(best); remaining.remove(best)
        d.save_lineup(s,uid,m['formation'],xi,m['tactics'])
    s['queue'] = queued
    d.nominate(s,ids[0]);d.bid(s,'2',75,s['lot']['id'],'demo-bid-123456');d.pause_lot(s)
    d.note(s,'Demo event: data is fictional and can be reset.', 'info')
print('Seeded local demo.')
