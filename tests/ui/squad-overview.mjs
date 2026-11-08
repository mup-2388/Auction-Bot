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
 await p.locator('[data-lineup-slot="1"]').click();await p.locator('[data-lineup-bench="1"]').click();
 await p.evaluate(()=>{window.failSave=true;document.querySelector('#lineup-form').requestSubmit()});await p.waitForFunction(()=>!lineupSaving);assert.equal(await p.evaluate(()=>page),'squad');assert.equal(await p.evaluate(()=>squadDraft.slots[1]),'p12');assert.match(await p.locator('#toast').innerText(),/Save denied/);
 await p.evaluate(()=>{window.failSave=false;document.querySelector('#lineup-form').requestSubmit();document.querySelector('#lineup-form').requestSubmit()});await p.waitForFunction(()=>page==='club');
 assert.equal(await p.evaluate(()=>window.saveCalls),2,'one failed and one successful request, no duplicate');assert.equal(await p.locator('#lineup-form').count(),0);assert.equal(await p.evaluate(()=>state.managers.a.lineup[1]),'p12');assert.equal(await p.locator('.club-pitch [data-player="p12"]').count(),1);assert.equal(await p.locator('.club-sub[data-player="p1"]').count(),1);
 console.log(`${width}x${height}: club XI, portrait bench, profile return and save flow passed`);await p.close();
}
await browser.close();
