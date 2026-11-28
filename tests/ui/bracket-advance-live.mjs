// DESTRUCTIVE to its target: use ONLY a fresh, disposable 16-team demo server.
// Start with DEMO_MODE=true, ADMIN_IDS=1 and an isolated database.
// BASE_URL=http://127.0.0.1:8000 CHROMIUM_PATH=/path/to/chromium node tests/ui/bracket-advance-live.mjs
import {chromium,request} from 'playwright-core';
import assert from 'node:assert/strict';
const baseURL=process.env.BASE_URL||'http://127.0.0.1:8000';
const admin=await request.newContext({baseURL});const browser=await chromium.launch({executablePath:process.env.CHROMIUM_PATH,args:['--no-sandbox']});
try{
 assert((await admin.post('/auth/demo/1')).ok());const me=await (await admin.get('/api/me')).json();assert(me.demo&&me.is_admin);
 const p=await browser.newPage({viewport:{width:1440,height:900}}),errors=[];p.on('pageerror',e=>errors.push(e.message));
 await p.goto(new URL('/?legacy=1',baseURL).href,{waitUntil:'domcontentloaded'});await p.waitForFunction(()=>state?.format==='knockout'&&ws?.readyState===WebSocket.OPEN);
 await p.evaluate(()=>document.querySelector('[data-page="standings"]').click());
 const ids=await p.evaluate(()=>state.fixtures.filter(f=>f.stage==='Knockout').map(f=>f.id));assert.equal(ids.length,8);
 for(let i=0;i<2;i++){
  const res=await admin.post('/api/action/quick_sim',{data:{fixture_id:ids[i]},headers:{'x-csrf-token':me.csrf}});assert(res.ok(),await res.text());
  await p.waitForFunction(id=>state.fixtures.find(f=>f.id===id)?.status==='finished',ids[i],{timeout:60000});
  const expected=await p.evaluate(()=>{const fs=state.fixtures.filter(f=>f.stage==='Knockout');return fs.slice(0,2).map(f=>f.status==='finished'?state.managers[f.winner].club:'TBD')});
  const slot=p.locator('.bk-left').nth(1).locator('.bk-placeholder').first();
  await p.waitForFunction(names=>{const el=document.querySelectorAll('.bk-left')[1]?.querySelector('.bk-placeholder');return el?.getAttribute('aria-label')?.includes(names.join(' versus '))},expected,{timeout:10000});
  assert.equal(await slot.locator('img').count(),i+1);assert.equal(await p.locator('button.bk-match').count(),8);
 }
 assert.deepEqual(errors,[]);console.log('Actual quick-sim finishes broadcast each official winner into the next slot without a fabricated fixture.');
}finally{await admin.dispose();await browser.close()}
