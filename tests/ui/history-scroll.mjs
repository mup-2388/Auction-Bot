// Browser regression: CHROMIUM_PATH=/path/to/chromium npm run test:history
import { chromium } from 'playwright-core';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import assert from 'node:assert/strict';
const root=path.resolve(path.dirname(fileURLToPath(import.meta.url)),'../..');
const html=fs.readFileSync(root+'/static/index.html','utf8').replace(/<script[^>]+><\/script>/g,'').replace(/<link rel="stylesheet"[^>]+>/,`<style>${fs.readFileSync(root+'/static/style.css','utf8')}</style>`);
let source=fs.readFileSync(root+'/static/app.js','utf8');source=source.slice(0,source.indexOf('(async()=>{try{[me,window.formations'));
if(!process.env.CHROMIUM_PATH)throw Error('Set CHROMIUM_PATH to an installed Chromium executable');
const args=['--no-sandbox',...(process.env.CHROMIUM_EXTRA_ARGS||'').split(' ').filter(Boolean)];
for(const [width,height,mobile] of [[1440,900,false],[390,844,true],[320,568,true]]){
 const browser=await chromium.launch({executablePath:process.env.CHROMIUM_PATH,args,headless:true});
 const p=await browser.newPage({viewport:{width,height},isMobile:mobile,hasTouch:mobile,deviceScaleFactor:2});
 await p.setContent(html);await p.addScriptTag({content:fs.readFileSync(root+'/static/rework.js','utf8')});await p.addScriptTag({content:source});
 await p.evaluate(()=>{
  state={version:1,managers:{a:{id:'a',club:'Real Madrid',players:[]},b:{id:'b',club:'Tottenham Hotspur',players:[]}},fixtures:[{id:'f',round:1,stage:'League'}],sold:[],unsold:[],queue:[],match:null};me={user:{id:'a'},is_admin:false};
  for(let i=0;i<16;i++)cache.set('p'+i,{id:'p'+i,name:'Player '+i,position:'CF',ovr:85,all_stats:{Finishing:85},position_ratings:{CF:2},skills:[]});
  const rows=Array.from({length:16},(_,i)=>({player:'p'+i,starter:i<11,rating:7.1,events:{goals:i===6?1:0,shots:1}}));
  window.report={id:'m',fixture_id:'f',home:'a',away:'b',score:[1,0],events:[...Array.from({length:12},(_,i)=>({type:'goal',team:'a',player:'p0',minute:i,text:'Goal '+i})),...Array.from({length:40},(_,i)=>({type:'pass',minute:i,text:'Match event '+i}))],stats:{a:{},b:{}},ratings:{a:rows,b:rows},performance_model:2};
 });
 await p.evaluate(()=>showFullTime(window.report,true));
 assert.equal(await p.evaluate(()=>document.querySelector('.post-match-card').scrollTop),0,`${width}: report must open at top`);
 assert.equal(await p.evaluate(()=>document.activeElement.className),'post-match-card');
 await p.evaluate(()=>{const box=document.querySelector('.post-match-card');const timeline=box.querySelector('.post-timeline');timeline.open=true;timeline.querySelector('div').scrollTop=80;box.scrollTop=box.querySelector('.post-team-tabs').getBoundingClientRect().top-box.getBoundingClientRect().top+box.scrollTop-60;box.querySelector('.post-player-list').scrollTop=130});
 let before=await p.evaluate(()=>({outer:document.querySelector('.post-match-card').scrollTop,inner:document.querySelector('.post-player-list').scrollTop,timeline:document.querySelector('.post-timeline>div').scrollTop}));
 assert(before.outer>0&&before.inner>0&&before.timeline>0,`${width}: test needs real scrollable content ${JSON.stringify(before)}`);
 // The item is visible in the scrolled list. Browser click additionally exercises focus behavior.
 await p.locator('[data-post-player="p6"]').click();
 let after=await p.evaluate(()=>({outer:document.querySelector('.post-match-card').scrollTop,open:document.querySelector('.post-timeline').open,timeline:document.querySelector('.post-timeline>div').scrollTop,focus:document.activeElement.hasAttribute('data-post-player-back')}));
 assert.equal(after.outer,before.outer,`${width}: opening a player moved the report`);assert(after.open&&after.focus);assert.equal(after.timeline,before.timeline);
 await p.locator('[data-post-player-back]').click();
 after=await p.evaluate(()=>({outer:document.querySelector('.post-match-card').scrollTop,inner:document.querySelector('.post-player-list').scrollTop,focus:document.activeElement.dataset.postPlayer}));
 assert.equal(after.outer,before.outer,`${width}: back moved the report`);assert.equal(after.inner,before.inner);assert.equal(after.focus,'p6');
 await p.locator('[data-report-team="b"]').click();
 assert.equal(await p.evaluate(()=>document.querySelector('.post-match-card').scrollTop),before.outer,`${width}: switching team moved the report`);
 assert(await p.evaluate(()=>document.querySelector('.post-timeline').open));
 await p.locator('[data-report-team="a"]').click();assert.equal(await p.evaluate(()=>document.querySelector('.post-player-list').scrollTop),before.inner);
 // The timeline summary participates in the modal's keyboard loop.
 await p.evaluate(()=>document.querySelector('.post-timeline summary').focus({preventScroll:true}));
 await p.keyboard.press('Tab');assert.equal(await p.evaluate(()=>document.activeElement.getAttribute('aria-label')),'Match timeline events');
 await p.keyboard.press('Tab');assert.equal(await p.evaluate(()=>document.activeElement.id),'post-match-next');
 await p.evaluate(()=>{
  closeFullTime(false);page='detail';detailId='p0';profileHistoryStatus='ready';profileSelectedMatch=null;
  profileHistory=Array.from({length:18},(_,i)=>({fixture_id:'f'+i,round:18-i,stage:'League',home:i%2?'b':'a',away:i%2?'a':'b',team:'a',score:[2,1],rating:{starter:true,rating:7.2,events:{goals:1,assists:1}},performance_model:2}));render();
  document.documentElement.style.scrollBehavior='auto';const panel=document.querySelector('.profile-history');window.scrollTo(0,panel.getBoundingClientRect().top+window.scrollY-60);document.querySelector('.profile-match-list').scrollTop=280;
 });
 before=await p.evaluate(()=>({outer:window.scrollY,inner:document.querySelector('.profile-match-list').scrollTop}));
 assert(before.outer>0&&before.inner>0,`${width}: profile must be scrolled ${JSON.stringify(before)}`);
 // Native click without automation's scroll-into-view; the tested control is in the visible list.
 await p.evaluate(()=>document.querySelector('[data-profile-match="f5"]').click());
 after=await p.evaluate(()=>({outer:window.scrollY,inner:document.querySelector('.profile-match-list').scrollTop,focus:document.activeElement.dataset.profileMatch,expanded:document.querySelector('[data-profile-match="f5"]').getAttribute('aria-expanded')}));
 assert.equal(after.outer,before.outer,`${width}: opening history moved page`);assert.equal(after.inner,before.inner);assert.equal(after.focus,'f5');assert.equal(after.expanded,'true');
 await p.evaluate(()=>render());
 after=await p.evaluate(()=>({outer:window.scrollY,inner:document.querySelector('.profile-match-list').scrollTop,focus:document.activeElement.dataset.profileMatch,expanded:document.querySelector('[data-profile-match="f5"]').getAttribute('aria-expanded')}));
 assert.equal(after.outer,before.outer,`${width}: background render moved page`);assert.equal(after.inner,before.inner);assert.equal(after.focus,'f5');assert.equal(after.expanded,'true');
 assert.equal(await p.locator('.profile-match-detail').count(),1);assert((await p.locator('.profile-match-detail').textContent()).includes('Goals'));
 await p.evaluate(()=>document.querySelector('[data-profile-match="f5"]').click());
 after=await p.evaluate(()=>({outer:window.scrollY,inner:document.querySelector('.profile-match-list').scrollTop,expanded:document.querySelector('[data-profile-match="f5"]').getAttribute('aria-expanded')}));
 assert.equal(after.outer,before.outer);assert.equal(after.inner,before.inner);assert.equal(after.expanded,'false');
 assert(await p.evaluate(()=>document.documentElement.scrollWidth<=document.documentElement.clientWidth),`${width}: horizontal overflow`);
 assert(await p.evaluate(()=>[...document.querySelectorAll('.profile-match-row')].every(el=>el.scrollWidth<=el.clientWidth)),`${width}: match row overflows`);
 await p.evaluate(()=>{profileSelectedMatch='older';profileHistory=[
  {fixture_id:'newer',round:2,stage:'League',home:'a',away:'b',team:'a',score:[1,0],rating:{starter:true,rating:9.3,events:{goals:1,assists:2}},performance_model:2,contributions:{goals:{value:1,complete:true},assists:{value:2,complete:true}}},
  {fixture_id:'older',round:1,stage:'League',home:'b',away:'a',team:'a',score:[1,2],rating:null,contributions:{goals:{value:2,complete:false},assists:{value:null,complete:false}}}
 ];render()});
 assert.deepEqual(await p.locator('.profile-history-summary strong').allTextContents(),['2','3','2','9.3']);
 assert((await p.locator('.profile-history-summary').textContent()).includes('1/2 COMPLETE'));
 assert((await p.locator('.profile-recorded-contributions').textContent()).includes('Goals · incomplete'));
 assert(await p.evaluate(()=>document.documentElement.scrollWidth<=document.documentElement.clientWidth),`${width}: partial coverage overflows`);

 if(width===390)await p.screenshot({path:'/home/user/history-mobile.png',fullPage:true});
 console.log(`${width}x${height}: report, timeline, nested scroll, focus and profile history passed`);
 await browser.close();
}
