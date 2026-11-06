// CHROMIUM_PATH=/path/to/chromium npm run test:lineups --prefix tests/ui
import {chromium} from 'playwright-core';
import {execFileSync} from 'node:child_process';
import fs from 'node:fs';
import path from 'node:path';
import {fileURLToPath} from 'node:url';
import assert from 'node:assert/strict';
const root=path.resolve(path.dirname(fileURLToPath(import.meta.url)),'../..');
const setup=JSON.parse(execFileSync('python3',['-c','import json; from app.formations import FORMATIONS; from app.tactics import config; print(json.dumps([FORMATIONS,config()]))'],{cwd:root,encoding:'utf8'}));
const html=fs.readFileSync(root+'/static/index.html','utf8').replace(/<script[^>]+><\/script>/g,'').replace(/<link rel="stylesheet"[^>]+>/,`<style>${fs.readFileSync(root+'/static/style.css','utf8')}</style>`);
let source=fs.readFileSync(root+'/static/app.js','utf8');source=source.slice(0,source.indexOf('(async()=>{try{[me,window.formations'));
if(!process.env.CHROMIUM_PATH)throw Error('Set CHROMIUM_PATH to an installed Chromium executable');
const browser=await chromium.launch({executablePath:process.env.CHROMIUM_PATH,args:['--no-sandbox'],headless:true});
for(const width of [1440,1024,768,761,760,700,480,414,401,400,390,320]){
 const p=await browser.newPage({viewport:{width,height:900}});await p.setContent(html);await p.addScriptTag({content:fs.readFileSync(root+'/static/rework.js','utf8')});await p.addScriptTag({content:source});
 const issues=await p.evaluate(([forms,tactics])=>{
  window.formations=forms;window.tacticsConfig=tactics;
  const ids=Array.from({length:16},(_,i)=>`p${i}`);for(const id of ids)cache.set(id,{id,name:`Example Player ${id}`,position:'CM',ovr:80});
  const manager={id:'a',name:'Manager',club:'Arsenal',players:ids,lineup:ids.slice(0,11),formation:'4-3-3',tactics:{},budget:1000};
  state={version:1,managers:{a:manager,b:{id:'b',club:'Chelsea',players:[]}},fixtures:[],sold:[],unsold:[],queue:[],match:null};me={user:{id:'a'},is_admin:false};viewSquadId='a';
  const failures=[];
  const check=(view,formation)=>{
   const pitch=document.querySelector(view==='match'?'#match-editor .formation-pitch':'main .formation-pitch'), nodes=[...pitch.querySelectorAll('.formation-node')],box=pitch.getBoundingClientRect();
   const rects=nodes.map(el=>(el.querySelector('.formation-face')||el.querySelector('.formation-empty')).getBoundingClientRect()); const buttons=nodes.map(el=>el.querySelector('button').getBoundingClientRect());
   if(nodes.length!==11)failures.push([view,formation,'count',nodes.length]);
   for(let i=0;i<rects.length;i++){
    const r=rects[i],expected=view==='match'?48:innerWidth<=400?50:innerWidth<=430?55:60;if(Math.abs(r.width-expected)>.5)failures.push([view,formation,'incorrect face size',r.width,expected]);if(r.left<box.left-1||r.right>box.right+1||r.top<box.top-1||r.bottom>box.bottom+1)failures.push([view,formation,'clipped',i,Math.round(r.left-box.left),Math.round(r.right-box.right),Math.round(r.top-box.top),Math.round(r.bottom-box.bottom)]);
    for(let j=i+1;j<rects.length;j++){const o=rects[j];if(Math.min(r.right,o.right)-Math.max(r.left,o.left)>1&&Math.min(r.bottom,o.bottom)-Math.max(r.top,o.top)>1)failures.push([view,formation,'faces overlap',i,j]);const a=buttons[i],b=buttons[j];if(Math.min(a.right,b.right)-Math.max(a.left,b.left)>1&&Math.min(a.bottom,b.bottom)-Math.max(a.top,b.top)>1)failures.push([view,formation,'buttons overlap',i,j]);}
   }
  };
  for(const f of Object.keys(forms)){
   manager.formation=f;squadDraft=null;page='squad';document.querySelector('main').innerHTML=renderSquad();check('squad',f);
   squadDraft.slots=Array(11).fill(null);document.querySelector('main').innerHTML=renderSquad();check('empty',f);squadDraft=null;
   page='club';document.querySelector('main').innerHTML=clubView();check('club',f);
   state.match={id:'m',home:'a',away:'b',status:'live',formations:{a:f},lineups:{a:ids.slice(0,11)},bench:{a:ids.slice(11)},subs:{a:0},pending:{}};
   matchDraft={matchId:'m',uid:'a',formation:f,expected:ids.slice(0,11),slots:ids.slice(0,11),bench:ids.slice(11)};drawMatchEditor();check('match',f);closeMatchEditor();state.match=null;
  }
  return failures;
 },setup);
 assert.deepEqual(issues,[],`${width}px lineups: ${JSON.stringify(issues)}`);
 await p.evaluate(()=>{state.match=null;state.managers.a.formation='4-3-3';squadDraft=null;page='squad';render()});
 await p.locator('[data-lineup-slot="1"]').click();assert.equal(await p.locator('[data-lineup-slot="1"]').getAttribute('aria-pressed'),'true');
 await p.locator('[data-lineup-slot="2"]').click();assert.equal(await p.evaluate(()=>squadDraft.slots[1]),'p2');assert.equal(await p.evaluate(()=>squadDraft.slots[2]),'p1');
 if(width===390)await p.screenshot({path:'/home/user/lineup-sizing-mobile.png',fullPage:true});
 console.log(`${width}px: all 14 formations fit in squad, club and match editor; swap works`);await p.close();
}
await browser.close();
