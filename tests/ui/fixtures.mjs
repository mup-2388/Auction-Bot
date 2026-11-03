// CHROMIUM_PATH=/path/to/chromium npm run test:fixtures --prefix tests/ui
import {chromium} from 'playwright-core';
import fs from 'node:fs';
import path from 'node:path';
import {fileURLToPath} from 'node:url';
import assert from 'node:assert/strict';
const root=path.resolve(path.dirname(fileURLToPath(import.meta.url)),'../..');
const executablePath=process.env.CHROMIUM_PATH;
if(!executablePath)throw Error('Set CHROMIUM_PATH to an installed Chromium executable');
const html=fs.readFileSync(root+'/static/index.html','utf8').replace(/<script[^>]+><\/script>/g,'').replace(/<link rel="stylesheet"[^>]+>/,`<style>${fs.readFileSync(root+'/static/style.css','utf8')}</style>`);
let source=fs.readFileSync(root+'/static/app.js','utf8');source=source.slice(0,source.indexOf('(async()=>{try{[me,window.formations'));
for(const [width,height,mobile] of [[1440,900,false],[390,844,true],[320,568,true]]){
 const browser=await chromium.launch({executablePath,args:['--no-sandbox'],headless:true});
 const p=await browser.newPage({viewport:{width,height},isMobile:mobile,hasTouch:mobile,deviceScaleFactor:2});
 await p.setContent(html);await p.addScriptTag({content:fs.readFileSync(root+'/static/rework.js','utf8')});await p.addScriptTag({content:source});
 await p.evaluate(()=>{
  const fixtures=[];
  for(let round=1;round<=31;round++)for(let n=0;n<2;n++){
   const status=round<=16||round===17&&n===0?'finished':round===17&&n===1?'live':'scheduled';
   fixtures.push({id:`f${round}-${n}`,home:'a',away:'b',round,stage:'League',status,home_goals:status==='finished'?2:null,away_goals:status==='finished'?1:null});
  }
  state={version:1,managers:{a:{id:'a',name:'Manager A',club:'Arsenal',players:[]},b:{id:'b',name:'Manager B',club:'Chelsea',players:[]}},fixtures,standings:[],group_tables:{},sold:[],unsold:[],queue:[],match:null};
  me={user:null,is_admin:false};page='fixtures';selectedRound=null;manualRoundSelection=false;render();
 });
 const active=()=>p.locator('.md-pill[aria-pressed="true"]');
 assert.equal(await active().getAttribute('data-round'),'17');
 assert.equal(await active().getAttribute('aria-current'),'step');
 assert.match(await active().getAttribute('aria-label'),/current, 1 of 2 matches finished/);
 assert.equal(await p.locator('[data-round="16"]').getAttribute('class').then(v=>v.includes('completed')),true);
 assert.match(await p.locator('[data-round="16"]').getAttribute('aria-label'),/completed, 2 of 2 matches finished/);
 assert.match(await p.locator('[data-round="16"]').textContent(),/✓\s*COMPLETE/);
 assert.equal(await p.locator('[data-round="18"]').getAttribute('class').then(v=>v.includes('completed')),false);
 const visible=await p.evaluate(()=>{const strip=document.querySelector('.md-pills').getBoundingClientRect(),selected=document.querySelector('.md-pill.active').getBoundingClientRect();return selected.left>=strip.left-1&&selected.right<=strip.right+1});
 assert(visible,`${width}: current matchday is hidden in the horizontal strip`);
 assert(await p.evaluate(()=>document.querySelector('.md-pills').scrollLeft>0));

 // Report and organizer Play sit at the right edge of the card, below and
 // separate from the score. Their existing actions remain functional.
 async function assertActionPosition(selector,side='right'){
  const r=await p.locator(selector).evaluate(button=>{
   const card=button.closest('.fixture-card').getBoundingClientRect(),score=button.closest('.fixture-card').querySelector('.fixture-score').getBoundingClientRect(),meta=button.closest('.fixture-card').querySelector('.fixture-meta').getBoundingClientRect(),btn=button.getBoundingClientRect();
   return {cardLeft:card.left,cardRight:card.right,scoreBottom:score.bottom,metaLeft:meta.left,metaRight:meta.right,buttonLeft:btn.left,buttonRight:btn.right,buttonTop:btn.top};
  });
  assert(Math.abs((r.metaLeft+r.metaRight-r.cardLeft-r.cardRight)/2)<1,`${width}: league label is not centered`);
  if(side==='right'){assert(r.metaRight<=r.buttonLeft,`${width}: label overlaps action`);assert(r.buttonLeft>=(r.cardLeft+r.cardRight)/2,`${width}: action remains in the middle`)}
  else {assert(r.buttonRight<=r.metaLeft,`${width}: left action overlaps label`);assert(r.buttonRight<=(r.cardLeft+r.cardRight)/2,`${width}: play is not left aligned`)}
  assert(r.buttonRight<=r.cardRight && r.buttonTop>=r.scoreBottom,`${width}: action overlaps score or leaves card`);
 }
 await assertActionPosition('[data-report="f17-0"]');
 assert.match(await p.locator('[data-report="f17-0"]').getAttribute('aria-label'),/Arsenal vs Chelsea/);
 await p.evaluate(()=>{
  window.fixtureTestFetch=window.fetch;window.fetch=async()=>({ok:true,json:async()=>({id:'match17',fixture_id:'f17-0',home:'a',away:'b',score:[2,1],events:[],stats:{a:{},b:{}},ratings:{}})});
 });
 await p.evaluate(()=>{document.querySelector('.md-pills').scrollLeft=40;document.querySelector('[data-report="f17-0"]').focus({preventScroll:true})});
 const beforeReport=await p.evaluate(()=>({round:selectedRound,strip:document.querySelector('.md-pills').scrollLeft,y:window.scrollY}));
 await p.evaluate(()=>document.querySelector('[data-report="f17-0"]').click());
 assert(await p.locator('#fulltime-notice .post-match-card').isVisible(),`${width}: report did not open`);
 assert.equal(await p.locator('#post-match-next').count(),0);assert.equal(await p.locator('[data-report-close]').count(),1);
 await p.evaluate(()=>render()); // A background update can replace the underlying fixture button.
 await p.locator('[data-report-close]').click();
 assert.deepEqual(await p.evaluate(()=>({round:selectedRound,strip:document.querySelector('.md-pills').scrollLeft,y:window.scrollY})),beforeReport);
 assert.equal(await p.evaluate(()=>document.activeElement.dataset.report),'f17-0');
 await p.evaluate(()=>document.querySelector('[data-report="f17-0"]').click());await p.waitForSelector('[data-report-close]');
 await p.evaluate(()=>document.querySelector('#fulltime-notice').click());assert.equal(await p.locator('#fulltime-notice.visible').count(),0);
 assert.equal(await p.evaluate(()=>document.activeElement.dataset.report),'f17-0');
 await p.evaluate(()=>{window.fetch=window.fixtureTestFetch;me.is_admin=true;state.fixtures.find(f=>f.id==='f17-1').status='scheduled';render();window.fixtureTestAction=action;action=async (name,data)=>{window.fixtureStarted={name,data};return null}});
 await assertActionPosition('[data-start="f17-1"]','left');await assertActionPosition('[data-fixture-lineup="f17-1"]');
 assert.equal(await p.locator('[data-quick-sim-fixture="f17-1"]').count(),1);
 await p.evaluate(()=>{window.confirm=()=>true});await p.locator('[data-quick-sim-fixture="f17-1"]').click();
 assert.deepEqual(await p.evaluate(()=>window.fixtureStarted),{name:'quick_sim',data:{fixture_id:'f17-1'}});
 await p.evaluate(()=>{const f=state.fixtures.find(f=>f.id==='f17-1');f.stage='Group';f.group='A';render()});
 await assertActionPosition('[data-start="f17-1"]','left');await assertActionPosition('[data-fixture-lineup="f17-1"]');
 assert.match(await p.locator('[data-start="f17-1"]').getAttribute('aria-label'),/Arsenal vs Chelsea/);
 await p.locator('[data-fixture-lineup="f17-1"]').click();
 assert(await p.locator('.report-preview-note').textContent().then(t=>t.includes('subject to change')));
 assert.equal(await p.locator('#post-match-next').count(),0);assert.equal(await p.locator('.report-tabs').count(),0);
 assert.equal(await p.locator('.report-coach').count(),2);assert((await p.locator('.report-legacy-note').textContent()).includes('incomplete'));
 await p.keyboard.press('Escape');assert.equal(await p.locator('#fulltime-notice.visible').count(),0);
 assert.equal(await p.evaluate(()=>document.activeElement.dataset.fixtureLineup),'f17-1');
 // A complete upcoming lineup is a read-only preview, not invented match ratings.
 await p.evaluate(()=>{
  window.formations={'4-3-3':{rows:[{y:.83,slots:[{pos:'GK',x:.5}]},{y:.67,slots:[.12,.36,.64,.88].map(x=>({pos:'CB',x}))},{y:.36,slots:[.25,.5,.75].map(x=>({pos:'CM',x}))},{y:.04,slots:[.14,.5,.86].map(x=>({pos:'CF',x}))}]}};
  for(const uid of ['a','b']){const ids=Array.from({length:16},(_,i)=>`${uid}${i}`);state.managers[uid].players=ids;state.managers[uid].lineup=ids.slice(0,11);state.managers[uid].formation='4-3-3';for(const id of ids)cache.set(id,{id,name:id,position:'CM'})}
  document.querySelector('[data-fixture-lineup="f17-1"]').click();
 });
 await p.waitForSelector('.report-pitch-player');assert.equal(await p.locator('.report-pitch-player').count(),22);
 assert.equal(await p.locator('.report-pitch .post-rating').count(),0);assert((await p.locator('.report-pitch-hint').textContent()).includes('can change'));
 await p.evaluate(()=>document.querySelector('.report-pitch-player').click());
 assert((await p.locator('.report-player-dialog').textContent()).includes('Match statistics will be available after the match'));
 await p.locator('[data-post-player-done]').click();await p.locator('[data-report-close]').click();
 await p.locator('[data-start="f17-1"]').click();
 assert.deepEqual(await p.evaluate(()=>window.fixtureStarted),{name:'start_match',data:{fixture_id:'f17-1'}});
 await p.evaluate(()=>{action=window.fixtureTestAction;me.is_admin=false;state.fixtures.find(f=>f.id==='f17-1').status='scheduled';render()});
 assert.equal(await p.locator('[data-start="f17-1"]').count(),0,'spectators cannot start matches');assert.equal(await p.locator('[data-quick-sim-fixture]').count(),0,'spectators cannot quick sim');
 assert.equal(await p.locator('[data-fixture-lineup="f17-1"]').count(),1,'spectators can view saved lineups');
 await p.evaluate(()=>{state.fixtures.find(f=>f.id==='f17-1').status='live';render()});
 assert.equal(await p.locator('.fixture-live').count(),1,'live state stays visible without an action button');
 // Manual selection remains in place through updates, with keyboard focus retained.
 await p.evaluate(()=>{document.querySelector('[data-round="2"]').click()});
 assert.equal(await active().getAttribute('data-round'),'2');
 await p.evaluate(()=>{document.querySelector('[data-round="2"]').focus({preventScroll:true});render()});
 assert.equal(await active().getAttribute('data-round'),'2');
 assert.equal(await p.evaluate(()=>document.activeElement.dataset.round),'2');
 // Re-entering via navigation returns to the current day rather than the old selection.
 await p.evaluate(()=>{document.querySelector('button[data-page="standings"]').click();document.querySelector('button[data-page="fixtures"]').click()});
 assert.equal(await active().getAttribute('data-round'),'17');
 await p.evaluate(()=>{for(const f of state.fixtures.filter(f=>f.round===17))f.status='finished';render()});
 assert.equal(await active().getAttribute('data-round'),'18');
 assert.match(await p.locator('[data-round="17"]').textContent(),/COMPLETE/);
 // Do not undo deliberate horizontal scrolling during an unrelated update.
 await p.evaluate(()=>{document.querySelector('.md-pills').scrollLeft=0;render()});
 assert.equal(await p.evaluate(()=>document.querySelector('.md-pills').scrollLeft),0);
 // All-finished competitions show the last played day; a newly created knockout
 // day becomes current without needing to reload or rewrite fixture data.
 await p.evaluate(()=>{for(const f of state.fixtures)f.status='finished';render()});
 assert.equal(await active().getAttribute('data-round'),'31');
 assert(await active().getAttribute('class').then(v=>v.includes('completed')));
 assert.equal(await p.locator('.md-pill.current').count(),0);
 await p.evaluate(()=>{state.fixtures.push({id:'knockout',home:'a',away:'b',round:32,stage:'Knockout',status:'scheduled'});render()});
 assert.equal(await active().getAttribute('data-round'),'32');
 // Next Match from a report also resets any previous manual choice.
 await p.evaluate(()=>{page='match';selectedRound=2;manualRoundSelection=true;closeFullTime(true)});
 assert.equal(await active().getAttribute('data-round'),'32');
 await p.evaluate(()=>{state.fixtures=[];selectedRound=null;manualRoundSelection=false;render()});
 assert(await p.locator('#app').textContent().then(t=>t.includes('No fixtures yet')));
 assert.equal(await p.locator('.md-pill').count(),0);
 assert(await p.evaluate(()=>document.documentElement.scrollWidth<=document.documentElement.clientWidth));
 console.log(`${width}x${height}: current matchday, completion, navigation and scroll passed`);
 await browser.close();
}
