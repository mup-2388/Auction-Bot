// Destructive: use only with a fresh disposable tactical demo database.
import {chromium} from 'playwright-core';import assert from 'node:assert/strict';import fs from 'node:fs';
const base=process.env.BASE_URL||'http://127.0.0.1:8001';const browser=await chromium.launch({executablePath:process.env.CHROMIUM_PATH,args:['--no-sandbox']});
const contexts=[];
async function ctx(width,uid,permission='default'){
 const c=await browser.newContext({viewport:{width,height:width<500?844:900}});contexts.push(c);
 await c.grantPermissions(['notifications'],{origin:base});
 await c.addInitScript(initial=>{
  let permission=initial;window.setTestPermission=value=>permission=value;window.permissionCalls=[];window.noticeCalls=[];
  const Native=window.Notification;
  class FakeNotification extends Native{static get permission(){return permission}static requestPermission(){window.permissionCalls.push({active:navigator.userActivation.isActive});permission='granted';return Promise.resolve(permission)}}
  window.Notification=FakeNotification;
  // Headless Chromium cannot display OS notifications here; exercise real service-worker routing with a mocked display.
  ServiceWorkerRegistration.prototype.showNotification=async function(title,opts){window.noticeCalls.push({title,body:opts.body,tag:opts.tag})};
 },permission);
 if(uid)assert((await c.request.post(base+'/auth/demo/'+uid)).ok());
 const p=await c.newPage();p.errors=[];p.on('pageerror',e=>p.errors.push(e.message));await p.goto(new URL('/?legacy=1',base).href,{waitUntil:'domcontentloaded'});
 await p.waitForFunction(()=>state&&ws?.readyState===WebSocket.OPEN);
 if(uid)await p.waitForFunction(()=>watchlistReady);
 await p.evaluate(()=>navigator.serviceWorker.ready);return [c,p];
}
try{
 const [c,a]=await ctx(390,'1');const b=await c.newPage();b.errors=[];b.on('pageerror',e=>b.errors.push(e.message));await b.goto(new URL('/?legacy=1',base).href);await b.waitForFunction(()=>watchlistReady&&ws?.readyState===WebSocket.OPEN);await b.evaluate(()=>navigator.serviceWorker.ready);
 const [other,op]=await ctx(1440,'2','denied');const [guest,gp]=await ctx(390,null);
 const current=await (await c.request.get(base+'/api/state')).json(),sold=new Set(current.sold.map(x=>x.player_id));
 const pid=['current-2000','current-2500','current-3000'].find(id=>!sold.has(id));assert(pid);
 await a.evaluate(id=>showPlayer(id),pid);await a.locator(`[data-watch="${pid}"]`).waitFor();await a.locator(`[data-watch="${pid}"]`).click();
 await a.waitForFunction(id=>watchIds.includes(id)&&!watchBusy,pid);assert.deepEqual(await a.evaluate(()=>permissionCalls),[{active:true}]);assert.deepEqual(await (await c.request.get(base+'/api/my-watchlist')).json(),[pid]);
 await b.waitForFunction(id=>watchIds.includes(id),pid); // another tab reloads its private list
 await a.evaluate(id=>showPlayer(id),pid);await a.locator(`[data-watch="${pid}"]`).click();await a.waitForFunction(id=>!watchIds.includes(id)&&!watchBusy,pid);assert.equal((await a.evaluate(()=>permissionCalls)).length,1); // removing never asks
 await a.locator(`[data-watch="${pid}"]`).click();await a.waitForFunction(id=>watchIds.includes(id),pid);assert.equal((await a.evaluate(()=>permissionCalls)).length,1);await b.waitForFunction(id=>watchIds.includes(id),pid);await b.evaluate(()=>setTestPermission('granted'));
 const info=await (await c.request.get(base+'/api/me')).json();const nominated=await c.request.post(base+'/api/action/nominate',{headers:{'x-csrf-token':info.csrf},data:{player_id:pid}});assert(nominated.ok(),await nominated.text());
 await a.locator('.watch-alert-card').waitFor();await b.locator('.watch-alert-card').waitFor();assert.equal(await op.locator('.watch-alert-card').count(),0);assert.equal(await gp.locator('.watch-alert-card').count(),0);
 await a.waitForTimeout(600);let notices=[...await a.evaluate(()=>noticeCalls),...await b.evaluate(()=>noticeCalls)];assert.equal(notices.length,1,JSON.stringify(notices));assert.match(notices[0].body,/up for auction/);
 const rect=await a.locator('.watch-alert-card').boundingBox(),nav=await a.locator('.mobile-nav').boundingBox();assert(rect.x>=0&&rect.x+rect.width<=390&&rect.y+rect.height<=nav.y+1);
 fs.mkdirSync('.cache/screenshots',{recursive:true});await a.screenshot({path:'.cache/screenshots/watchlist-alert-mobile.png'});
 await a.locator('[data-watch-alert-close]').click();assert.equal(await a.locator('.watch-alert-card').count(),0);
 await a.evaluate(()=>receive({...state,version:state.version+1}));assert.equal(await a.locator('.watch-alert-card').count(),0);
 await b.locator('[data-watch-alert-open]').click();assert.equal(await b.evaluate(()=>page),'auction');assert.equal(await b.locator('.watch-alert-card').count(),0);
 // Reload shows an active watched lot in-site but does not send a second browser notification.
 await a.reload();await a.waitForFunction(()=>watchlistReady);await a.locator('.watch-alert-card').waitFor();assert.equal((await a.evaluate(()=>noticeCalls)).length,0);
 // Denied permission still permits an in-site alert; another manager's list stays private.
 await op.evaluate(id=>showPlayer(id),pid);if(await op.locator('[data-floating-close]').isVisible())await op.locator('[data-floating-close]').click();await op.locator(`[data-watch="${pid}"]`).click();await op.waitForFunction(id=>watchIds.includes(id),pid);await op.locator('.watch-alert-card').waitFor();assert.equal((await op.evaluate(()=>permissionCalls)).length,0);assert.equal((await op.evaluate(()=>noticeCalls)).length,0);
 assert.deepEqual(await (await other.request.get(base+'/api/my-watchlist')).json(),[pid]);
 await op.screenshot({path:'.cache/screenshots/watchlist-alert-desktop.png'});
 await op.setViewportSize({width:320,height:568});const small=await op.locator('.watch-alert-card').boundingBox(),smallNav=await op.locator('.mobile-nav').boundingBox();assert(small.x>=0&&small.x+small.width<=320&&small.y+small.height<=smallNav.y+1);
 await a.evaluate(id=>showPlayer(id),pid);if(await a.locator('[data-floating-close]').isVisible())await a.locator('[data-floating-close]').click();await a.locator(`[data-watch="${pid}"]`).click();await a.waitForFunction(id=>!watchIds.includes(id),pid);assert.equal(await a.locator('.watch-alert-card').count(),0);
 // A different login in another tab must never load its list into stale manager state.
 await c.request.post(base+'/auth/demo/2');assert.equal(await a.evaluate(()=>loadWatchlist(true)),false);assert.equal(await a.evaluate(()=>watchlistReady),false);assert.equal(await a.locator('.watch-alert-card').count(),0);
 for(const p of [a,b,op,gp])assert.deepEqual(p.errors,[]);
 console.log('Live save, gesture permission, privacy, cross-tab sync/dedupe, nomination, reload, denied permission and responsive alert passed.');
}finally{for(const c of contexts)await c.close();await browser.close()}
