// Browser regression: CHROMIUM_PATH=/path/to/chromium npm run test:history
import { chromium } from 'playwright-core';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import assert from 'node:assert/strict';
const root=path.resolve(path.dirname(fileURLToPath(import.meta.url)),'../..');
const html=fs.readFileSync(root+'/static/index.html','utf8').replace('<head>','<head><base href="http://asset.local/">').replace(/<script[^>]+><\/script>/g,'').replace(/<link rel="stylesheet"[^>]+>/,`<style>${fs.readFileSync(root+'/static/style.css','utf8')}</style>`);
let source=fs.readFileSync(root+'/static/app.js','utf8');source=source.slice(0,source.indexOf('(async()=>{try{[me,window.formations'));
if(!process.env.CHROMIUM_PATH)throw Error('Set CHROMIUM_PATH to an installed Chromium executable');
const args=['--no-sandbox',...(process.env.CHROMIUM_EXTRA_ARGS||'').split(' ').filter(Boolean)];
for(const [width,height,mobile] of [[1440,900,false],[1024,600,false],[390,844,true],[390,600,true],[320,568,true]]){
 const browser=await chromium.launch({executablePath:process.env.CHROMIUM_PATH,args,headless:true});
 const p=await browser.newPage({viewport:{width,height},isMobile:mobile,hasTouch:mobile,deviceScaleFactor:2});
 await p.route('http://asset.local/assets/**',async route=>{const pathname=decodeURIComponent(new URL(route.request().url()).pathname);const asset=path.join(root,'static',pathname);if(fs.existsSync(asset)&&fs.statSync(asset).isFile())await route.fulfill({path:asset,contentType:asset.endsWith('.svg')?'image/svg+xml':'image/png'});else await route.abort()});
 await p.setContent(html);await p.addScriptTag({content:fs.readFileSync(root+'/static/rework.js','utf8')});await p.addScriptTag({content:source});
 await p.evaluate(()=>{
  state={version:1,managers:{a:{id:'a',club:'Real Madrid',players:[]},b:{id:'b',club:'Tottenham Hotspur',players:[]}},fixtures:[{id:'f',round:1,stage:'League'}],sold:[],unsold:[],queue:[],match:null};me={user:{id:'a'},is_admin:false};
  for(let i=0;i<36;i++)cache.set('p'+i,{id:'p'+i,name:'Player '+i,position:'CF',ovr:85,all_stats:{Finishing:85},position_ratings:{CF:2},skills:[]});
  cache.get('p1').name='Erling Haaland';cache.get('p2').name='Steven Gerrard';
  window.formations={'4-3-3':{rows:[{y:.83,slots:[{pos:'GK',x:.5}]},{y:.67,slots:[.12,.36,.64,.88].map(x=>({pos:'CB',x}))},{y:.36,slots:[.25,.5,.75].map(x=>({pos:'CM',x}))},{y:.04,slots:[.14,.5,.86].map(x=>({pos:'CF',x}))}]}};
  const rows=Array.from({length:16},(_,i)=>({player:'p'+i,starter:i<11,rating:7.1,events:{goals:i===6?1:0,shots:1}}));
  window.report={id:'m',fixture_id:'f',home:'a',away:'b',score:[1,0],formations:{a:'4-3-3',b:'4-3-3'},starting_lineups:{a:Array.from({length:11},(_,i)=>'p'+i),b:Array.from({length:11},(_,i)=>'p'+(i+16))},starting_bench:{a:Array.from({length:5},(_,i)=>'p'+(i+11)),b:Array.from({length:5},(_,i)=>'p'+(i+27))},events:[...Array.from({length:12},(_,i)=>({type:'goal',team:'a',player:'p0',minute:i,text:'Goal '+i})),...Array.from({length:40},(_,i)=>({type:'pass',minute:i,text:'Match event '+i}))],stats:{a:{},b:{}},ratings:{a:rows,b:Array.from({length:11},(_,i)=>({player:'p'+(i+16),starter:true,rating:6.5,events:{}}))},performance_model:2};
 });
 await p.evaluate(()=>{report.events.unshift({type:'yellow_card',team:'a',player:'p0',minute:3},{type:'red_card',team:'b',player:'p16',minute:8},{type:'goal',team:'b',player:'p16',minute:15});return showFullTime(window.report,true)});
 const scoreLayout=await p.evaluate(()=>{const goals=[...document.querySelectorAll('.post-goal')],cards=[...document.querySelectorAll('.post-card-event')];return {lowestGoal:Math.max(...goals.map(e=>e.getBoundingClientRect().bottom)),highestCard:Math.min(...cards.map(e=>e.getBoundingClientRect().top)),goalColor:getComputedStyle(goals[0].querySelector('strong')).color,cardColor:getComputedStyle(cards[0]).color,cardFont:getComputedStyle(cards[0]).fontFamily,goalFont:getComputedStyle(goals[0].querySelector('strong')).fontFamily,homeCards:document.querySelectorAll('.post-bookings-grid>div:first-child .post-card-event').length,awayCards:document.querySelectorAll('.post-bookings-grid>div:last-child .post-card-event').length}});
 assert(scoreLayout.highestCard>=scoreLayout.lowestGoal,`${width}: bookings must sit below both goal columns`);assert.equal(scoreLayout.homeCards,1);assert.equal(scoreLayout.awayCards,1);assert(scoreLayout.cardColor!==scoreLayout.goalColor&&scoreLayout.cardFont!==scoreLayout.goalFont,`${width}: bookings should be visually distinct`);
 assert.equal(await p.evaluate(()=>document.querySelector('.post-match-card').scrollTop),0,`${width}: report must open at top`);
 assert.equal(await p.evaluate(()=>document.activeElement.className),'post-match-card');
 assert.equal(await p.locator('.report-pitch-player').count(),22);
 assert.equal(await p.locator('.report-pitch-player[data-post-player="p1"] .report-pitch-name').textContent(),'Haaland');assert((await p.locator('.report-pitch-player[data-post-player="p1"]').getAttribute('aria-label')).includes('Erling Haaland'));
 assert.equal(await p.locator('.report-pitch-team img').count(),2);await p.locator('.report-pitch-team img').first().evaluate(el=>el.decode());
 const averages=await p.locator('.report-team-average').allTextContents();assert.deepEqual(averages,['7.1','6.5']);
 const gradeStyles=await p.evaluate(()=>{const container=document.createElement('div');container.className='report-pitch-team';document.body.appendChild(container);const styles=[5.9,7,8,null].map(rating=>{container.innerHTML=reportTeamHeading({ratings:{a:rating===null?[]:[{rating}]},formations:{}},'a','home')+reportRatingBadge({rating});const team=container.querySelector('.report-team-average .post-rating'),player=container.lastElementChild;return {team:getComputedStyle(team).backgroundColor,player:getComputedStyle(player).backgroundColor}});container.remove();return styles});
 for(const grade of gradeStyles)assert.equal(grade.team,grade.player,`${width}: team ratings should use the player rating colors`);
 assert.equal(new Set(gradeStyles.map(x=>x.team)).size,4,`${width}: low, normal, excellent and unavailable ratings need distinct colors`);
 if(width<=700)assert(await p.evaluate(()=>{const p=document.querySelector('.report-pitch');return p.clientHeight>p.clientWidth&&document.querySelector('[data-post-player="p0"]').getBoundingClientRect().top<document.querySelector('[data-post-player="p16"]').getBoundingClientRect().top}));
 const badges=await p.evaluate(()=>{const face=document.querySelector('[data-post-player="p0"] .report-pitch-avatar'),rating=face.querySelector('.post-rating').getBoundingClientRect(),icons=[...face.querySelectorAll('.report-face-events.goals .report-event-icon')].map(x=>x.getBoundingClientRect());return {n:icons.length,sameColumn:icons.every(r=>Math.abs(r.x-icons[0].x)<1),stacked:icons.length>1&&icons[1].y<icons[0].y&&icons[1].bottom>icons[0].top,visible:(icons[0].y-icons[1].y)/icons[0].height,overlapRating:icons.slice(0,3).some(r=>Math.min(r.right,rating.right)>Math.max(r.left,rating.left)&&Math.min(r.bottom,rating.bottom)>Math.max(r.top,rating.top))}});
 assert(badges.n===12&&badges.sameColumn&&badges.stacked&&badges.visible>=.2&&badges.visible<=.3&&!badges.overlapRating,`${width}: goal indicators should stack at the face without hiding the rating`);
 const dimensions=await p.evaluate(()=>({doc:document.documentElement.scrollWidth,viewport:document.documentElement.clientWidth,pitch:document.querySelector('.report-pitch').scrollWidth,wrap:document.querySelector('.report-pitch-scroll').clientWidth}));
 assert(dimensions.doc<=dimensions.viewport,`${width}: report causes page overflow`);if(width>700)assert(dimensions.pitch>=1100);else assert(dimensions.pitch<=dimensions.wrap+1,`${width}: portrait pitch must fit without horizontal scrolling`);
 await p.evaluate(()=>{const card=document.querySelector('.post-match-card');const player=card.querySelector('[data-post-player="p6"]');player.scrollIntoView({block:'center',inline:'nearest'});player.focus({preventScroll:true})});
 let before=await p.evaluate(()=>({outer:document.querySelector('.post-match-card').scrollTop,pitch:document.querySelector('.report-pitch-scroll').scrollLeft}));
 assert(before.outer>0,`${width}: test needs a scrolled report`);
 // Native click without automation scrolling the ancestor again.
 await p.evaluate(()=>document.querySelector('[data-post-player="p6"]').click());
 let after=await p.evaluate(()=>({outer:document.querySelector('.post-match-card').scrollTop,pitch:document.querySelector('.report-pitch-scroll').scrollLeft,focus:document.activeElement.hasAttribute('data-post-player-done')}));
 assert.equal(after.outer,before.outer,`${width}: opening a player moved the report`);assert.equal(after.pitch,before.pitch);assert(after.focus);
 await p.keyboard.press('Shift+Tab');assert.equal(await p.evaluate(()=>document.activeElement.getAttribute('aria-label')),'Player match statistics');
 await p.keyboard.press('Escape');
 after=await p.evaluate(()=>({outer:document.querySelector('.post-match-card').scrollTop,pitch:document.querySelector('.report-pitch-scroll').scrollLeft,focus:document.activeElement.dataset.postPlayer}));
 assert.equal(after.outer,before.outer,`${width}: closing moved the report`);assert.equal(after.pitch,before.pitch);assert.equal(after.focus,'p6');
 await p.evaluate(()=>document.querySelector('[data-post-player="p6"]').click());
 await p.locator('[data-post-player-nav="next"]').click();assert.equal(await p.locator('#report-player-title').textContent(),'Player 7');
 await p.locator('[data-post-player-done]').click();assert.equal(await p.evaluate(()=>document.activeElement.dataset.postPlayer),'p6');
 assert.equal(await p.evaluate(()=>document.querySelector('.post-match-card').scrollTop),before.outer);
 await p.evaluate(()=>document.querySelector('[data-post-player="p6"]').click());await p.evaluate(()=>document.querySelector('.report-player-overlay').click());assert.equal(await p.locator('.report-player-dialog').count(),0);
 // Switch tabs with native keyboard; all sections use recorded information.
 await p.evaluate(()=>{document.querySelector('[data-report-section="lineups"]').focus({preventScroll:true});document.querySelector('.post-match-card').scrollTop=250});
 before=await p.evaluate(()=>({outer:document.querySelector('.post-match-card').scrollTop}));
 await p.keyboard.press('ArrowRight');assert.equal(await p.locator('[role="tab"][aria-selected="true"]').getAttribute('data-report-section'),'stats');assert.equal(await p.evaluate(()=>document.querySelector('.post-match-card').scrollTop),before.outer);
 await p.keyboard.press('ArrowRight');assert.equal(await p.locator('[role="tab"][aria-selected="true"]').getAttribute('data-report-section'),'commentary');assert.equal(await p.evaluate(()=>document.querySelector('.post-match-card').scrollTop),before.outer);
 await p.evaluate(()=>document.querySelector('.report-commentary-list').scrollTop=100);
 assert(await p.evaluate(()=>document.querySelector('.report-commentary-list').scrollTop>0));
 await p.keyboard.press('ArrowLeft');assert.equal(await p.locator('[role="tab"][aria-selected="true"]').getAttribute('data-report-section'),'stats');
 await p.keyboard.press('ArrowLeft');assert.equal(await p.locator('[role="tab"][aria-selected="true"]').getAttribute('data-report-section'),'lineups');
 // Historical close remains in the same position and clickable while the report scrolls.
 await p.evaluate(async()=>{closeFullTime(false);report.events.unshift({type:'goal',team:'a',player:'p1',assist:'p2',minute:3},{type:'goal',team:'a',player:'p1',assist:'p2',minute:4},{type:'goal',team:'a',player:'p1',assist:'p11',minute:6},{type:'goal',team:'a',player:'p1',assist:'p11',minute:7},{type:'goal',team:'a',player:'p11',minute:8},{type:'goal',team:'a',player:'p11',minute:9});await showFullTime(report,true,'history')});
 // Historical report has a sticky close header. A player's modal must sit
 // above it, not merely have a scrollTop of zero while the photo is obscured.
 await p.evaluate(()=>{const card=document.querySelector('.post-match-card');card.scrollTop=500;document.querySelector('[data-post-player="p6"]').focus({preventScroll:true})});
 const historicalTop=await p.evaluate(()=>document.querySelector('.post-match-card').scrollTop);
 await p.evaluate(()=>document.querySelector('[data-post-player="p6"]').click());
 const checkPlayerTop=async()=>{
  const visible=await p.evaluate(()=>{
   const photo=document.querySelector('.report-player-large'),name=document.querySelector('#report-player-title'),dialog=document.querySelector('.report-player-dialog'),r=photo.getBoundingClientRect(),n=name.getBoundingClientRect();
   const hit=(rect,y)=>document.elementFromPoint(rect.left+rect.width/2,y)?.closest('.report-player-dialog')===dialog;
   const arrows=[...document.querySelectorAll('.report-player-nav')].map(el=>{const box=el.getBoundingClientRect();return hit(box,box.top+box.height/2)});
   return {top:r.top,bottom:r.bottom,nameTop:n.top,nameBottom:n.bottom,screen:innerHeight,photoHit:hit(r,r.top+2)&&hit(r,r.bottom-2),nameHit:hit(n,n.top+n.height/2),arrows,scroll:document.querySelector('.report-player-details').scrollTop};
  });
  assert(visible.top>=0&&visible.bottom<=visible.screen&&visible.nameTop>=0&&visible.nameBottom<=visible.screen&&visible.photoHit&&visible.nameHit&&visible.arrows.every(Boolean)&&visible.scroll===0,`${width}: player photo and name should be fully visible on top: ${JSON.stringify(visible)}`);
 };
 await checkPlayerTop();await p.evaluate(()=>document.querySelector('.report-player-details').scrollTop=200);await p.locator('[data-post-player-nav="next"]').click();await checkPlayerTop();
 await p.locator('[data-post-player-done]').click();assert.equal(await p.evaluate(()=>document.querySelector('.post-match-card').scrollTop),historicalTop,`${width}: historical report moved after closing`);
 const badgeStyle=await p.evaluate(()=>{let a=document.querySelector('[data-post-player="p2"] .report-pitch-avatar .report-event-icon.assist');let boot=a.querySelector('.assist-boot');let others=[...a.parentElement.children];let r=others.map(x=>x.getBoundingClientRect());return {bg:getComputedStyle(a).backgroundColor,border:getComputedStyle(a).borderColor,rotation:getComputedStyle(boot).transform,clip:getComputedStyle(others[0]).clipPath,visible:(r[0].y-r[1].y)/r[0].height}});
 await p.locator('.report-ball').first().evaluate(el=>el.decode());await p.locator('.report-event-icon.assist .assist-boot').first().evaluate(el=>el.decode());
 assert.equal(badgeStyle.bg,'rgb(0, 0, 0)');assert.equal(badgeStyle.clip,'none');assert.equal(await p.locator('.report-face-events .report-event-icon.goal').first().evaluate(el=>getComputedStyle(el).backgroundColor),'rgb(0, 0, 0)');assert.equal(await p.locator('.report-face-events .report-event-icon.goal').first().evaluate(el=>getComputedStyle(el).borderColor),'rgb(119, 119, 119)');assert.equal(await p.locator('.report-face-events .report-event-icon.goal .report-ball').first().evaluate(el=>getComputedStyle(el).filter),'invert(1)');assert.equal(await p.locator('.report-face-events .report-event-icon.goal').first().evaluate(el=>getComputedStyle(el).maskImage),'none');assert(badgeStyle.rotation.startsWith('matrix(0.866')&&badgeStyle.rotation.includes('-0.5'));assert(badgeStyle.visible>=.43&&badgeStyle.visible<=.47);
 const rosterStyle=await p.evaluate(()=>{const badges=[...document.querySelectorAll('[data-post-player="p11"] .report-roster-avatar .report-event-icon.assist')];const r=badges.map(x=>x.getBoundingClientRect());return {rotation:getComputedStyle(badges[0].querySelector('.assist-boot')).transform,visible:(r[0].y-r[1].y)/r[0].height,bg:getComputedStyle(badges[0]).backgroundColor}});assert.equal(rosterStyle.rotation,'none');assert.equal(rosterStyle.bg,'rgb(0, 0, 0)');assert(rosterStyle.visible>=.43&&rosterStyle.visible<=.47);
 for(const selector of ['[data-post-player="p1"] .report-pitch-avatar .report-event-icon.goal','[data-post-player="p11"] .report-roster-avatar .report-event-icon.goal']){
  const visible=await p.locator(selector).evaluateAll(els=>{const r=els.map(el=>el.getBoundingClientRect());return (r[0].y-r[1].y)/r[0].height});assert(visible>=.24&&visible<=.26,`${width}: goal spacing changed`);
 }
 // A rendered pixel comparison verifies the front badge really occludes the
 // older badge; hiding earlier badges must not change the covered centre.
 for(const selector of ['[data-post-player="p2"] .report-pitch-avatar .report-event-icon.assist','[data-post-player="p1"] .report-pitch-avatar .report-event-icon.goal','[data-post-player="p11"] .report-roster-avatar .report-event-icon.assist','[data-post-player="p11"] .report-roster-avatar .report-event-icon.goal']){
  const badges=p.locator(selector);const front=badges.last();await front.scrollIntoViewIfNeeded();const rect=await front.boundingBox();
  const clip={x:rect.x+rect.width*.25,y:rect.y+rect.height*.25,width:Math.max(1,rect.width*.50),height:Math.max(1,rect.height*.50)};
  const withStack=await p.screenshot({clip});await badges.evaluateAll(els=>els.slice(0,-1).forEach(el=>el.style.visibility='hidden'));
  const withoutOlder=await p.screenshot({clip});await badges.evaluateAll(els=>els.slice(0,-1).forEach(el=>el.style.visibility=''));
  assert(withStack.equals(withoutOlder),`${width}: a covered badge leaked through ${selector}`);
 }
 await p.evaluate(()=>document.querySelector('.post-match-card').scrollTop=0);
 const closeBefore=await p.locator('.report-close').boundingBox();await p.evaluate(()=>document.querySelector('.post-match-card').scrollTop=450);const closeAfter=await p.locator('.report-close').boundingBox();
 assert(Math.abs(closeAfter.y-closeBefore.y)<1&&Math.abs(closeAfter.x-closeBefore.x)<1,`${width}: report close should stay fixed while scrolling`);
 assert(await p.evaluate(()=>{const r=document.querySelector('.report-close').getBoundingClientRect();return document.elementFromPoint(r.left+r.width/2,r.top+r.height/2)?.closest('.report-close')!==null}),`${width}: close should remain clickable`);
 if(width===390||width===1440){await p.evaluate(()=>{document.querySelector('.post-match-card').scrollTop=230;document.querySelector('.report-pitch-scroll').scrollLeft=0});await p.screenshot({path:`/home/user/report-lineup-${width}.png`});}
 await p.locator('.report-close').click();assert.equal(await p.locator('#fulltime-notice.visible').count(),0);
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
 assert.deepEqual(await p.locator('.profile-history-summary strong').allTextContents(),['3','2','1','2','—','9.30','0','0']);
 assert((await p.locator('.profile-history-summary').textContent()).includes('1/2 complete'));
 assert((await p.locator('.profile-recorded-contributions').textContent()).includes('Goals · incomplete'));
 assert(await p.evaluate(()=>document.documentElement.scrollWidth<=document.documentElement.clientWidth),`${width}: partial coverage overflows`);

 await p.evaluate(()=>{profileSelectedMatch=null;profileHistory=[
  {fixture_id:'full',round:3,stage:'League',home:'a',away:'b',team:'a',score:[2,0],rating:{starter:true,rating:8,events:{goals:1,yellow_cards:1}},performance_model:2,appearance:{started:true,minutes:90}},
  {fixture_id:'off',round:2,stage:'League',home:'a',away:'b',team:'a',score:[1,0],rating:{starter:true,rating:7,events:{}},performance_model:2,appearance:{started:true,minutes:68}},
  {fixture_id:'on',round:1,stage:'League',home:'b',away:'a',team:'a',score:[0,0],rating:{starter:false,rating:6.5,events:{assists:1,red_cards:1}},performance_model:2,appearance:{started:false,minutes:22}}
 ];render()});
 assert.deepEqual(await p.locator('.profile-history-summary strong').allTextContents(),['1','1','2','3','180','7.17','1','1']);
 for(const [fixture,minutes] of [['full','90′'],['off','68′'],['on','22′']]){
  const row=p.locator(`[data-profile-match="${fixture}"]`);assert((await row.textContent()).includes(minutes));assert(!(await row.textContent()).includes('STARTER'));
 }
 const crest=await p.locator('.profile-match-crest').first().evaluate(el=>({bg:getComputedStyle(el).backgroundColor,radius:getComputedStyle(el).borderRadius}));
 assert.equal(crest.bg,'rgba(0, 0, 0, 0)');assert.equal(crest.radius,'0px');
 await p.locator('[data-profile-match="on"]').click();assert((await p.locator('.profile-match-detail').textContent()).includes('22′ PLAYED'));
 assert(await p.evaluate(()=>document.documentElement.scrollWidth<=document.documentElement.clientWidth),`${width}: stats summary overflows`);
 if(width===390)await p.screenshot({path:'/home/user/history-mobile.png',fullPage:true});
 console.log(`${width}x${height}: report, sections, nested scroll, focus and profile history passed`);
 await browser.close();
}
