// Optional browser check: CHROMIUM_PATH=/path/to/chromium npm run test:extras
import { chromium } from 'playwright-core';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import assert from 'node:assert/strict';
const root=path.resolve(path.dirname(fileURLToPath(import.meta.url)),'../..');
const executablePath=process.env.CHROMIUM_PATH;
if(!executablePath)throw Error('Set CHROMIUM_PATH to an installed Chromium executable');
const args=['--no-sandbox',...(process.env.CHROMIUM_EXTRA_ARGS||'').split(' ').filter(Boolean)];
const html=fs.readFileSync(root+'/static/index.html','utf8').replace(/<script[^>]+><\/script>/g,'').replace(/<link rel="stylesheet"[^>]+>/,`<style>${fs.readFileSync(root+'/static/style.css','utf8')}</style>`);
let source=fs.readFileSync(root+'/static/app.js','utf8');source=source.slice(0,source.indexOf('(async()=>{try{[me,window.formations'));
for(const [width,height,mobile] of [[1440,900,false],[390,844,true],[320,568,true]]){
 const browser=await chromium.launch({executablePath,args,headless:true});
 const p=await browser.newPage({viewport:{width,height},isMobile:mobile,hasTouch:mobile,deviceScaleFactor:2});
 await p.setContent(html);await p.addScriptTag({content:fs.readFileSync(root+'/static/rework.js','utf8')});await p.addScriptTag({content:source});
 await p.evaluate(()=>{
  const profile={id:'p1',name:'Scorer',position:'CF',ovr:90,all_stats:{Finishing:90},position_ratings:{CF:2},skills:[]};
  const row={player:'p1',starter:true,rating:7.4,events:{starter:true,goals:1,penalty_goals:1,shots:2,shots_on_target:1,xg:.76,passes:3,completed_passes:2}};
  const match={id:'m',fixture_id:'f',home:'a',away:'b',status:'live',speed:1,score:[1,0],minute:12,events:[{id:1,type:'goal',team:'a',player:'p1',set_piece:'penalty',minute:12}],stats:{a:{offsides:2},b:{offsides:1}},formations:{},lineups:{a:[],b:[]},bench:{a:['x','y'],b:['z']},subs:{a:0,b:0},pending:{},performance_model:2,ratings:{a:[row],b:[]},world:{sequence:1,duration:1,frames:[{players:{a:[],b:[]},ball:[.5,.5]}]}};
  state={version:1,managers:{a:{id:'a',name:'Manager A',club:'Zulu',players:[]},b:{id:'b',name:'Manager B',club:'Alpha',players:[]}},fixtures:[{id:'f',round:1,stage:'League',status:'finished',home:'a',away:'b',home_goals:1,away_goals:0}],sold:[],unsold:[],queue:[],match};me={user:{id:'a',name:'Manager A'},is_admin:false};page='match';cache.set('p1',profile);
  window.fetch=async url=>({ok:true,json:async()=>url.endsWith('/matches')?[{fixture_id:'f',home:'a',away:'b',team:'a',score:[1,0],rating:row,performance_model:2}]:profile});render();
 });
 await p.evaluate(()=>{me.is_admin=true;render()});
 assert.equal((await p.locator('[data-quick-sim-match]').textContent()).trim(),'JUMP TO END');
 await p.locator('.jump-menu summary').click();assert(await p.locator('[data-quick-target="goal"]').isVisible());assert(await p.locator('[data-quick-target="halftime"]').isEnabled());
 assert(await p.locator('[data-quick-target="goal"]').evaluate(el=>{const r=el.getBoundingClientRect(),hit=document.elementFromPoint(r.left+r.width/2,r.top+r.height/2);return hit===el||el.contains(hit)}),`${width}: jump menu is clipped or covered`);
 await p.locator('[data-quick-target="goal"]').focus();await p.evaluate(()=>patchMatchPage());
 assert(await p.locator('.jump-menu').evaluate(el=>el.open),'jump menu remains open on match updates');assert.equal(await p.evaluate(()=>document.activeElement.dataset.quickTarget),'goal');
 await p.evaluate(()=>{state.match.clock={half:2};patchMatchPage()});assert(await p.locator('[data-quick-target="halftime"]').isDisabled());
 await p.evaluate(async()=>{const next=structuredClone(state);next.version++;next.match.quick_sim={status:'running'};await receive(next)});
 assert(await p.locator('.calculating-screen').isVisible());assert.equal(await p.locator('#pitch-canvas').count(),0);assert.equal(await p.locator('[data-quick-sim-match]').count(),0);
 await p.evaluate(async()=>{const next=structuredClone(state);next.version++;next.match.quick_sim.status='failed';next.match.status='paused';await receive(next)});assert((await p.locator('.quick-sim-status').textContent()).includes('paused'));assert(await p.locator('[data-quick-sim-match]').isEnabled());
 await p.evaluate(()=>{me.is_admin=false;delete state.match.quick_sim;state.match.status='live';render()});assert.equal(await p.locator('[data-quick-sim-match]').count(),0);
 await p.waitForTimeout(650);
 // Both managers must be upright in their dugouts, not merely have feet
 // somewhere above the torso (which previously allowed an inverted figure).
 await p.evaluate(()=>{window.savedMatchPose={score:state.match.score,events:state.match.events};state.match.score=[0,0];state.match.events=[];patchMatchPage()});
 await p.waitForTimeout(650);
 for(const side of ['home','away']){
  const pose=await p.evaluate(side=>{
   const coach=document.querySelector(`[data-coach="${side}"]`),bench=document.querySelector(`.${side}-dugout`);
   const legs=coach.querySelector('.manager-legs').getBoundingClientRect(),body=coach.querySelector('.manager-body').getBoundingClientRect(),head=coach.querySelector('.manager-head').getBoundingClientRect();
   const figure=coach.getBoundingClientRect(),seat=bench.getBoundingClientRect(),stand=document.querySelector('[data-stand="south-home"]').getBoundingClientRect();
   const toe=getComputedStyle(coach.querySelector('.manager-legs'),'::before').backgroundImage;
   return {behavior:coach.dataset.behavior,overlap:figure.right>seat.left&&figure.left<seat.right&&figure.bottom>seat.top&&figure.top<seat.bottom,
    legsTop:legs.top,bodyTop:body.top,headBottom:head.bottom,toe,bottom:figure.bottom,standTop:stand.top};
  },side);
  assert.equal(pose.behavior,'seated');assert(pose.overlap,`${width}: ${side} manager not in dugout`);
  assert(pose.headBottom<=pose.bodyTop+1 && pose.bodyTop<pose.legsTop,`${width}: ${side} manager is not upright`);
  assert.match(pose.toe,/^linear-gradient\((?:180deg, )?rgb\(20, 25, 29\)/,`${width}: seated toe caps do not face the pitch`);
  assert(pose.bottom<=pose.standTop+1,`${width}: ${side} manager overlaps the stands`);
 }
 await p.evaluate(()=>{state.match.score=window.savedMatchPose.score;state.match.events=window.savedMatchPose.events;patchMatchPage()});
 const behaviors=await p.evaluate(()=>{
  const events=state.match.events;state.match.events=[];state.match.score=[0,0];const values=[];
  for(let minute=0;minute<48;minute+=6){state.match.minute=minute;patchMatchPage();values.push(document.querySelector('[data-coach="home"]').dataset.behavior)}
  state.match.minute=12;state.match.score=[1,0];state.match.events=events;patchMatchPage();return values;
 });
 for(const behavior of ['seated','instructing','watching','pacing','clapping','crouching'])assert(behaviors.includes(behavior),`${width}: missing ${behavior}`);
 await p.evaluate(()=>{const coach=document.querySelector('[data-coach="home"]');coach.dataset.behavior='pacing';document.querySelector('.stadium').dataset.paused='true'});
 assert.equal(await p.locator('[data-coach="home"]').evaluate(el=>getComputedStyle(el).animationPlayState),'paused');
 await p.evaluate(()=>{document.querySelector('.stadium').dataset.paused='false';patchMatchPage()});
 await p.emulateMedia({reducedMotion:'reduce'});
 assert.equal(await p.locator('[data-coach="home"]').evaluate(el=>getComputedStyle(el).animationName),'none');
 await p.emulateMedia({reducedMotion:'no-preference'});

 await p.evaluate(()=>{state.match.presentation={kind:'goal',team:'a',player:'p1',score:[1,0]};patchMatchPage()});
 assert.equal(await p.locator('[data-coach="home"]').getAttribute('data-behavior'),'celebrating');
 await p.evaluate(()=>{state.match.presentation={kind:'restart',restart:'penalty',team:'a'};patchMatchPage()});
 assert(await p.locator('.penalty-card').isVisible());assert(await p.locator('.penalty-card').textContent().then(x=>x.includes('PENALTY!')));
 await p.evaluate(()=>showFullTime(state.match,true));assert((await p.locator('.post-goals').textContent()).includes('(P)'));
 await p.locator('[data-report-section="stats"]').click();assert((await p.locator('.report-team-stats').textContent()).includes('Offsides'));
 await p.locator('[data-report-section="lineups"]').click();await p.locator('[data-post-player="p1"]').click();assert((await p.locator('.report-player-dialog').textContent()).includes('0.76'));
 assert((await p.locator('.report-player-dialog').textContent()).includes('Shots on target'));
 await p.locator('[data-post-player-done]').click();await p.locator('#post-match-next').click();
 await p.evaluate(()=>showPlayer('p1'));await p.locator('[data-profile-match="f"]').click();
 assert((await p.locator('.profile-match-detail').textContent()).includes('0.76'));
 assert((await p.locator('.profile-match-detail').textContent()).includes('Minutes are unavailable. Distance and other untracked metrics are unavailable'));
 assert(await p.evaluate(()=>document.documentElement.scrollWidth<=document.documentElement.clientWidth),`${width}: horizontal overflow`);
 await p.emulateMedia({reducedMotion:'reduce'});
 const reduced=await p.evaluate(()=>matchMedia('(prefers-reduced-motion: reduce)').matches);assert(reduced);
 console.log(`${width}x${height}: dugout, goal, penalty, report and player history passed`);
 await browser.close();
}
