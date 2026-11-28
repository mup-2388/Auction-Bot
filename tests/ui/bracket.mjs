// CHROMIUM_PATH=/path/to/chromium node tests/ui/bracket.mjs
import {chromium} from 'playwright-core';
import fs from 'node:fs';import path from 'node:path';import {fileURLToPath} from 'node:url';import assert from 'node:assert/strict';
const root=path.resolve(path.dirname(fileURLToPath(import.meta.url)),'../..');
const html=fs.readFileSync(root+'/static/index.html','utf8').replace('<head>','<head><base href="http://ui-test.local/">').replace(/<script[^>]+><\/script>/g,'').replace(/<link rel="stylesheet"[^>]+>/,`<style>${fs.readFileSync(root+'/static/style.css','utf8')}</style>`);
let source=fs.readFileSync(root+'/static/app.js','utf8');source=source.slice(0,source.indexOf('(async()=>{try{[me,window.formations'));
const browser=await chromium.launch({executablePath:process.env.CHROMIUM_PATH,args:['--no-sandbox']});
try{
 for(const [width,height,mobile] of [[1440,900,false],[390,844,true],[320,568,true]]){
  const p=await browser.newPage({viewport:{width,height},isMobile:mobile,hasTouch:mobile});
  const errors=[];p.on('pageerror',e=>errors.push(e.message));
  await p.route('http://ui-test.local/assets/**',route=>{const file=root+'/static'+new URL(route.request().url()).pathname;fs.existsSync(file)?route.fulfill({path:file}):route.abort()});
  await p.setContent(html);await p.addScriptTag({content:fs.readFileSync(root+'/static/rework.js','utf8')});await p.addScriptTag({content:source});
  await p.evaluate(()=>{
   const names=['Arsenal','Chelsea','Liverpool','Real Madrid','Inter Miami','Juventus','Wolves','Fulham','Brighton','West Ham United','AS Monaco','Manchester City','PSG','Bayern Munich','AC Milan','Barcelona'];
   const managers=Object.fromEntries(Array.from({length:32},(_,i)=>[String(i),{id:String(i),name:'Manager '+i,club:names[i%names.length],players:[],lineup:[],formation:'4-3-3'}]));
   window.makeRound=(n,round=4)=>Array.from({length:n},(_,i)=>({id:`r${round}-${i}`,home:String(i*2),away:String(i*2+1),round,stage:'Knockout',status:'scheduled',home_goals:null,away_goals:null}));
   state={version:1,managers,fixtures:makeRound(8),standings:[],group_tables:{},sold:[],unsold:[],queue:[],match:null,format:'groups'};me={user:null,is_admin:false};page='standings';competitionView='bracket';window.formations={};
   window.fetch=async url=>({ok:true,json:async()=>({id:'report',fixture_id:'r4-0',home:'0',away:'1',score:[2,1],formations:{},starting_lineups:{'0':[],'1':[]},starting_bench:{'0':[],'1':[]},events:[],ratings:{},stats:{'0':{},'1':{}}})});
   render();
  });
  assert(await p.evaluate(()=>{const before=JSON.stringify(state.fixtures);render();return JSON.stringify(state.fixtures)===before}), 'rendering must not alter fixtures');
  assert.equal(await p.locator('.bk-col-wrap').count(),7);assert.equal(await p.locator('.bk-left').count(),3);assert.equal(await p.locator('.bk-right').count(),3);assert.equal(await p.locator('.bk-final-col').count(),1);
  assert.deepEqual(await p.locator('.bk-label').allTextContents(),['Round of 16','Quarter-finals','Semi-finals','Final','Semi-finals','Quarter-finals','Round of 16']);
  assert.equal(await p.locator('button.bk-match').count(),8);assert.equal(await p.locator('.bk-placeholder').count(),7);assert.equal(await p.locator('.bracket-svg path').count(),14);
  assert.equal(await p.locator('.bk-placeholder .bk-tbd').count(),14);assert.equal(await p.locator('.bracket-champion').count(),0);
  assert.match(await p.locator('[data-fixture="r4-0"]').getAttribute('aria-label'),/Arsenal versus Chelsea.*Scheduled/);
  await p.evaluate(()=>{state.fixtures[0].status='live';state.match={fixture_id:'r4-0',score:[2,1]};render()});
  assert.match(await p.locator('[data-fixture="r4-0"]').getAttribute('aria-label'),/Match in progress/);
  assert.deepEqual(await p.locator('[data-fixture="r4-0"] .bk-score').allTextContents(),['2','1']);
  await p.evaluate(()=>{state.fixtures[0].status='scheduled';state.match=null;render()});
  const alignment=await p.evaluate(()=>{
   const tree=document.querySelector('.bracket-columns'),rect=tree.getBoundingClientRect(),left=[...tree.querySelectorAll('.bk-left')],right=[...tree.querySelectorAll('.bk-right')].reverse(),final=tree.querySelector('.bk-final-col .bk-match'),paths=[...tree.querySelectorAll('.bracket-svg path')];
   let at=0,maxError=0;
   const edge=(el,right)=>{const r=el.getBoundingClientRect();return [right?r.right-rect.left:r.left-rect.left,(r.top+r.bottom)/2-rect.top]};
   for(let level=0;level<left.length;level++)for(const [side,cols] of [['left',left],['right',right]]){
    const src=[...cols[level].querySelectorAll('.bk-match')],dst=level===left.length-1?[final]:[...cols[level+1].querySelectorAll('.bk-match')];
    for(let i=0;i<src.length;i++){
     const nums=paths[at++].getAttribute('d').match(/-?[\d.]+/g).map(Number),s=edge(src[i],side==='left'),t=edge(dst[Math.floor(i/2)],side!=='left');
     maxError=Math.max(maxError,Math.abs(nums[0]-s[0]),Math.abs(nums[1]-s[1]),Math.abs(nums[3]-t[1]),Math.abs(nums[4]-t[0]));
    }
   }
   return {maxError,treeWidth:rect.width,container:tree.parentElement.clientWidth,scrollWidth:tree.parentElement.scrollWidth};
  });
  assert(alignment.maxError<.1,`${width}: connector alignment ${alignment.maxError}`);
  if(width<500)assert(alignment.scrollWidth>alignment.container,'native horizontal scrolling on mobile');
  // Finish two neighbours in separate server snapshots; each recorded winner
  // appears in the correct next-round slot, even before the full round ends.
  await p.evaluate(async()=>{const next=structuredClone(state);next.version++;next.fixtures[0].status='finished';next.fixtures[0].home_goals=2;next.fixtures[0].away_goals=1;next.fixtures[0].winner='0';await receive(next)});
  let projected=p.locator('.bk-left').nth(1).locator('.bk-placeholder').first();
  assert.match(await projected.getAttribute('aria-label'),/Arsenal versus TBD/);assert.equal(await projected.locator('img').count(),1);assert.equal(await projected.locator('.bk-tbd').count(),1);
  await p.evaluate(async()=>{const next=structuredClone(state);next.version++;next.fixtures[1].status='finished';next.fixtures[1].home_goals=0;next.fixtures[1].away_goals=0;next.fixtures[1].winner='3';await receive(next)});
  projected=p.locator('.bk-left').nth(1).locator('.bk-placeholder').first();
  assert.match(await projected.getAttribute('aria-label'),/Arsenal versus Real Madrid/);assert.equal(await projected.locator('img').count(),2);
  assert.equal(await p.evaluate(()=>state.fixtures.length),8,'displaying qualifiers must not fabricate a fixture');
  await p.evaluate(()=>{Object.assign(state.fixtures[1],{status:'scheduled',home_goals:null,away_goals:null});delete state.fixtures[1].winner;render()});
  // Completed match opens the real report; scheduled match opens a lineup preview.
  await p.evaluate(()=>{state.fixtures[0].status='finished';state.fixtures[0].home_goals=2;state.fixtures[0].away_goals=1;state.fixtures[0].winner='0';render()});
  const played=p.locator('[data-fixture="r4-0"]');assert.match(await played.getAttribute('aria-label'),/Final score 2–1.*Arsenal advances/);assert.equal(await played.locator('.bk-row.won').count(),1);
  await played.click();await p.locator('#fulltime-notice.visible').waitFor();assert.equal(await p.evaluate(()=>postMatchMode),'historical');await p.locator('[data-report-close]').first().click();assert.equal(await p.evaluate(()=>document.activeElement?.dataset.fixture),'r4-0');
  const scheduled=p.locator('[data-fixture="r4-1"]');await scheduled.click();await p.locator('#fulltime-notice.visible').waitFor();assert.equal(await p.evaluate(()=>postMatchMode),'preview');await p.locator('[data-report-close]').first().click();assert.equal(await p.evaluate(()=>document.activeElement?.dataset.fixture),'r4-1');
  // A refresh does not discard the reader's horizontal position or keyboard focus.
  await p.locator('.bracket-scroll').focus();await p.evaluate(()=>render());assert.equal(await p.evaluate(()=>document.activeElement.className),'bracket-scroll');
  await p.locator('[data-fixture="r4-1"]').focus();
  const area=p.locator('.bracket-scroll');await area.evaluate(el=>el.scrollLeft=el.scrollWidth);const oldScroll=await area.evaluate(el=>el.scrollLeft);await p.evaluate(()=>render());assert.equal(await area.evaluate(el=>el.scrollLeft),oldScroll);assert.equal(await p.evaluate(()=>document.activeElement?.dataset.fixture),'r4-1');
  // Once generated, quarter-final slots show actual fixtures, not guessed winners.
  await p.evaluate(()=>{
   for(const f of state.fixtures){f.status='finished';f.home_goals=1;f.away_goals=0;f.winner=f.home}
   for(let i=0;i<4;i++)state.fixtures.push({id:'q'+i,home:state.fixtures[2*i].winner,away:state.fixtures[2*i+1].winner,round:5,stage:'Knockout',status:'scheduled'});render();
  });
  assert.equal(await p.locator('button.bk-match').count(),12);assert.equal(await p.locator('.bk-placeholder').count(),3);assert.equal(await p.locator('.bracket-svg path').count(),14);
  assert.match(await p.locator('[data-fixture="q0"]').getAttribute('aria-label'),/Arsenal versus Liverpool/);
  // An inconsistent imported fixture order must not get a fake route.
  await p.evaluate(()=>{state.fixtures.find(f=>f.id==='q0').away='31';render()});assert.equal(await p.locator('.bracket-svg').count(),0);assert.equal(await p.locator('.bracket-fallback button.bk-match').count(),12);assert.match(await p.locator('.bracket-hint').innerText(),/unavailable/);
  // Pure knockout, playoffs and different supported draw sizes.
  for(const size of [1,2,4,8,16,32]){
   const info=await p.evaluate(n=>{state.format='knockout';state.fixtures=makeRound(n,1);competitionView=null;render();return {valid:knockoutTree(state.fixtures).valid,buttons:document.querySelectorAll('button.bk-match').length,placeholders:document.querySelectorAll('.bk-placeholder').length,paths:document.querySelectorAll('.bracket-svg path').length}},size);
   assert.deepEqual(info,{valid:true,buttons:size,placeholders:size-1,paths:2*(size-1)});
  }
  await p.evaluate(()=>{state.format='playoffs';state.fixtures=makeRound(2,31);competitionView='bracket';render()});assert.equal(await p.locator('.bk-left').count(),1);assert.equal(await p.locator('.bk-right').count(),1);
  await p.evaluate(()=>{state.fixtures=makeRound(1,31);state.fixtures[0].status='finished';state.fixtures[0].home_goals=1;state.fixtures[0].away_goals=1;state.fixtures[0].winner='1';render()});
  assert.match(await p.locator('.bracket-champion').innerText(),/CHELSEA/i);assert.match(await p.locator('[data-fixture="r31-0"]').getAttribute('aria-label'),/1–1.*Chelsea advances/);
  assert.deepEqual(errors,[]);console.log(`${width}px: mirrored paths, fixtures, placeholders, reports and focus passed`);
  if(process.env.BRACKET_SCREENSHOTS){await p.evaluate(()=>{state.format='groups';state.fixtures=makeRound(8);competitionView='bracket';render()});await p.screenshot({path:`${process.env.BRACKET_SCREENSHOTS}/bracket-${width}.png`,fullPage:true})}
  await p.close();
 }
}finally{await browser.close()}
