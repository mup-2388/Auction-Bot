// Destructive: use disposable seeded demo databases. The default test expects
// auto_pool=false, an 8-second test duration and queue [current-2000, current-2500].
// MODE=exhausted expects auto_pool=true and all manager squads full.
// MODE=sold expects auto_pool=false, a single queued player and eligible manager 2.
import {chromium} from 'playwright-core';import assert from 'node:assert/strict';
const base=process.env.BASE_URL||'http://127.0.0.1:8001',mode=process.env.MODE||'queue';
const browser=await chromium.launch({executablePath:process.env.CHROMIUM_PATH,args:['--no-sandbox']});const contexts=[];
async function make(uid,width=390){const c=await browser.newContext({viewport:{width,height:844}});contexts.push(c);if(uid)assert((await c.request.post(`${base}/auth/demo/${uid}`)).ok());const p=await c.newPage();p.errors=[];p.on('pageerror',e=>p.errors.push(e.message));await p.goto(new URL('/?legacy=1',base).href);await p.waitForFunction(()=>state&&ws?.readyState===1);return [c,p]}
try{
 const [admin,a]=await make('1'),[guest,g]=await make(null,320);const csrf=(await(await admin.request.get(base+'/api/me')).json()).csrf;
 async function act(action,data={}){const r=await admin.request.post(`${base}/api/action/${action}`,{headers:{'x-csrf-token':csrf},data});assert(r.ok(),`${action}: ${await r.text()}`)}
 for(const p of [a,g]){assert.equal(await p.locator('.notice').count(),0);assert.match(await p.locator('.no-player').innerText(),/THE FLOOR IS QUIET/)}
 if(mode==='queue'){
  const [bidder,b]=await make('2',1440);
  await act('queue_next');await Promise.all([a,b,g].map(p=>p.waitForFunction(()=>state.lot?.status==='live'&&state.lot.player_id==='current-2000')));
  const first=await a.evaluate(()=>state.lot.id);
  await a.locator('#bid-form input').fill('40');await a.locator('#bid-form input').focus();await b.locator('[data-quick="1"]').click();
  await a.waitForFunction(()=>state.lot?.leader==='2');assert.equal(await a.locator('#bid-form input').inputValue(),'40');assert(await a.locator('#bid-form input').evaluate(e=>document.activeElement===e));
  // A focused custom bid must not prevent a completed lot from repainting.
  await a.waitForFunction(()=>state.lot?.status==='sold');await a.waitForFunction(()=>document.querySelector('#countdown')?.textContent==='SOLD');
  assert.equal(await a.locator('#bid-form input').isDisabled(),true);assert.equal(await a.locator('.no-player').count(),0);
  await act('pause_auction');await a.waitForFunction(()=>state.queue_paused&&!state.next_at);await a.waitForTimeout(400);assert.equal(await a.locator('#countdown').innerText(),'SOLD','the result must not be replaced by 0s');assert.equal(await a.locator('.no-player').count(),0);await act('resume_auction');
  await g.waitForFunction(()=>state.lot?.player_id==='current-2500'&&state.lot.status==='live');
  await a.waitForFunction(()=>state.lot?.player_id==='current-2500'&&state.lot.status==='live');
  await act('pause_auction');await a.waitForFunction(()=>state.lot?.status==='paused');assert.equal(await a.locator('.no-player').count(),0);await act('resume_auction');await a.waitForFunction(()=>state.lot?.status==='live');await a.locator('#bid-form input').fill('50');await a.locator('#bid-form input').focus();
  await Promise.all([a,g].map(p=>p.waitForFunction(()=>state.lot?.status==='unsold'&&!state.next_at)));
  for(const p of [a,g]){await p.locator('.no-player').waitFor();assert.match(await p.locator('.no-player').innerText(),/THE FLOOR IS QUIET/);assert.equal(await p.locator('#bid-form').count(),0);assert.equal(await p.locator('#countdown').count(),0)}
  assert(await a.locator('[data-action="resume_auction"]').isDisabled(),'resume is disabled when the queue is empty and auto-pool is off');
  let s=await(await admin.request.get(`${base}/api/state`)).json();assert(s.sold.some(x=>x.lot_id===first));assert(s.unsold.includes('current-2500'));assert.equal(s.lot.player_id,'current-2500');
  await g.reload();await g.locator('.no-player').waitFor();assert.equal(await g.locator('.notice').count(),0);
  // Adding to a finished queue starts a new lot; the earlier sale can still be undone.
  await act('queue_add',{player_id:'current-3000'});await a.waitForFunction(()=>state.next_at!=null);await a.waitForFunction(()=>state.lot?.player_id==='current-3000'&&state.lot.status==='live',null,{timeout:15000});
  assert.equal(await a.locator('.no-player').count(),0);await act('undo_sale',{lot_id:first});s=await(await admin.request.get(`${base}/api/state`)).json();assert(!s.sold.some(x=>x.lot_id===first));assert(s.unsold.includes('current-2000'));
  await act('unsold');await a.waitForFunction(()=>state.lot?.status==='unsold'&&!state.next_at);await a.locator('.no-player').waitFor();
  await act('nominate',{player_id:'current-2500'});await a.waitForFunction(()=>state.lot?.status==='live'&&state.lot.player_id==='current-2500');assert.equal(await a.locator('.no-player').count(),0);
  assert.deepEqual(b.errors,[]);
 }else if(mode==='sold'){
  const [bidder,b]=await make('2');await act('queue_next');await b.waitForFunction(()=>state.lot?.status==='live');
  const lotId=await b.evaluate(()=>state.lot.id);await b.locator('[data-quick="1"]').click();await a.waitForFunction(()=>state.lot?.leader==='2');await a.locator('#bid-form input').fill('40');await a.locator('#bid-form input').focus();
  await a.waitForFunction(()=>state.lot?.status==='sold'&&!state.next_at);await a.locator('.no-player').waitFor();assert.equal(await a.locator('#bid-form').count(),0);assert.equal(await a.locator('#countdown').count(),0);
  const s=await(await admin.request.get(`${base}/api/state`)).json();assert(s.sold.some(x=>x.lot_id===lotId));await g.reload();await g.locator('.no-player').waitFor();
  await act('undo_sale',{lot_id:lotId});assert((await(await admin.request.get(`${base}/api/state`)).json()).unsold.includes('current-2000'));assert.deepEqual(b.errors,[]);
 }else{
  await act('nominate',{player_id:'current-2000'});await a.waitForFunction(()=>state.lot?.status==='live');
  await a.waitForFunction(()=>state.lot?.status==='unsold'&&state.next_at);await a.waitForFunction(()=>document.querySelector('#countdown')?.textContent==='UNSOLD');
  await a.waitForFunction(()=>!state.next_at&&Boolean(state.auction_end_reason));await a.locator('.no-player').waitFor();assert.match(await a.locator('.no-player').innerText(),/No eligible unoffered players/);
  assert.equal(await a.locator('#countdown').count(),0);assert.equal((await(await admin.request.get(`${base}/api/state`)).json()).lot.status,'unsold');
  await g.reload();await g.locator('.no-player').waitFor();
  await act('nominate',{player_id:'current-2500'});await a.waitForFunction(()=>state.lot?.status==='live'&&state.lot.player_id==='current-2500');assert.equal(await a.evaluate(()=>state.auction_end_reason),null);
 }
 for(const p of [a,g])assert.deepEqual(p.errors,[]);
 console.log(`${mode}: quiet state and retained-history checks passed`);
}finally{for(const c of contexts)await c.close();await browser.close()}
