// CHROMIUM_PATH=/path/to/chromium node tests/ui/squad-overview.mjs
import {chromium} from 'playwright-core';
import {execFileSync} from 'node:child_process';
import fs from 'node:fs';import path from 'node:path';import {fileURLToPath} from 'node:url';import assert from 'node:assert/strict';
const root=path.resolve(path.dirname(fileURLToPath(import.meta.url)),'../..');
const setup=JSON.parse(execFileSync('python3',['-c','import json; from app.formations import FORMATIONS; from app.tactics import config; print(json.dumps([FORMATIONS,config()]))'],{cwd:root,encoding:'utf8'}));
const html=fs.readFileSync(root+'/static/index.html','utf8').replace('<head>','<head><base href="http://ui-test.local/">').replace(/<script[^>]+><\/script>/g,'').replace(/<link rel="stylesheet"[^>]+>/,`<style>${fs.readFileSync(root+'/static/style.css','utf8')}</style>`);
let source=fs.readFileSync(root+'/static/app.js','utf8');source=source.slice(0,source.indexOf('(async()=>{try{[me,window.formations'));
const browser=await chromium.launch({executablePath:process.env.CHROMIUM_PATH,args:['--no-sandbox'],headless:true});
for(const [width,height] of [[1440,900],[1366,768],[390,844],[390,667],[320,568]]){
 const p=await browser.newPage({viewport:{width,height},deviceScaleFactor:1});
 await p.route('http://ui-test.local/assets/**',route=>{const asset=new URL(route.request().url()).pathname.replace('/assets/','/static/assets/');route.fulfill({path:root+asset}).catch(()=>route.abort())});
 await p.setContent(html);await p.addScriptTag({content:fs.readFileSync(root+'/static/rework.js','utf8')});await p.addScriptTag({content:source});
 await p.evaluate(([forms,tactics])=>{
  window.formations=forms;window.tacticsConfig=tactics;
  const ids=Array.from({length:16},(_,i)=>`p${i}`);for(const [i,id] of ids.entries())cache.set(id,{id,name:`Player ${i}`,position:i===0||i===11?'GK':'CM',ovr:80,all_stats:{},position_ratings:{},skills:[]});
  const manager={id:'a',name:'Manager',club:'Arsenal',players:ids,lineup:ids.slice(0,11),formation:'4-3-3',tactics:{},budget:1000};
  state={version:1,managers:{a:manager},fixtures:[],sold:[],unsold:[],queue:[],match:null,format:'league'};me={user:{id:'a',name:'Manager'},is_admin:false};viewSquadId='a';page='club';render();
  window.savedState=structuredClone(state);window.saveCalls=0;window.failSave=false;
  window.fetch=async (url,opts={})=>{
   if(url==='/api/action/lineup'){
    window.saveCalls++;await new Promise(r=>setTimeout(r,50));
    if(window.failSave)return {ok:false,json:async()=>({error:'Save denied'})};
    const data=JSON.parse(opts.body);Object.assign(window.savedState.managers.a,{lineup:data.lineup,formation:data.formation,tactics:data.tactics});window.savedState.version++;
    return {ok:true,json:async()=>({ok:true})};
   }
   if(url==='/api/state')return {ok:true,json:async()=>structuredClone(window.savedState)};
   if(String(url).endsWith('/matches'))return {ok:true,json:async()=>([])};
   if(String(url).startsWith('/api/players/'))return {ok:true,json:async()=>cache.get(String(url).split('/').pop())};
   return {ok:true,json:async()=>([])};
  };
 },setup);
 // Signed-in squad is first without changing the original order for spectators.
 const order=await p.evaluate(()=>{
  const ownManager=state.managers.a,other=id=>({id,name:'Manager '+id,club:id,players:[],lineup:[],formation:'4-3-3',tactics:{},budget:1000});
  state.managers={b:other('b'),c:other('c'),a:ownManager};page='teams';render();
  const ownOrder=[...document.querySelectorAll('[data-view-squad]')].map(x=>x.dataset.viewSquad),you=document.querySelector('[data-view-squad] i')?.textContent;
  const storedOrder=Object.keys(state.managers);me.user=null;render();const guest=[...document.querySelectorAll('[data-view-squad]')].map(x=>x.dataset.viewSquad);
  me.user={id:'z',name:'Unregistered'};render();const unregistered=[...document.querySelectorAll('[data-view-squad]')].map(x=>x.dataset.viewSquad);
  me.user={id:'a',name:'Manager'};state.managers={a:ownManager};page='club';render();
  return {ownOrder,you,storedOrder,guest,unregistered};
 });
 assert.deepEqual(order.ownOrder,['a','b','c']);assert.equal(order.you,'YOU');assert.deepEqual(order.storedOrder,['b','c','a']);assert.deepEqual(order.guest,['b','c','a']);assert.deepEqual(order.unregistered,['b','c','a']);
 assert.equal(await p.locator('.club-sub').count(),5);assert.equal(await p.locator('.club-sub-face img').count(),5);assert.equal(await p.locator('.club-sub-position').first().innerText(),'GK');
 const metrics=await p.evaluate(()=>{
  const failures=[];
  for(const f of Object.keys(window.formations)){
   state.managers.a.formation=f;render();const pitch=document.querySelector('.club-pitch .formation-pitch').getBoundingClientRect(),nodes=[...document.querySelectorAll('.club-pitch .formation-node')];
   const rects=nodes.map(x=>x.querySelector('button').getBoundingClientRect());
   for(let i=0;i<rects.length;i++){
    const a=rects[i];if(a.left<pitch.left-1||a.right>pitch.right+1||a.top<pitch.top-1||a.bottom>pitch.bottom+1)failures.push(`${f}: clipped ${i}`);
    for(let j=i+1;j<rects.length;j++){const b=rects[j];if(Math.min(a.right,b.right)-Math.max(a.left,b.left)>1&&Math.min(a.bottom,b.bottom)-Math.max(a.top,b.top)>1)failures.push(`${f}: overlap ${i}/${j}`)}
   }
  }
  state.managers.a.formation='4-3-3';render();const pitch=document.querySelector('.club-pitch .formation-pitch').getBoundingClientRect();const nav=document.querySelector('.mobile-nav').getBoundingClientRect();
  return {failures,top:pitch.top,bottom:pitch.bottom,navTop:nav.height?nav.top:innerHeight,screen:innerHeight};
 });
 assert.deepEqual(metrics.failures,[],`${width}x${height}: ${metrics.failures.join(', ')}`);
 if(height>=667)assert(metrics.bottom<=metrics.navTop+1,`${width}x${height}: XI bottom ${metrics.bottom}, visible area ends ${metrics.navTop}`);
 if(width===390&&height===844){fs.mkdirSync(root+'/.cache/screenshots',{recursive:true});await p.screenshot({path:root+'/.cache/screenshots/squad-overview-mobile.png',fullPage:true});}
 if(width===1440)await p.screenshot({path:root+'/.cache/screenshots/squad-overview-desktop.png',fullPage:true});
 await p.locator('.club-sub').first().click();await p.locator('[data-profile-back]').waitFor();assert.match(await p.locator('[data-profile-back]').innerText(),/SQUAD/);await p.locator('[data-profile-back]').click();assert.equal(await p.locator('.club-sub').count(),5);
 await p.locator('.club-squad [data-page="squad"]').click();await p.locator('#lineup-form').waitFor();
 const editorMetrics=await p.evaluate(()=>{
  const failures=[];
  for(const f of Object.keys(window.formations))for(const empty of [false,true]){
   squadDraft.formation=f;squadDraft.slots=empty?Array(11).fill(null):state.managers.a.lineup.slice();render();
   const pitch=document.querySelector('.my-squad-editor .formation-pitch').getBoundingClientRect();
   const nodes=[...document.querySelectorAll('.my-squad-editor .formation-node button')];if(nodes.length!==11)failures.push(`${f}: count ${nodes.length}`);
   const rects=nodes.map(x=>x.getBoundingClientRect());for(let i=0;i<rects.length;i++){
    const a=rects[i];if(a.left<pitch.left-1||a.right>pitch.right+1||a.top<pitch.top-1||a.bottom>pitch.bottom+1)failures.push(`${f} empty=${empty}: clipped ${i}`);
    for(let j=i+1;j<rects.length;j++){const b=rects[j];if(Math.min(a.right,b.right)-Math.max(a.left,b.left)>1&&Math.min(a.bottom,b.bottom)-Math.max(a.top,b.top)>1)failures.push(`${f} empty=${empty}: overlap ${i}/${j}`)}
   }
  }
  squadDraft.formation='4-3-3';squadDraft.slots=state.managers.a.lineup.slice();render();
  const pitch=document.querySelector('.my-squad-editor .formation-pitch').getBoundingClientRect(),nav=document.querySelector('.mobile-nav').getBoundingClientRect();
  return {failures,bottom:pitch.bottom,navTop:nav.height?nav.top:innerHeight};
 });
 assert.deepEqual(editorMetrics.failures,[],`${width}x${height}: ${editorMetrics.failures.join(', ')}`);
 if(height>=667)assert(editorMetrics.bottom<=editorMetrics.navTop+1,`${width}x${height}: editor XI bottom ${editorMetrics.bottom}, visible area ends ${editorMetrics.navTop}`);
 if(width===390&&height===844)await p.screenshot({path:root+'/.cache/screenshots/my-squad-mobile.png',fullPage:true});
 if(width===1440)await p.screenshot({path:root+'/.cache/screenshots/my-squad-desktop.png',fullPage:true});
 await p.locator('#formation-select').selectOption('4-1-2-1-2');assert.equal(await p.evaluate(()=>squadDraft.formation),'4-1-2-1-2');
 await p.locator('#formation-select').selectOption('4-3-3');
 await p.locator('[data-lineup-slot="0"]').click();await p.locator('[data-lineup-bench="1"]').click();
 assert.equal(await p.evaluate(()=>squadDraft.slots[0]),'p0');assert.match(await p.locator('#toast').innerText(),/goalkeeper/);
 await p.locator('[data-lineup-slot="0"]').click();
 if(width===1440){
  await p.locator('[data-lineup-slot="1"]').dragTo(p.locator('[data-lineup-slot="2"]'));
  assert.deepEqual(await p.evaluate(()=>squadDraft.slots.slice(1,3)),['p2','p1']);
  await p.locator('[data-lineup-slot="1"]').click();await p.locator('[data-lineup-slot="2"]').click();
 }
 await p.locator('[data-lineup-slot="1"]').click();await p.locator('[data-lineup-bench="1"]').click();
 await p.evaluate(()=>{window.failSave=true;document.querySelector('#lineup-form').requestSubmit()});await p.waitForFunction(()=>!lineupSaving);assert.equal(await p.evaluate(()=>page),'squad');assert.equal(await p.evaluate(()=>squadDraft.slots[1]),'p12');assert.match(await p.locator('#toast').innerText(),/Save denied/);
 await p.evaluate(()=>{window.failSave=false;document.querySelector('#lineup-form').requestSubmit();document.querySelector('#lineup-form').requestSubmit()});await p.waitForFunction(()=>page==='club');
 assert.equal(await p.evaluate(()=>window.saveCalls),2,'one failed and one successful request, no duplicate');assert.equal(await p.locator('#lineup-form').count(),0);assert.equal(await p.evaluate(()=>state.managers.a.lineup[1]),'p12');assert.equal(await p.locator('.club-pitch [data-player="p12"]').count(),1);assert.equal(await p.locator('.club-sub[data-player="p1"]').count(),1);
 console.log(`${width}x${height}: club and editor XIs, squad ordering, profile return and save flow passed`);await p.close();
}
await browser.close();
