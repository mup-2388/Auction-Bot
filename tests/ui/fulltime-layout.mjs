import { chromium as playwright } from 'playwright-core';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import fs from 'node:fs';
import assert from 'node:assert/strict';
// Use an installed Chromium: CHROMIUM_PATH=/path/to/chromium npm run test:layout
const root=path.resolve(path.dirname(fileURLToPath(import.meta.url)),'../..');
const html=fs.readFileSync(root+'/static/index.html','utf8').replace(/<script[^>]+><\/script>/g,'').replace(/<link rel="stylesheet"[^>]+>/,`<style>${fs.readFileSync(root+'/static/style.css','utf8')}</style>`);
let source=fs.readFileSync(root+'/static/app.js','utf8');source=source.slice(0,source.indexOf('(async()=>{try{[me,window.formations'));
const executablePath=process.env.CHROMIUM_PATH;
if(!executablePath) throw new Error('Set CHROMIUM_PATH to an installed Chromium executable');
const args=['--no-sandbox',...(process.env.CHROMIUM_EXTRA_ARGS||'').split(' ').filter(Boolean)];
for(const [width,height,mobile=false] of [[1440,900],[1024,768],[768,1024],[390,844],[320,568],[390,844,true],[320,568,true]])for(const role of ['manager','admin','both','spectator']){
 const browser=await playwright.launch({executablePath,args,headless:true,ignoreDefaultArgs:['--hide-scrollbars']});const p=await browser.newPage({viewport:{width,height},deviceScaleFactor:2,isMobile:mobile,hasTouch:mobile});await p.setContent(html);await p.addScriptTag({content:fs.readFileSync(root+'/static/rework.js','utf8')});await p.addScriptTag({content:source});
 await p.evaluate((role)=>{window.fetch=async()=>{throw Error('unexpected request')};page='match';me={user:role==='manager'||role==='both'?{id:'a',name:'Manager'}:null,is_admin:role==='admin'||role==='both'};state={version:1,managers:{a:{id:'a',name:'A',club:'Zulu',players:[]},b:{id:'b',name:'B',club:'Alpha',players:[]}},fixtures:[{id:'f'}],sold:[],unsold:[],queue:[],match:{id:'m',fixture_id:'f',home:'a',away:'b',status:'live',speed:1,score:[1,0],minute:89,events:[],stats:{a:{},b:{}},formations:{},lineups:{a:[],b:[]},bench:{a:[],b:[]},subs:{a:0,b:0},pending:{},world:{sequence:1,duration:60,frames:[{players:{a:Array.from({length:11},(_,i)=>[.15+i*.025,.3+i*.02]),b:Array.from({length:11},(_,i)=>[.6+i*.025,.3+i*.02])},ball:[.5,.5]}]}}};render();window.oldCanvas=document.querySelector('#pitch-canvas');window.oldStadium=document.querySelector('.stadium');window.oldFan=document.querySelector('.crowd-fans i')},role);
 await p.waitForTimeout(80);
 const rect=()=>p.evaluate(()=>{const b=document.querySelector('#pitch-canvas').getBoundingClientRect();return {x:b.x,y:b.y,w:b.width,h:b.height}});
 const before=await rect();const pixels=await p.evaluate(()=>document.querySelector('#pitch-canvas').toDataURL());
 await p.evaluate(async()=>{const next=structuredClone(state);next.version++;next.match.status='finished';next.match.minute=90;next.match.world.sequence++;await receive(next)});
 await p.waitForTimeout(80);const after=await rect();
 assert.equal(await p.evaluate(()=>document.querySelector('#pitch-canvas').toDataURL()),pixels,`${width}x${height} ${role} pitch pixels changed on finish`);
 assert.deepEqual(after,before,`${width}x${height} ${role} changed layout ${JSON.stringify({before,after})}`);
 const checks=await p.evaluate(()=>({same:document.querySelector('#pitch-canvas')===window.oldCanvas&&document.querySelector('.stadium')===window.oldStadium&&document.querySelector('.crowd-fans i')===window.oldFan,buttons:[...document.querySelectorAll('.match-controls button')].map(x=>x.disabled),report:document.querySelector('#fulltime-notice').classList.contains('visible')}));
 assert(checks.same);assert(checks.buttons.every(Boolean));assert(!checks.report);
 await p.evaluate(()=>showFullTime(state.match,true));const report=await rect();
 assert.deepEqual(report,after,`${width}x${height} ${role} layout changed on report`);
 console.log(`${width}x${height}${mobile?' mobile-emulated':''} ${role}: ${before.w.toFixed(1)}x${before.h.toFixed(1)} stable, buttons disabled`);await browser.close();
}
