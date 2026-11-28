// Uses a disposable 32-manager demo database, with managers 1 and 2 able to bid.
import {chromium} from 'playwright-core';import assert from 'node:assert/strict';
const base=process.env.BASE_URL||'http://127.0.0.1:8001';
const browser=await chromium.launch({executablePath:process.env.CHROMIUM_PATH,args:['--no-sandbox']});const contexts=[];const pages=[];
async function make(uid,width=1440){const c=await browser.newContext({viewport:{width,height:width<500?844:900}});contexts.push(c);if(uid)assert((await c.request.post(base+'/auth/demo/'+uid)).ok());const p=await c.newPage();pages.push(p);p.errors=[];p.on('pageerror',e=>p.errors.push(e.message));await p.goto(new URL('/?legacy=1',base).href);await p.waitForFunction(()=>state&&onlineManagers!==null&&ws?.readyState===1);return [c,p]}
async function waitOnline(p,ids){await p.waitForFunction(ids=>JSON.stringify([...onlineManagers].sort())===JSON.stringify([...ids].sort()),ids)}
try{
 const [guest,g]=await make(null,390);await waitOnline(g,[]);assert.match(await g.locator('.presence-count').innerText(),/0 online/i);
 assert.equal(await g.locator('.presence-card:not(.is-example)').count(),0);assert.equal(await g.locator('.presence-card.is-example').count(),6);assert.match(await g.locator('.presence-demo-head').innerText(),/not connected or included in the count/i);
 await g.locator('[data-presence-demo-toggle]').click();assert.equal(await g.locator('.presence-card.is-example').count(),0);await g.locator('[data-presence-demo-toggle]').click();assert.equal(await g.locator('.presence-card.is-example').count(),6);
 const example=g.locator('.presence-card.is-example[data-view-squad="2"]');await example.focus();await g.locator('.presence-example-rail').evaluate(el=>el.scrollLeft=80);
 const [one,a]=await make('1');await waitOnline(g,['1']);assert(await g.locator('.presence-card.is-example[data-view-squad="2"]').evaluate(el=>document.activeElement===el));
 assert((await g.locator('.presence-example-rail').evaluate(el=>el.scrollLeft))>0,'live updates preserve rail scroll');await waitOnline(a,['1']);assert.equal(await g.locator('.presence-card:not(.is-example)').count(),1);assert.match(await g.locator('.presence-card:not(.is-example)').innerText(),/Demo Manager 01/);
 const tab=await one.newPage();pages.push(tab);tab.errors=[];tab.on('pageerror',e=>tab.errors.push(e.message));await tab.goto(new URL('/?legacy=1',base).href);await tab.waitForFunction(()=>onlineManagers!==null&&ws?.readyState===1);await waitOnline(tab,['1']);assert.equal(await g.locator('.presence-card:not(.is-example)').count(),1);
 await a.close();await waitOnline(g,['1']);
 const [two,b]=await make('2');await waitOnline(g,['1','2']);assert.equal(await g.locator('.presence-card:not(.is-example)').count(),2);
 const [unknown,u]=await make('99');await waitOnline(u,['1','2']);assert.equal((await (await unknown.request.get(base+'/api/presence/heartbeat')).json()).ticket,null);assert.equal(await g.locator('.presence-card:not(.is-example)').count(),2);
 // Only real, registered sessions can be counted, even with a copied ticket or forged ID.
 const stolen=(await (await two.request.get(base+'/api/presence/heartbeat')).json()).ticket;assert(stolen);
 await g.evaluate(async ticket=>{const x=new WebSocket(`${location.protocol==='https:'?'wss':'ws'}://${location.host}/ws`);await new Promise(resolve=>x.onopen=resolve);x.send('presence-v1');x.send(JSON.stringify({type:'presence-v1',ticket}));window.forgedSocket=x},stolen);
 await g.waitForTimeout(350);await waitOnline(g,['1','2']);assert.equal(await g.locator('.presence-card:not(.is-example)').count(),2);await g.evaluate(()=>forgedSocket.close());
 // Bid leader is labelled but presence does not imply bidding.
 const info=await (await one.request.get(base+'/api/me')).json();const nominate=await one.request.post(base+'/api/action/nominate',{headers:{'x-csrf-token':info.csrf},data:{player_id:'current-2000'}});assert(nominate.ok(),await nominate.text());
 await b.waitForFunction(()=>state.lot?.status==='live');await b.locator('[data-quick="1"]').click();await g.waitForFunction(()=>state.lot?.leader==='2');
 assert.match(await g.locator('.presence-card:not(.is-example)[data-view-squad="2"]').innerText(),/LEADING BID/);
 // Main auction controls still accept custom bids and update quick increments.
 await tab.locator('#bid-form input').fill('85');await tab.locator('#bid-form button').click();await g.waitForFunction(()=>state.lot?.leader==='1'&&state.lot.price===85);
 await b.waitForFunction(()=>state.lot?.price===85);
 assert.deepEqual(await b.locator('.bid-controls [data-quick]').allTextContents(),['+5M','+10M','+20M']);await b.locator('[data-quick="5"]').click();await g.waitForFunction(()=>state.lot?.leader==='2'&&state.lot.price===90);

 // Logging out removes every socket with that session, while another manager stays online.
 const logout=await one.request.post(base+'/auth/logout',{headers:{'x-csrf-token':info.csrf}});assert(logout.ok());await waitOnline(g,['2']);
 // Switching the same browser to another demo manager removes the old identity and reconnects as the new one.
 assert((await two.request.post(base+'/auth/demo/3')).ok());await waitOnline(g,[]);await waitOnline(g,['3']);await b.waitForFunction(()=>me.user?.id==='3'&&onlineManagers?.includes('3'));
 assert.equal(await g.locator('.presence-card:not(.is-example)[data-view-squad="2"]').count(),0);
 // The real card opens the corresponding squad; examples also remain clearly labelled.
 await g.locator('.presence-card:not(.is-example)[data-view-squad="3"]').click();await g.waitForFunction(()=>page==='club'&&viewSquadId==='3');await g.evaluate(()=>document.querySelector('[data-page="auction"]').click());
 await g.waitForFunction(()=>onlineManagers?.includes('3'));const rail=await g.locator('.presence-example-rail').evaluate(el=>({client:el.clientWidth,scroll:el.scrollWidth}));assert(rail.scroll>rail.client,'mobile examples scroll horizontally');
 const body=await g.evaluate(()=>({width:document.documentElement.scrollWidth,viewport:innerWidth}));assert(body.width<=body.viewport,'no page-level mobile overflow');
 // Presence is patched independently of bid input while a new manager connects.
 await g.evaluate(()=>document.querySelector('[data-page="auction"]').click());const input=b.locator('#bid-form input'); // may be disabled if demo manager 3 cannot bid after a leader change
 if(await input.isEnabled()){await input.fill('42');await input.focus();const [four,f]=await make('4');await waitOnline(g,['3','4']);assert.equal(await input.inputValue(),'42');assert(await input.evaluate(el=>document.activeElement===el));await f.close()}
 // Exercise the real-card layout at capacity with long names, no club, and failed photos.
 const [edge,x]=await make(null,320);
 await x.evaluate(()=>{me.demo=false;onlineManagers=Object.keys(state.managers);state.managers['1'].name='Long manager name '.repeat(4)+'<test>';state.managers['1'].club='';patchAuctionPresence()});
 assert.equal(await x.locator('.presence-card').count(),32);assert.match(await x.locator('.presence-count').innerText(),/32 online/i);
 const first=x.locator('.presence-card[data-view-squad="1"]');assert.match(await first.getAttribute('aria-label'),/Awaiting club draw.*online.*view squad/);assert.match(await first.innerText(),/<test>/);assert.equal(await first.locator('test').count(),0);
 assert.equal(await first.locator('.presence-crest').count(),0);const photo=first.locator('.presence-photo');await photo.evaluate(el=>el.src='/missing-profile-test.png');await x.waitForFunction(()=>document.querySelector('.presence-card[data-view-squad="1"] .presence-photo')?.getAttribute('src')==='/assets/silhouette.png');
 const size=await first.boundingBox();assert(size.width>=44&&size.height>=44);assert((await x.locator('.presence-rail').evaluate(el=>el.scrollWidth))>(await x.locator('.presence-rail').evaluate(el=>el.clientWidth)));
 const last=x.locator('.presence-card[data-view-squad="32"]');await last.focus();const before=await x.locator('.presence-rail').evaluate(el=>el.scrollLeft);assert(before>0);await x.evaluate(()=>patchAuctionPresence());assert(await last.evaluate(el=>document.activeElement===el));assert.equal(await x.locator('.presence-rail').evaluate(el=>el.scrollLeft),before);
 assert.equal(await x.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),true,'long names do not widen the document');
 const initials=await x.evaluate(()=>{me.demo=true;const host=document.createElement('div');host.innerHTML=presenceManagerCard({id:'long',name:'9'.repeat(80),club:''},true);return host.querySelector('.presence-demo-initials').textContent});assert.equal(initials.length,3,'long numeric demo names cannot overflow avatars');
 for(const p of pages)if(!p.isClosed())assert.deepEqual(p.errors,[]);
 console.log('Presence: real sessions, tabs, guests, forged tickets, logout/switch, leader, demo labels and mobile layout passed.');
}finally{for(const c of contexts)await c.close();await browser.close()}
