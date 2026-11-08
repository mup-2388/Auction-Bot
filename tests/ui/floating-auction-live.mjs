// Destructive: run only against a disposable demo with managers 1 and 2 below 16 players.
import {chromium} from 'playwright-core';import assert from 'node:assert/strict';
const base=process.env.BASE_URL||'http://127.0.0.1:8001';const browser=await chromium.launch({executablePath:process.env.CHROMIUM_PATH,args:['--no-sandbox']});const contexts=[];
async function make(width,uid){
 const c=await browser.newContext({viewport:{width,height:width<=400?844:900}});contexts.push(c);if(uid)assert((await c.request.post(`${base}/auth/demo/${uid}`)).ok());
 const p=await c.newPage(),errors=[];p.on('pageerror',e=>errors.push(e.message));await p.goto(base);await p.waitForFunction(()=>state&&ws?.readyState===WebSocket.OPEN);p.errors=errors;return [c,p];
}
try{
 const [admin,a]=await make(390,'1'),[c2,b]=await make(1440,'2'),[cg,g]=await make(320,null);
 assert.equal(await a.locator('.floating-auction-card').count(),0);
 const csrf=(await (await admin.request.get(base+'/api/me')).json()).csrf;
 async function act(action,payload={}){const r=await admin.request.post(`${base}/api/action/${action}`,{headers:{'x-csrf-token':csrf},data:payload});assert(r.ok(),`${action}: ${await r.text()}`);return r.json()}
 const r0=await (await admin.request.get(base+'/api/state')).json(),sold=new Set(r0.sold.map(x=>x.player_id)),ids=['current-2000','current-2500','current-3000'].filter(id=>!sold.has(id));assert(ids.length>=2);
 await act('nominate',{player_id:ids[0]});await Promise.all([a,b,g].map(p=>p.locator('.floating-auction-card').waitFor()));
 assert.equal(await a.locator('[data-floating-quick="0"]').innerText(),'BID 25M');assert.equal(await a.locator('[data-floating-quick]:visible').count(),1);
 const original=await a.evaluate(()=>state.lot.id);
 await a.evaluate(()=>document.querySelector('button[data-page="squad"]').click());await b.evaluate(()=>document.querySelector('button[data-page="players"]').click());
 for(const p of [a,b,g])assert.equal(await p.locator('.floating-auction-card').count(),1);
 assert.equal(await g.locator('#floating-bid-form button').isDisabled(),true);assert.equal(await g.locator('[data-floating-quick="0"]').isDisabled(),true);
 for(const p of [a,g]){const card=await p.locator('.floating-auction-card').boundingBox(),nav=await p.locator('.mobile-nav').boundingBox();assert(card.x>=0&&card.x+card.width<=p.viewportSize().width&&card.y+card.height<nav.y,'card fits above mobile nav')}
 // A bid arriving while the user types must update the card without erasing the draft or focus.
 const input=a.locator('#floating-bid-form input');await input.fill('40');await input.focus();let bidRequests=0;
 await b.route('**/api/action/bid',async route=>{bidRequests++;await new Promise(resolve=>setTimeout(resolve,250));await route.continue()});
 await b.locator('[data-floating-quick="0"]').click();await b.evaluate(()=>floatingBid(state.lot.id,25));
 await a.waitForFunction(()=>state.lot?.leader==='2'&&state.lot.price===25);assert.equal(await input.inputValue(),'40');assert(await input.evaluate(el=>document.activeElement===el));assert.equal(bidRequests,1);await b.unroute('**/api/action/bid');await b.evaluate(()=>document.querySelector('#toast').classList.remove('show'));
 assert.match(await a.locator('[data-floating-leader]').innerText(),/Demo Manager 02/);assert((await a.locator('[data-floating-crest]').getAttribute('src')).includes('/assets/logos/'));
 assert.equal(await b.locator('[data-floating-quick="0"]').isDisabled(),true);await a.locator('#floating-bid-form button').click();
 await b.waitForFunction(()=>state.lot?.leader==='1'&&state.lot.price===40);assert.equal(await a.locator('[data-floating-quick="0"]').isDisabled(),true);
 let state=await (await admin.request.get(base+'/api/state')).json();assert.equal(state.lot.price,40);assert.equal(state.lot.leader,'1');assert(state.lot.deadline-state.server_time<=20.5&&state.lot.deadline-state.server_time>10);
 // Invalid, stale and disconnected requests never place a different or unexpected bid.
 await b.locator('#floating-bid-form input').fill('40');await b.locator('#floating-bid-form button').click();await b.locator('#toast.show').waitFor();assert.match(await b.locator('#toast').innerText(),/minimum bid/i);
 state=await (await admin.request.get(base+'/api/state')).json();assert.equal(state.lot.price,40);
 await b.locator('#floating-bid-form input').fill('85');await b.locator('#floating-bid-form button').click();await a.waitForFunction(()=>state.lot?.leader==='2'&&state.lot.price===85);
 assert.deepEqual(await a.locator('[data-floating-quick]').allTextContents(),['+5M','+10M','+20M']);
 state=await (await admin.request.get(base+'/api/state')).json();assert.equal(state.lot.price,85);
 // The card follows the manager into the actual individual-tactics modal, including keyboard focus.
 await a.locator('[name="adv_attack_1"]').selectOption('anchoring');await a.waitForFunction(()=>document.querySelector('.tactic-picker-card')?.contains(document.querySelector('#floating-auction')));
 await a.locator('#floating-bid-form input').fill('90');assert(await a.locator('#floating-bid-form input').evaluate(el=>document.activeElement===el));
 await a.locator('#floating-bid-form button').click();await b.waitForFunction(()=>state.lot?.leader==='1'&&state.lot.price===90);
 // Dismiss inside the modal, then navigate and reload: this lot stays hidden only for this tab.
 await a.locator('[data-floating-close]').click();assert.equal(await a.locator('.floating-auction-card').count(),0);await a.locator('[data-tactic-cancel]').last().click();
 await a.evaluate(()=>document.querySelector('button[data-page="fixtures"]').click());await a.reload();await a.waitForFunction(()=>state&&ws?.readyState===1);assert.equal(await a.locator('.floating-auction-card').count(),0);assert.equal(await b.locator('.floating-auction-card').count(),1);
 await act('pause_auction');await b.waitForFunction(()=>state.lot?.status==='paused');assert.equal(await b.locator('#floating-bid-form button').isDisabled(),true);assert.match(await b.locator('[data-floating-kicker]').innerText(),/PAUSED/);
 await act('resume_auction');await b.waitForFunction(()=>state.lot?.status==='live');assert.equal(await b.locator('#floating-bid-form button').isDisabled(),false);await act('pause_auction');await b.waitForFunction(()=>state.lot?.status==='paused');
 await act('unsold');await b.waitForFunction(()=>state.lot?.status==='unsold');await b.waitForFunction(()=>!document.querySelector('.floating-auction-card'));
 await act('nominate',{player_id:ids[1]});await a.locator('.floating-auction-card').waitFor();await b.locator('.floating-auction-card').waitFor();assert.notEqual(await a.evaluate(()=>state.lot.id),original);
 // Match-preview dialogs retain the floating card in their modal focus boundary.
 await a.evaluate(()=>document.querySelector('button[data-page="fixtures"]').click());await a.locator('[data-fixture]').first().click();
 await a.waitForFunction(()=>document.querySelector('.post-match-card')?.contains(document.querySelector('#floating-auction')));
 const cardY=(await a.locator('.floating-auction-card').boundingBox()).y;await a.evaluate(()=>document.querySelector('.post-match-card').scrollTop=300);assert.equal((await a.locator('.floating-auction-card').boundingBox()).y,cardY);
 await a.locator('#floating-bid-form input').focus();await a.keyboard.press('Tab');assert(await a.locator('#floating-bid-form button').evaluate(el=>document.activeElement===el));
 await a.evaluate(()=>closeFullTime());await a.waitForFunction(()=>document.querySelector('#floating-auction').parentElement===document.body);
 const before=await (await admin.request.get(base+'/api/state')).json();await b.evaluate(id=>floatingBid(id,100),original);const after=await (await admin.request.get(base+'/api/state')).json();assert.equal(after.lot.id,before.lot.id);assert.equal(after.lot.price,before.lot.price);assert.equal(after.lot.leader,before.lot.leader);
 // Disconnected websocket disables bids rather than allowing a stale price.
 await b.evaluate(()=>{ws.close()});await b.waitForFunction(()=>!floatingOnline()&&document.querySelector('#floating-bid-form button')?.disabled);assert(await b.locator('#floating-bid-form button').isDisabled());
 for(const p of [a,b,g])assert.deepEqual(p.errors,[]);
 console.log('Floating auction: live bids, draft preservation, modal access, privacy, stale/invalid bids, pause, close/reload, next lot and disconnect passed.');
}finally{for(const c of contexts)await c.close();await browser.close()}
