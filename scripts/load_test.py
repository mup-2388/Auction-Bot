"""Local demo-only smoke load: 32 simulated bidders and 10 spectator sockets.

This is not a hosting capacity or India-latency benchmark. It MUTATES demo data.
"""
import asyncio
import statistics
import time
import uuid
import httpx
import websockets

BASE='http://127.0.0.1:8000'

async def main():
    admin=httpx.AsyncClient(base_url=BASE)
    if not (await admin.get('/api/me')).json()['demo']:
        raise SystemExit('Refusing to run outside demo mode.')
    await admin.post('/auth/demo/1'); csrf=(await admin.get('/api/me')).json()['csrf']
    headers={'x-csrf-token':csrf}
    state=(await admin.get('/api/state')).json()
    for uid in range(1,33):
        if str(uid) not in state['managers']:
            r=await admin.post('/api/action/register',headers=headers,json={'user_id':str(uid),'name':f'Demo {uid}'})
            if r.status_code!=200: raise RuntimeError(r.text)
    r=await admin.post('/api/action/draw',headers=headers,json={'all':True})
    if r.status_code not in (200,400): raise RuntimeError(r.text)
    state=(await admin.get('/api/state')).json()
    if state['lot']['status']=='paused': await admin.post('/api/action/resume_auction',headers=headers,json={})
    state=(await admin.get('/api/state')).json(); lot=state['lot']
    clients=[]
    for uid in range(1,33):
        c=httpx.AsyncClient(base_url=BASE);await c.post(f'/auth/demo/{uid}'); token=(await c.get('/api/me')).json()['csrf'];clients.append((c,token))
    sockets=await asyncio.gather(*(websockets.connect('ws://127.0.0.1:8000/ws',max_queue=64) for _ in range(42)))
    async def bid(i,client,token):
        t=time.perf_counter()
        response=await client.post('/api/action/bid',headers={'x-csrf-token':token},json={'amount':lot['price']+1+i,'lot_id':lot['id'],'key':str(uuid.uuid4())})
        return (response.status_code,(time.perf_counter()-t)*1000)
    results=await asyncio.gather(*(bid(i,*entry) for i,entry in enumerate(clients)))
    latency=sorted(x[1] for x in results)
    print(f'42 local WebSockets, 32 concurrent bid requests: {sum(r[0]==200 for r in results)} accepted, {sum(r[0]==400 for r in results)} rejected by rules, {sum(r[0] not in (200,400) for r in results)} errors; p95 {latency[int(.95*(len(latency)-1))]:.0f} ms. Local smoke test only.')
    await asyncio.gather(*(s.close() for s in sockets));await asyncio.gather(*(c.aclose() for c,_ in clients));await admin.aclose()

if __name__=='__main__': asyncio.run(main())
