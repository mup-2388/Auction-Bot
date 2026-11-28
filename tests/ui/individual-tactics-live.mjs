// Destructive to target: only use with a fresh disposable 32-team demo database.
import {chromium} from 'playwright-core';import assert from 'node:assert/strict';
const baseURL=process.env.BASE_URL||'http://127.0.0.1:8001';
const browser=await chromium.launch({executablePath:process.env.CHROMIUM_PATH,args:['--no-sandbox']});
const context=await browser.newContext({viewport:{width:390,height:844}});const p=await context.newPage(),errors=[];p.on('pageerror',e=>errors.push(e.message));
try{
 assert((await context.request.post(baseURL+'/auth/demo/1')).ok());await p.goto(new URL('/?legacy=1',baseURL).href,{waitUntil:'domcontentloaded'});await p.waitForFunction(()=>state?.managers?.['1']&&ws?.readyState===WebSocket.OPEN);
 await p.evaluate(()=>document.querySelector('button[data-page="squad"]').click());await p.locator('#lineup-form').waitFor();
 const lineup=await p.evaluate(()=>squadDraft.slots.slice());
 for(const [slot,instruction,ids] of [['adv_attack_1','anchoring',[lineup[2]]],['adv_attack_2','centering_targets',[lineup[8],lineup[9]]],['adv_defence_1','counter_target',[lineup[10]]]]){
  await p.locator(`[name="${slot}"]`).selectOption(instruction);
  for(const id of ids)await p.locator(`#tactic-picker [data-tactic-player="${id}"]`).click();
  await p.locator('[data-tactic-confirm]').click();
 }
 await p.locator('#lineup-form [type="submit"]').click();await p.waitForFunction(()=>page==='club'&&!lineupSaving);
 const data=await (await context.request.get(baseURL+'/api/state')).json();const assignments=data.managers['1'].tactics.player_assignments;
 assert.deepEqual(assignments,{adv_attack_1:[lineup[2]],adv_attack_2:[lineup[8],lineup[9]],adv_defence_1:[lineup[10]]});
 const me=await (await context.request.get(baseURL+'/api/me')).json(),fixture=data.fixtures.find(x=>x.home==='1'&&x.round===1);
 const res=await context.request.post(baseURL+'/api/action/quick_sim',{data:{fixture_id:fixture.id},headers:{'x-csrf-token':me.csrf}});assert(res.ok(),await res.text());
 await p.waitForFunction(id=>state.match?.fixture_id===id&&state.match?.status==='finished',fixture.id,{timeout:120000});
 const report=await (await context.request.get(`${baseURL}/api/matches/${fixture.id}`)).json();
 assert.equal(report.engine_version,'spatial-17');assert.deepEqual(report.tactics['1'].player_assignments,assignments);assert.equal(report.status,'finished');assert.deepEqual(errors,[]);
 console.log('Actual popup selections persisted, survived Quick Sim, and appear in the completed spatial-17 match.');
}finally{await context.close();await browser.close()}
