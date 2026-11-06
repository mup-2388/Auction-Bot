// CHROMIUM_PATH=/path/to/chromium node tests/ui/keeper-and-playback.mjs
import {chromium} from 'playwright-core';
import {execFileSync} from 'node:child_process';
import fs from 'node:fs';import path from 'node:path';import {fileURLToPath} from 'node:url';import assert from 'node:assert/strict';
const root=path.resolve(path.dirname(fileURLToPath(import.meta.url)),'../..');
const forms=JSON.parse(execFileSync('python3',['-c','import json; from app.formations import FORMATIONS; print(json.dumps(FORMATIONS))'],{cwd:root,encoding:'utf8'}));
const html=fs.readFileSync(root+'/static/index.html','utf8').replace(/<script[^>]+><\/script>/g,'').replace(/<link rel="stylesheet"[^>]+>/,`<style>${fs.readFileSync(root+'/static/style.css','utf8')}</style>`);
let source=fs.readFileSync(root+'/static/app.js','utf8');source=source.slice(0,source.indexOf('(async()=>{try{[me,window.formations'));
const browser=await chromium.launch({executablePath:process.env.CHROMIUM_PATH,args:['--no-sandbox'],headless:true});
try{
 for(const width of [1440,390,320]){
  const p=await browser.newPage({viewport:{width,height:900}});
  await p.route(/\/assets\//,r=>{let file=root+'/static'+new URL(r.request().url()).pathname;if(!fs.existsSync(file))return r.abort();r.fulfill({status:200,contentType:file.endsWith('.svg')?'image/svg+xml':'image/png',body:fs.readFileSync(file)})});
  await p.setContent('<base href="http://local.test/">'+html);await p.addScriptTag({content:fs.readFileSync(root+'/static/rework.js','utf8')});await p.addScriptTag({content:source});
  await p.evaluate(async forms=>{
   window.formations=forms;state={version:1,managers:{a:{id:'a',club:'Home',players:[]},b:{id:'b',club:'Away',players:[]}},fixtures:[{id:'f'}],sold:[],unsold:[],queue:[],match:null};me={user:null,is_admin:false};
   const a=Array.from({length:11},(_,i)=>'a'+i),b=Array.from({length:11},(_,i)=>'b'+i);
   const attrs={GKAwareness:93,GKCatching:92,GKClearing:91,GKReflexes:90,GKReach:89,Speed:70};
   for(const id of [...a,...b,'sub'])cache.set(id,{id,name:'Player '+id,position:['a0','sub'].includes(id)?'GK':'CM',face:'/assets/silhouette.png',all_stats:attrs,stats:{pac:80,sho:80,pas:80,dri:80,def:80,phy:80}});
   let events=[{type:'shot',team:'b',player:'b1',set_piece:'penalty',outcome:'saved',minute:20},{type:'save',team:'a',player:'a0',penalty_save:true,minute:20},{type:'save',team:'a',player:'a0',minute:30},{type:'shot',team:'b',player:'b2',set_piece:'penalty',outcome:'out',minute:60},{type:'save',team:'a',player:'sub',penalty_save:true,minute:80}];
   await showFullTime({id:'m',fixture_id:'f',home:'a',away:'b',score:[0,0],formations:{a:'4-3-3',b:'4-3-3'},starting_lineups:{a,b},starting_bench:{a:['sub'],b:[]},events,ratings:{a:[{player:'a0',rating:8,events:{saves:2,penalties_saved:1}},{player:'sub',starter:false,rating:7,events:{saves:1,penalties_saved:1}}],b:[]},stats:{a:{},b:{}},performance_model:2},true);
  },forms);
  const starter=p.locator('.report-pitch-player[data-post-player="a0"]'),sub=p.locator('.report-roster-player[data-post-player="sub"]');
  assert.equal(await starter.locator('.penalty_save').count(),1);assert.equal(await sub.locator('.penalty_save').count(),1);
  assert.equal(await p.locator('.report-pitch-player[data-post-player="b1"] .missed_penalty').count(),1);
  assert.match(await starter.getAttribute('aria-label'),/Penalty saved 20′/);
  await starter.locator('.report-save-glove').evaluate(el=>new Promise((resolve,reject)=>{if(el.complete)return el.naturalWidth?resolve():reject(Error('SVG missing'));el.onload=resolve;el.onerror=reject}));
  const geo=await starter.evaluate(el=>{const r=s=>{let x=el.querySelector(s).getBoundingClientRect();return {l:x.left,r:x.right,t:x.top,b:x.bottom}};return {face:r('.report-pitch-avatar'),save:r('.report-face-events.saves'),rating:r('.post-rating')}});
  const overlap=(a,b)=>Math.min(a.r,b.r)>Math.max(a.l,b.l)&&Math.min(a.b,b.b)>Math.max(a.t,b.t);
  assert(geo.save.l<(geo.face.l+geo.face.r)/2&&geo.save.t<(geo.face.t+geo.face.b)/2);assert(!overlap(geo.save,geo.rating));
  if(process.env.KEEPER_SCREENSHOTS)await p.screenshot({path:`${process.env.KEEPER_SCREENSHOTS}/keeper-${width}.png`});
  await starter.click();const stats=await p.locator('.report-player-details').textContent();assert.match(stats,/Saves/);assert.match(stats,/Penalties saved/);assert(!stats.includes('Shots on target'));
  const radar=await p.evaluate(()=>radar(cache.get('a0')));assert.match(radar,/AWA 93, CAT 92, CLR 91, REF 90, REA 89, SPD 70/);assert(!radar.includes('DIV'));
  const missing=await p.evaluate(()=>radar({position:'GK',all_stats:{Speed:70}}));assert.match(missing,/unavailable/);
  const history=await p.evaluate(()=>{
   detailId='a0';profileHistoryStatus='ready';profileSelectedMatch='f';profileHistory=[{fixture_id:'f',team:'a',home:'a',away:'b',score:[0,0],performance_model:2,rating:{rating:8,events:{saves:2,completed_passes:7}},appearance:{started:true,minutes:90}}];
   return profileMatchHistory();
  });
  assert.match(history,/Saves/);assert.match(history,/Passes completed/);assert(!history.includes('Shots on target'));
  const legacy=await p.evaluate(()=>reportPlayerEvents({engine_version:'spatial-13',events:[{type:'shot',team:'b',player:'b1',set_piece:'penalty',outcome:'saved',minute:20},{type:'save',team:'a',player:'a0',minute:20}],ratings:{}},'a','a0'));
  assert.equal(legacy.filter(e=>e.kind==='penalty_save').length,1);
  const unproven=await p.evaluate(()=>reportPlayerEvents({engine_version:'spatial-13',events:[{type:'shot',team:'b',player:'b1',set_piece:'penalty',outcome:'out',minute:20},{type:'save',team:'a',player:'a0',minute:20}],ratings:{}},'a','a0'));
  assert.equal(unproven.filter(e=>e.kind==='penalty_save').length,0);

  console.log(`${width}px: keeper badges, stats and radar verified`);await p.close();
 }
 // Drive requestAnimationFrame manually to test timestamp and packet transitions.
 const p=await browser.newPage({viewport:{width:800,height:600}});await p.setContent('<base href="http://local.test/">'+html);
 await p.addScriptTag({content:fs.readFileSync(root+'/static/rework.js','utf8')});await p.addScriptTag({content:source});
 const output=await p.evaluate(()=>{
  let cb;window.requestAnimationFrame=f=>{cb=f};document.querySelector('#app').innerHTML='<canvas id="pitch-canvas" style="width:600px;height:400px"></canvas>';
  let arcs=[];const ctx=document.querySelector('canvas#pitch-canvas').getContext('2d'),orig=ctx.arc.bind(ctx);ctx.arc=(...args)=>{arcs.push(args);orig(...args)};
  const frame=(x,at,h=0)=>({players:{a:[],b:[]},ball:[x,.5],at,lob_height:h});
  page='match';state={match:{id:'m',home:'a',away:'b',status:'live',speed:1,formations:{},events:[],world:{sequence:1,duration:1,frames:[frame(.1,0),frame(.18,.2,2),frame(.5,1,4)]}}};
  startPitch();function run(t){arcs=[];let f=cb;f(t);return arcs.at(-1)}
  let start=run(1000),a=run(1620);state.match.world={sequence:2,duration:1,frames:[frame(.5,0,4),frame(.9,1,0)]};let queued=run(1720),transition=run(2120),end=run(2620);return {start,a,queued,transition,end};
 });
 assert(Math.abs((output.queued[0]-output.a[0])-(output.a[0]-output.start[0])*.2)<.5,'new packet did not skip current motion');
 assert(output.start[2]===4 && output.a[2]>4 && output.a[2]<4.8 && output.transition[2]===4.8 && output.end[2]<4.8);
 assert(output.end[0]>output.transition[0]);console.log('timestamped playback: no early packet cut and lob scale follows height');await p.close();
}finally{await browser.close()}
