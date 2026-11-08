// CHROMIUM_PATH=/path/to/chromium node tests/ui/individual-tactics.mjs
import {chromium} from 'playwright-core';import {execFileSync} from 'node:child_process';import fs from 'node:fs';import path from 'node:path';import {fileURLToPath} from 'node:url';import assert from 'node:assert/strict';
const root=path.resolve(path.dirname(fileURLToPath(import.meta.url)),'../..');
const setup=JSON.parse(execFileSync('python3',['-c','import json; from app.formations import FORMATIONS; from app.tactics import config; print(json.dumps([FORMATIONS,config()]))'],{cwd:root,encoding:'utf8'}));
const html=fs.readFileSync(root+'/static/index.html','utf8').replace('<head>','<head><base href="http://ui-test.local/">').replace(/<script[^>]+><\/script>/g,'').replace(/<link rel="stylesheet"[^>]+>/,`<style>${fs.readFileSync(root+'/static/style.css','utf8')}</style>`);
let source=fs.readFileSync(root+'/static/app.js','utf8');source=source.slice(0,source.indexOf('(async()=>{try{[me,window.formations'));
const browser=await chromium.launch({executablePath:process.env.CHROMIUM_PATH,args:['--no-sandbox']});
for(const [width,height] of [[1440,900],[390,844],[320,568]]){
 const p=await browser.newPage({viewport:{width,height}});
 await p.route('http://ui-test.local/assets/**',route=>{const asset=new URL(route.request().url()).pathname.replace('/assets/','/static/assets/');route.fulfill({path:root+asset}).catch(()=>route.abort())});
 await p.setContent(html);await p.addScriptTag({content:fs.readFileSync(root+'/static/rework.js','utf8')});await p.addScriptTag({content:source});
 await p.evaluate(([forms,tactics])=>{
  window.formations=forms;window.tacticsConfig=tactics;
  const ids=Array.from({length:16},(_,i)=>`p${i}`);for(const [i,id] of ids.entries())cache.set(id,{id,name:`Player ${i}`,position:i===0||i===11?'GK':'CM',ovr:80});
  const manager={id:'a',name:'Manager',club:'Arsenal',players:ids,lineup:ids.slice(0,11),formation:'4-3-3',tactics:{},budget:1000};
  state={version:1,managers:{a:manager},fixtures:[],sold:[],unsold:[],queue:[],match:null};me={user:{id:'a',name:'Manager'},is_admin:false};page='squad';render();
  window.savedState=structuredClone(state);window.savedPayload=null;
  window.fetch=async (url,opts={})=>{
   if(url==='/api/action/lineup'){window.savedPayload=JSON.parse(opts.body);Object.assign(window.savedState.managers.a,{lineup:window.savedPayload.lineup,formation:window.savedPayload.formation,tactics:window.savedPayload.tactics});window.savedState.version++;return {ok:true,json:async()=>({ok:true})};}
   if(url==='/api/state')return {ok:true,json:async()=>structuredClone(window.savedState)};
   return {ok:true,json:async()=>([])};
  };
 },setup);
 const attack1=p.locator('[name="adv_attack_1"]');await attack1.selectOption('anchoring');await p.locator('#tactic-picker [role="dialog"]').waitFor();
 assert.equal(await p.locator('#tactic-picker [data-tactic-player="p0"]').isDisabled(),true);assert.equal(await p.locator('[data-tactic-confirm]').isDisabled(),true);
 assert.equal(await p.locator('#tactic-picker .formation-node').count(),11);
 const layout=await p.evaluate(()=>{const pitch=document.querySelector('.tactic-picker-pitch').getBoundingClientRect(),buttons=[...document.querySelectorAll('#tactic-picker .formation-node button')].map(x=>x.getBoundingClientRect());return buttons.every((a,i)=>a.left>=pitch.left-1&&a.right<=pitch.right+1&&a.top>=pitch.top-1&&a.bottom<=pitch.bottom+1&&buttons.every((b,j)=>i===j||Math.min(a.right,b.right)-Math.max(a.left,b.left)<=1||Math.min(a.bottom,b.bottom)-Math.max(a.top,b.top)<=1))});assert(layout,`${width}: picker players must not overlap or clip`);
 if(width===390||width===1440){fs.mkdirSync(root+'/.cache/screenshots',{recursive:true});await p.screenshot({path:root+`/.cache/screenshots/tactic-picker-${width===390?'mobile':'desktop'}.png`});}
 await p.keyboard.press('Escape');assert.equal(await attack1.inputValue(),'off');assert.equal(await p.locator('#tactic-picker').count(),0);
 await attack1.selectOption('anchoring');await p.locator('#tactic-picker [data-tactic-player="p2"]').click();assert.equal(await p.locator('[data-tactic-confirm]').isEnabled(),true);await p.locator('[data-tactic-confirm]').click();
 assert.equal(await p.locator('[name="adv_attack_1"]').inputValue(),'anchoring');assert.deepEqual(await p.evaluate(()=>squadDraft.tactics.player_assignments.adv_attack_1),['p2']);
 await p.locator('[name="adv_attack_2"]').selectOption('centering_targets');
 for(const id of ['p8','p9','p10'])await p.locator(`#tactic-picker [data-tactic-player="${id}"]`).click();
 assert.equal(await p.locator('#tactic-picker [data-tactic-player="p7"]').isDisabled(),true);await p.locator('[data-tactic-confirm]').click();
 await p.locator('[name="adv_defence_1"]').selectOption('counter_target');await p.locator('#tactic-picker [data-tactic-player="p10"]').click();await p.locator('[data-tactic-confirm]').click();
 await p.locator('[data-assign-tactic="adv_attack_2"]').click();assert.equal(await p.locator('#tactic-picker [data-tactic-player="p8"]').getAttribute('aria-pressed'),'true');await p.locator('#tactic-picker [data-tactic-cancel]').last().click();
 // Removing an assigned starter requires a fresh explicit selection; no silent transfer.
 await p.locator('[data-lineup-slot="2"]').click();await p.locator('[data-lineup-bench="1"]').click();
 await p.locator('#lineup-form [type="submit"]').click();await p.locator('#tactic-picker').waitFor();assert.equal(await p.locator('[data-tactic-confirm]').isDisabled(),true);
 await p.locator('#tactic-picker [data-tactic-player="p12"]').click();await p.locator('[data-tactic-confirm]').click();
 await p.locator('#lineup-form [type="submit"]').click();await p.waitForFunction(()=>page==='club');
 assert.deepEqual(await p.evaluate(()=>window.savedPayload.tactics.player_assignments),{adv_attack_1:['p12'],adv_attack_2:['p8','p9','p10'],adv_defence_1:['p10']});
 assert.equal(await p.evaluate(()=>window.savedPayload.lineup[2]),'p12');
 // Reopen saved tactics, then edit and discard: the live state must not be mutated by the draft.
 await p.evaluate(()=>document.querySelector('button[data-page="squad"]').click());await p.locator('#lineup-form').waitFor();
 await p.locator('[data-assign-tactic="adv_attack_1"]').click();assert.equal(await p.locator('#tactic-picker [data-tactic-player="p12"]').getAttribute('aria-pressed'),'true');
 await p.locator('#tactic-picker [data-tactic-player="p3"]').click();await p.locator('[data-tactic-confirm]').click();
 assert.deepEqual(await p.evaluate(()=>state.managers.a.tactics.player_assignments.adv_attack_1),['p12']);
 console.log(`${width}x${height}: picker, cancellation, assignment limits, stale lineup, save and return passed`);await p.close();
}
await browser.close();
