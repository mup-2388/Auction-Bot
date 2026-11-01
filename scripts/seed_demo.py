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
    d.nominate(s,ids[0]);d.bid(s,'2',75,s['lot']['id'],'demo-bid-123456');d.pause_lot(s)
    d.note(s,'Demo event: data is fictional and can be reset.', 'info')
print('Seeded local demo.')
