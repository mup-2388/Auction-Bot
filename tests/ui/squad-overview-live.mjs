// Writes a lineup: ONLY use against an isolated, disposable demo database.
import {chromium} from 'playwright-core';import assert from 'node:assert/strict';
const baseURL=process.env.BASE_URL||'http://127.0.0.1:8000';
const browser=await chromium.launch({executablePath:process.env.CHROMIUM_PATH,args:['--no-sandbox']});
try{
 for(const [width,height] of [[1440,900],[390,844]]){
  const context=await browser.newContext({viewport:{width,height}}),errors=[];const p=await context.newPage();p.on('pageerror',e=>errors.push(e.message));
  assert((await context.request.post(baseURL+'/auth/demo/1')).ok());await p.goto(new URL('/?legacy=1',baseURL).href,{waitUntil:'domcontentloaded'});await p.waitForFunction(()=>state?.managers?.['1']&&ws?.readyState===WebSocket.OPEN);
  await p.evaluate(()=>document.querySelector('button[data-page="teams"]').click());await p.locator('[data-view-squad="1"]').click();await p.locator('.club-squad [data-page="squad"]').click();
  const [oldStarter,newStarter,benchIndex]=await p.evaluate(()=>{const m=own(),bench=m.players.filter(id=>!squadDraft.slots.includes(id)),i=bench.findIndex(id=>player(id).position!=='GK');return [squadDraft.slots[1],bench[i],i]});
  await p.locator('[data-lineup-slot="1"]').click();await p.locator(`[data-lineup-bench="${benchIndex}"]`).click();await p.locator('#lineup-form button[type="submit"]').click();
  await p.waitForFunction(()=>page==='club'&&!lineupSaving);assert.equal(await p.locator('.club-pitch [data-player="'+newStarter+'"]').count(),1);assert.equal(await p.locator('.club-sub[data-player="'+oldStarter+'"]').count(),1);
  const saved=await (await context.request.get(baseURL+'/api/state')).json();assert.equal(saved.managers['1'].lineup[1],newStarter);
  await p.reload();await p.waitForFunction(()=>state?.managers?.['1']);assert.equal(await p.evaluate(()=>state.managers['1'].lineup[1]),newStarter);
  assert.deepEqual(errors,[]);console.log(`${width}x${height}: actual lineup save, return to squad, persistence and reload passed`);await context.close();
 }
 const context=await browser.newContext({viewport:{width:390,height:844}}),p=await context.newPage();
 assert((await context.request.post(baseURL+'/auth/demo/19')).ok());await p.goto(new URL('/?legacy=1',baseURL).href,{waitUntil:'domcontentloaded'});await p.waitForFunction(()=>state?.managers?.['19']&&me.user?.id==='19');
 await p.evaluate(()=>document.querySelector('button[data-page="teams"]').click());
 assert.equal(await p.locator('.squad-list-card').first().getAttribute('data-view-squad'),'19');
 assert.equal(await p.locator('.squad-list-card').first().locator('i').innerText(),'YOU');
 await p.locator('.squad-list-card').first().click();assert.match(await p.locator('.squad-heading .eyebrow').innerText(),/Demo Manager 19/);
 console.log('Actual demo manager 19 is first with YOU and opens the correct squad.');await context.close();
}finally{await browser.close()}
