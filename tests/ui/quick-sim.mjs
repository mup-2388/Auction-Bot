// Waiting-screen and report transition checks. CHROMIUM_PATH=/path/to/chromium npm run test:quicksim
import {chromium} from 'playwright-core';
import fs from 'node:fs';
import path from 'node:path';
import {fileURLToPath} from 'node:url';
import assert from 'node:assert/strict';
const root=path.resolve(path.dirname(fileURLToPath(import.meta.url)),'../..');
const executablePath=process.env.CHROMIUM_PATH;if(!executablePath)throw Error('Set CHROMIUM_PATH');
const html=fs.readFileSync(root+'/static/index.html','utf8').replace(/<script[^>]+><\/script>/g,'').replace(/<link rel="stylesheet"[^>]+>/,`<style>${fs.readFileSync(root+'/static/style.css','utf8')}</style>`);
let source=fs.readFileSync(root+'/static/app.js','utf8');source=source.slice(0,source.indexOf('(async()=>{try{[me,window.formations'));
const browser=await chromium.launch({executablePath,args:['--no-sandbox']});
for(const [width,height] of [[1440,900],[390,844],[320,568]]){
 const p=await browser.newPage({viewport:{width,height}});await p.setContent(html);await p.addScriptTag({content:fs.readFileSync(root+'/static/rework.js','utf8')});await p.addScriptTag({content:source});
 await p.evaluate(()=>{
  const fixture={id:'f',round:1,stage:'League',home:'a',away:'b',status:'scheduled'};
  state={version:1,managers:{a:{id:'a',name:'A',club:'Arsenal',players:[]},b:{id:'b',name:'B',club:'Chelsea',players:[]}},fixtures:[fixture],sold:[],unsold:[],queue:[],match:null};
  window.sample={id:'m',fixture_id:'f',home:'a',away:'b',status:'live',speed:1,score:[0,0],minute:0,events:[],stats:{a:{},b:{}},formations:{},lineups:{a:[],b:[]},bench:{a:[],b:[]},subs:{a:0,b:0},pending:{},ratings:{a:[],b:[]},world:{sequence:1,duration:1,frames:[{players:{a:[],b:[]},ball:[.5,.5]}]}};
  me={user:{id:'a',name:'A'},is_admin:true};page='fixtures';window.confirm=()=>true;
  action=async(name,data)=>{window.requested={name,data};return new Promise(resolve=>window.resolveAction=resolve)};
  window.fetch=async url=>{
   if(url==='/api/state')return {ok:true,json:async()=>structuredClone(state)};
   if(url.startsWith('/api/matches/'))return new Promise(resolve=>{window.releaseReport=()=>resolve({ok:true,json:async()=>structuredClone(state.match)})});
   return {ok:true,json:async()=>[]};
  };render();
 });
 await p.locator('[data-fixture="f"]').click();await p.locator('[data-preview-sim="fulltime"]').click();
 assert.deepEqual(await p.evaluate(()=>window.requested),{name:'quick_sim',data:{fixture_id:'f',target:'fulltime'}});
 assert(await p.locator('.calculating-screen').isVisible());assert.equal(await p.locator('#pitch-canvas').count(),0);
 assert((await p.locator('.calculating-screen').textContent()).includes('CALCULATING THE RESULT'));
 assert(await p.evaluate(()=>document.documentElement.scrollWidth<=document.documentElement.clientWidth));
 await p.evaluate(async()=>{const next=structuredClone(state);next.version++;next.match={...window.sample,quick_sim:{status:'running'}};next.fixtures[0].status='live';await receive(next);window.resolveAction({match_id:'m'})});
 assert(await p.locator('.calculating-screen').isVisible());assert.equal(await p.locator('#pitch-canvas').count(),0);
 await p.evaluate(async()=>{const next=structuredClone(state);next.version++;next.match.status='finished';next.match.quick_sim.status='complete';next.fixtures[0].status='finished';next.fixtures[0].home_goals=0;next.fixtures[0].away_goals=0;await receive(next)});
 await p.waitForFunction(()=>typeof window.releaseReport==='function');
 assert(await p.locator('.calculating-screen').isVisible(),'loading continues while the report is fetched');assert.equal(await p.locator('#pitch-canvas').count(),0);
 await p.evaluate(()=>window.releaseReport());await p.waitForSelector('.post-match-card');assert.equal(await p.locator('[role="tab"]').count(),3);
 await p.locator('#post-match-next').click();
 // A spectator can miss the running snapshot if a match finishes very fast.
 await p.evaluate(()=>{me.is_admin=false;state.match=null;state.fixtures[0].status='scheduled';page='match';delete window.releaseReport;render()});
 await p.evaluate(async()=>{const next=structuredClone(state);next.version++;next.match={...window.sample,status:'finished',quick_sim:{status:'complete'}};next.fixtures[0].status='finished';next.fixtures[0].home_goals=0;next.fixtures[0].away_goals=0;await receive(next)});
 await p.waitForFunction(()=>typeof window.releaseReport==='function');assert(await p.locator('.calculating-screen').isVisible());
 await p.evaluate(()=>window.releaseReport());await p.waitForSelector('.post-match-card');await p.locator('#post-match-next').click();
 // An ongoing match uses Jump to End, and disappears immediately on click.
 await p.evaluate(()=>{me.is_admin=true;state.match=structuredClone(window.sample);state.match.minute=35;state.fixtures[0].status='live';page='match';render()});
 assert.equal((await p.locator('[data-quick-sim-match]').textContent()).trim(),'JUMP TO END');assert.equal(await p.locator('#pitch-canvas').count(),1);
 await p.locator('.jump-menu summary').click();await p.locator('[data-quick-target="goal"]').click();
 assert.deepEqual(await p.evaluate(()=>window.requested),{name:'quick_sim',data:{match_id:'m',target:'goal'}});assert(await p.locator('.calculating-screen').isVisible());
 await p.evaluate(()=>window.resolveAction(null));await p.waitForSelector('#pitch-canvas');
 await p.locator('[data-quick-sim-match]').click();assert.deepEqual(await p.evaluate(()=>window.requested),{name:'quick_sim',data:{match_id:'m'}});
 assert(await p.locator('.calculating-screen').isVisible());assert.equal(await p.locator('#pitch-canvas').count(),0);
 await p.evaluate(async()=>{const next=structuredClone(state);next.version++;next.match.quick_sim={status:'running'};await receive(next);window.resolveAction({match_id:'m'})});
 await p.evaluate(async()=>{const next=structuredClone(state);next.version++;next.match.status='paused';next.match.quick_sim.status='failed';await receive(next)});
 assert.equal(await p.locator('.calculating-screen').count(),0);assert((await p.locator('.quick-sim-status').textContent()).includes('paused'));assert(await p.locator('[data-quick-sim-match]').isEnabled());
 // Partial jumps lead back to the paused real match, not a fabricated report.
 await p.evaluate(async()=>{me.is_admin=false;const next=structuredClone(state);next.version++;next.match.status='live';next.match.quick_sim={status:'running',target:'halftime'};await receive(next)});
 assert((await p.locator('.calculating-screen').textContent()).includes('SIMULATING TO HALF-TIME'));
 await p.evaluate(async()=>{const next=structuredClone(state);next.version++;next.match.status='paused';next.match.minute=45;next.match.quick_sim.status='reached';await receive(next)});
 assert.equal(await p.locator('.calculating-screen').count(),0);assert.equal(await p.locator('#pitch-canvas').count(),1);
 assert((await p.locator('.quick-sim-status').textContent()).includes('Paused at half-time'));assert.equal(await p.locator('#fulltime-notice.visible').count(),0);
 await p.evaluate(()=>{me.is_admin=false;delete state.match.quick_sim;state.match.status='live';render()});assert.equal(await p.locator('[data-quick-sim-match]').count(),0);
 await p.emulateMedia({reducedMotion:'reduce'});await p.evaluate(()=>{state.match.quick_sim={status:'running'};render()});assert.equal(await p.locator('.calculating-spinner').evaluate(el=>getComputedStyle(el).animationName),'none');
 console.log(`${width}: calculating screen, report, jump to end and recovery passed`);await p.close();
}
await browser.close();
