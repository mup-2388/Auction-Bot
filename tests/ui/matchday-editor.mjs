// CHROMIUM_PATH=/tmp/chromium node tests/ui/matchday-editor.mjs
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
const browser=await chromium.launch({executablePath:process.env.CHROMIUM_PATH,args:['--no-sandbox'],headless:true});
for(const width of [1440,390,320]){
 const page=await browser.newPage({viewport:{width,height:640},hasTouch:width<500,isMobile:width<500});
 await page.setContent(html);await page.addScriptTag({content:fs.readFileSync(root+'/static/rework.js','utf8')});await page.addScriptTag({content:source});
 await page.evaluate(([forms,tactics])=>{
  window.formations=forms;window.tacticsConfig=tactics;
  const ids=Array.from({length:16},(_,i)=>`p${i}`),away=Array.from({length:16},(_,i)=>`q${i}`);
  for(const id of [...ids,...away])cache.set(id,{id,name:`Player ${id}`,position:id.endsWith('0')||id.endsWith('11')?'GK':'CM',ovr:80,face:'/missing.png'});
  state={version:1,managers:{a:{id:'a',name:'Home',club:'Arsenal',players:ids},b:{id:'b',name:'Away',club:'Chelsea',players:away}},fixtures:[],sold:[],unsold:[],queue:[],match:{id:'m',home:'a',away:'b',status:'live',score:[1,0],formations:{a:'4-3-3',b:'4-3-3'},lineups:{a:ids.slice(0,11),b:away.slice(0,11)},bench:{a:ids.slice(11),b:away.slice(11)},subs:{a:0,b:0},pending:{},dismissed:{a:['p9'],b:[]},events:[],live_incidents:[{type:'goal',team:'a',player:'p1',assist:'p2',minute:4},{type:'yellow_card',team:'a',player:'p1',minute:10}],live_ratings:{a:ids.slice(0,11).map((player,i)=>({player,rating:i===1?8.2:i===2?7.8:6.4,events:{}}))}}};
  me={user:{id:'a'},is_admin:false};matchDraft={matchId:'m',uid:'a',formation:'4-3-3',expected:ids.slice(0,11),slots:ids.slice(0,11),bench:ids.slice(11)};drawMatchEditor();
 },setup);
 const slot=n=>page.locator(`[data-match-slot="${n}"]`);
 assert.equal(await slot(1).locator('.post-rating').textContent(),'8.2');
 assert.equal(await slot(1).locator('.report-event-icon.goal').count(),1);
 assert.equal(await slot(1).locator('.report-event-icon.yellow_card').count(),1);
 assert.equal(await slot(2).locator('.report-event-icon.assist').count(),1);
 assert.equal(await page.locator('[data-match-bench="0"] .post-rating').count(),0);
 assert.equal(await slot(9).isDisabled(),true);
 const invalid=await page.evaluate(()=>{const before=matchDraft.slots.slice();const result=swapMatch({where:'slot',index:2},'slot',0);return {result,unchanged:JSON.stringify(before)===JSON.stringify(matchDraft.slots)}});
 assert.equal(invalid.result,false);assert.equal(invalid.unchanged,true);
 await page.evaluate(()=>{state.match.dismissed.a.push('p8');refreshMatchEditorLive()});assert.equal(await slot(8).isDisabled(),true);
 const checkFooter=async()=>{const b=await page.locator('#match-editor-submit').boundingBox();assert.ok(b.y>=0&&b.y+b.height<=640,`footer ${width}: ${JSON.stringify(b)}`)};
 await checkFooter();
 await page.locator('.match-modal').evaluate(el=>el.scrollTop=el.scrollHeight/2);await checkFooter();
 await page.locator('.match-modal').evaluate(el=>el.scrollTop=el.scrollHeight);await checkFooter();
 await page.locator('.match-modal').evaluate(el=>el.scrollTop=0);
 if(width===1440){
  await slot(1).dragTo(slot(2));
  assert.deepEqual(await page.evaluate(()=>matchDraft.slots.slice(1,3)),['p2','p1']);
  await page.locator('[data-match-bench="1"]').dragTo(slot(3));
  assert.equal(await page.evaluate(()=>matchDraft.slots[3]),'p12');
 }else{
  // Native browser touch events exercise the pointer path without a physical device.
  const client=await page.context().newCDPSession(page);
  const point=async el=>{await el.scrollIntoViewIfNeeded();const b=await el.boundingBox();return {x:b.x+b.width/2,y:b.y+b.height/2}};
  await page.locator('.match-modal').evaluate(el=>el.scrollTop=220);
  const a=await point(slot(1)),b=await point(slot(2));
  await client.send('Input.dispatchTouchEvent',{type:'touchStart',touchPoints:[a]});
  await client.send('Input.dispatchTouchEvent',{type:'touchMove',touchPoints:[{x:(a.x+b.x)/2,y:(a.y+b.y)/2}]});
  await client.send('Input.dispatchTouchEvent',{type:'touchMove',touchPoints:[b]});
  await client.send('Input.dispatchTouchEvent',{type:'touchEnd',touchPoints:[]});
  assert.deepEqual(await page.evaluate(()=>matchDraft.slots.slice(1,3)),['p2','p1']);
  // Both the pitch and bench are visible without scrolling.
  const sub=await point(page.locator('[data-match-bench="1"]')),destPoint=await point(slot(3));
  assert.equal(await page.evaluate(({x,y})=>document.elementFromPoint(x,y)?.closest('[data-match-bench]')?.dataset.matchBench,sub),'1');
  await client.send('Input.dispatchTouchEvent',{type:'touchStart',touchPoints:[sub]});
  await client.send('Input.dispatchTouchEvent',{type:'touchMove',touchPoints:[{x:(sub.x+destPoint.x)/2,y:(sub.y+destPoint.y)/2}]});
  await client.send('Input.dispatchTouchEvent',{type:'touchMove',touchPoints:[destPoint]});
  await client.send('Input.dispatchTouchEvent',{type:'touchEnd',touchPoints:[]});
  assert.equal(await page.evaluate(()=>matchDraft.slots[3]),'p12');
  const dragStart=await point(slot(4));
  await client.send('Input.dispatchTouchEvent',{type:'touchStart',touchPoints:[dragStart]});
  await client.send('Input.dispatchTouchEvent',{type:'touchMove',touchPoints:[{x:3,y:3}]});
  await client.send('Input.dispatchTouchEvent',{type:'touchEnd',touchPoints:[]});
  assert.equal(await page.locator('#match-editor').evaluate(el=>el.classList.contains('visible')),true,'touch drag release outside keeps the draft');
  // Click/tap remains a fully usable alternative.
  await slot(4).click();await slot(5).click();
  assert.equal(await page.evaluate(()=>matchDraft.slots[4]),'p5');
 }
 assert.equal(await page.locator('#match-editor-submit').isEnabled(),true);
 // A live refresh must not reset the draft, scroll or focus.
 await page.locator('.match-modal').evaluate(el=>el.scrollTop=200);
 const before=await page.locator('.match-modal').evaluate(el=>el.scrollTop);
 await page.locator('#match-editor-submit').focus();
 await page.evaluate(()=>{state.match.live_ratings.a.find(r=>r.player==='p1').rating=9.1;refreshMatchEditorLive()});
 assert.equal(await page.locator('.match-modal').evaluate(el=>el.scrollTop),before);
 assert.equal(await page.evaluate(()=>document.activeElement.id),'match-editor-submit');
 assert.equal(await page.locator('[data-live-pid="p1"] .post-rating').textContent(),'9.1');
 await page.evaluate(()=>{state.match.live_ratings.a.push({player:'p12',rating:6.6,events:{}});refreshMatchEditorLive()});assert.equal(await page.locator('[data-live-pid="p12"] .post-rating').textContent(),'6.6');
 await page.evaluate(()=>{state.match.live_ratings.a=state.match.live_ratings.a.filter(row=>row.player!=='p12');refreshMatchEditorLive()});assert.equal(await page.locator('[data-live-pid="p12"] .post-rating').count(),0);
 // Ratings remain fully beneath the portrait, including a starter moved to the bench.
 for(const pid of ['p1','p3']){
  const bounds=await page.locator(`[data-live-pid="${pid}"]`).evaluate(el=>({face:el.querySelector('.formation-face').getBoundingClientRect().toJSON(),rating:el.querySelector('.post-rating').getBoundingClientRect().toJSON()}));
  assert.ok(bounds.rating.top>=bounds.face.bottom-0.5,`${width}: ${pid} rating obscures portrait`);
 }
 // Clicks inside the dialog and a drag ending outside must not discard the draft.
 await page.locator('.match-modal-head h2').click();assert.equal(await page.locator('#match-editor').evaluate(el=>el.classList.contains('visible')),true);
 const sourceBox=await slot(4).boundingBox();await page.mouse.move(sourceBox.x+sourceBox.width/2,sourceBox.y+sourceBox.height/2);await page.mouse.down();await page.mouse.move(3,3,{steps:8});await page.mouse.up();
 assert.equal(await page.locator('#match-editor').evaluate(el=>el.classList.contains('visible')),true,'drag release outside must not dismiss the editor');
 const inside=await page.locator('.match-modal-head h2').boundingBox();await page.mouse.move(3,3);await page.mouse.down();await page.mouse.move(inside.x+inside.width/2,inside.y+inside.height/2,{steps:5});await page.mouse.up();
 assert.equal(await page.locator('#match-editor').evaluate(el=>el.classList.contains('visible')),true,'a gesture ending inside must not dismiss the editor');
 // An ordinary mouse click or a native touch on the backdrop discards only the draft and restores focus.
 await page.evaluate(()=>{document.querySelector('main').innerHTML='<button id="return-focus">Return</button>';matchReturnFocus=document.querySelector('#return-focus')});
 if(width<500)await page.touchscreen.tap(3,3);else await page.mouse.click(3,3);
 await page.locator('#match-editor').waitFor({state:'hidden',timeout:3000});
 assert.equal(await page.locator('#match-editor').evaluate(el=>el.classList.contains('visible')),false);
 assert.equal(await page.evaluate(()=>matchDraft),null);assert.equal(await page.evaluate(()=>document.activeElement.id),'return-focus');
 assert.equal(await page.evaluate(()=>state.match.lineups.a[3]),'p3','dismissal must not apply unqueued edits');
 // Reopening and Escape remain available; reopening resets an unqueued draft.
 await page.evaluate(()=>openMatchEditor());assert.equal(await page.evaluate(()=>matchDraft.slots[3]),'p3');
 await page.keyboard.press('Escape');assert.equal(await page.locator('#match-editor').evaluate(el=>el.classList.contains('visible')),false);
 await page.evaluate(()=>openMatchEditor());await page.locator('#match-editor-close').click();assert.equal(await page.locator('#match-editor').evaluate(el=>el.classList.contains('visible')),false);

 const palette=await page.evaluate(()=>{
  let min=Infinity,weak=0;
  for(const home of Object.keys(CLUB_KITS))for(const away of Object.keys(CLUB_KITS)){
   state.managers.a.club=home;state.managers.b.club=away;const x=matchKits(state.match);min=Math.min(min,x.contrast);if(x.contrast<2.4)weak++;
   if(kitContrast(x.home.color,x.home.text)<4.5||kitContrast(x.away.color,x.away.text)<4.5)throw Error('low text contrast');
  }
  state.managers.a.club='Arsenal';state.managers.b.club='Chelsea';return {clubs:Object.keys(CLUB_KITS).length,min,weak};
 });
 assert.equal(palette.clubs,32);assert.equal(palette.weak,0);
 const stadium=await page.evaluate(()=>{const k=matchKits(state.match),host=document.createElement('div');host.innerHTML=matchStadium(state.match);return {k,crowd:host.querySelector('[data-stand="north-home"]').style.getPropertyValue('--support'),bench:host.querySelector('[data-bench="away"]').style.getPropertyValue('--bench-kit'),key:host.querySelector('.home-key').style.backgroundColor}});
 assert.equal(stadium.crowd,stadium.k.home.color);assert.equal(stadium.bench,stadium.k.away.color);assert.ok(stadium.key);
 const popup=await page.evaluate(()=>{const m=state.match;return matchPresentation({...m,presentation:{kind:'substitution',changes:[{team:'a',players_in:['p12'],players_out:['p3']},{team:'b',players_in:['q12'],players_out:['q3']}]}})});
 await page.locator('main').evaluate((el,markup)=>{el.innerHTML=markup},popup);
 assert.equal(await page.locator('.sub-moment-team').count(),2);
 assert.equal(await page.locator('.sub-moment-arrow.in').count(),2);assert.equal(await page.locator('.sub-moment-arrow.out').count(),2);
 assert.match(await page.locator('.sub-moment-team').first().getAttribute('aria-label'),/Arsenal/);
 assert.equal(await page.locator('.sub-moment-face').count(),4);
 assert.equal(await page.locator('.sub-moment-team header img').count(),2);
 // The full three-per-team presentation fits the actual small stadium pitch.
 await page.evaluate(()=>{closeMatchEditor();state.match.presentation={kind:'substitution',changes:[{team:'a',players_in:['p12','p13','p14'],players_out:['p1','p2','p3']},{team:'b',players_in:['q12','q13','q14'],players_out:['q1','q2','q3']}]};document.querySelector('main').innerHTML=`<div class="match-centre">${matchStadium(state.match)}</div>`});
 const fits=await page.locator('.sub-moment-card').evaluate(el=>({height:el.clientHeight,content:el.scrollHeight}));assert.ok(fits.content<=fits.height+1,`popup overflows: ${JSON.stringify(fits)}`);
 console.log(`${width}px editor: sticky footer, drag, ratings, badges, grouped popup; 32×32 palette contrast min ${palette.min.toFixed(2)}`);
 await page.close();
}
await browser.close();
