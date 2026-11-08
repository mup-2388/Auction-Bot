// CHROMIUM_PATH=/path/to/chromium node tests/ui/standings.mjs
import {chromium} from 'playwright-core';
import fs from 'node:fs';import path from 'node:path';import {fileURLToPath} from 'node:url';import assert from 'node:assert/strict';
const root=path.resolve(path.dirname(fileURLToPath(import.meta.url)),'../..');
const html=fs.readFileSync(root+'/static/index.html','utf8').replace('<head>', '<head><base href="http://ui-test.local/">').replace(/<script[^>]+><\/script>/g,'').replace(/<link rel="stylesheet"[^>]+>/,`<style>${fs.readFileSync(root+'/static/style.css','utf8')}</style>`);
let source=fs.readFileSync(root+'/static/app.js','utf8');source=source.slice(0,source.indexOf('(async()=>{try{[me,window.formations'));
for(const [width,height,mobile] of [[1440,900,false],[390,844,true],[320,568,true]]){
 const browser=await chromium.launch({executablePath:process.env.CHROMIUM_PATH,args:['--no-sandbox'],headless:true});
 const p=await browser.newPage({viewport:{width,height},isMobile:mobile,hasTouch:mobile,deviceScaleFactor:1});
 await p.route('http://ui-test.local/assets/**',route=>{const asset=new URL(route.request().url()).pathname.replace('/assets/','/static/assets/');route.fulfill({path:root+asset})});
 await p.setContent(html);await p.addScriptTag({content:fs.readFileSync(root+'/static/rework.js','utf8')});await p.addScriptTag({content:source});
 await p.evaluate(()=>{
  const teams=['Arsenal','Chelsea','Liverpool','Real Madrid'];const managers=Object.fromEntries(teams.map((club,i)=>[String(i),{id:String(i),name:'Manager '+i,club,players:[]}]));
  const standings=teams.map((_,i)=>({manager_id:String(i),played:8-i,wins:4-i,draws:i,losses:i,gf:10-i,ga:i,points:12-i*2,form:['W','D','L']}));
  state={version:1,managers,fixtures:[{id:'f',home:'0',away:'1',round:1,stage:'League',status:'scheduled'}],standings,group_tables:{},sold:[],unsold:[],queue:[],match:null,format:'league'};
  me={user:null,is_admin:false};page='standings';competitionView=null;render();
  window.fetch=async url=>({ok:true,json:async()=>String(url).startsWith('/api/leaderboards')?{metrics:{goals:[{player_id:'p1',manager_id:'0',value:3}],assists:[{player_id:'p2',manager_id:'1',value:2}],tackles:[{player_id:'p1',manager_id:'0',value:4}],saves:[{player_id:'p3',manager_id:'2',value:5}]},partial:{saves:true},matches:1}:String(url).includes('/matches')?[]:String(url).startsWith('/api/players/')?{id:String(url).split('/').at(-1),name:'Player '+String(url).split('/').at(-1),position:'CF',ovr:90,all_stats:{},position_ratings:{},skills:[]} : []});
  for(const id of ['p1','p2','p3'])cache.set(id,{id,name:'Player '+id,position:'CF',ovr:90,all_stats:{},position_ratings:{},skills:[]});
 });
 assert.equal(await p.locator('[data-comp-view="bracket"]').count(),0,'league must not expose bracket');
 assert.equal(await p.locator('.standings-table th button').count(),8);
 const ranks=()=>p.locator('.standings-table tbody tr .rank').allTextContents();
 const sort=p.locator('[data-standings-sort="wins"]');await sort.click();assert.deepEqual(await ranks(),['4','3','2','1']);assert.equal(await p.locator('th:has([data-standings-sort="wins"])').getAttribute('aria-sort'),'ascending');
 await p.locator('[data-standings-sort="wins"]').click();assert.deepEqual(await ranks(),['1','2','3','4']);
 await p.locator('[data-standings-sort="wins"]').click();assert.deepEqual(await ranks(),['1','2','3','4']);assert.equal(await p.locator('th:has([data-standings-sort="points"])').getAttribute('aria-sort'),'descending');
 await p.evaluate(()=>render());assert.equal(await p.evaluate(()=>document.activeElement.dataset.standingsSort),'wins','sort focus survives state rendering');
 if(width<500){const wrap=p.locator('.standings-scroll');assert(await wrap.evaluate(el=>el.scrollWidth>el.clientWidth));await wrap.evaluate(el=>el.scrollLeft=0);const box=await wrap.boundingBox();await p.mouse.move(box.x+box.width-20,box.y+85);await p.mouse.down();await p.mouse.move(box.x+20,box.y+85,{steps:8});await p.mouse.up();assert(await wrap.evaluate(el=>el.scrollLeft>40),'mouse grab scrolling');const before=await wrap.evaluate(el=>el.scrollLeft);await p.evaluate(()=>render());assert.equal(await p.locator('.standings-scroll').evaluate(el=>el.scrollLeft),before,'horizontal position survives state rendering');}
 await p.locator('[data-page="scorers"]').click();await p.locator('.leaderboard-table').waitFor();assert.equal(await p.locator('.leaderboard-filter').count(),4);assert.equal(await p.locator('.leaderboard-table .team-cell img').count(),1);
 const expectedIcons={goals:'/assets/icons/soccer-ball-77569.svg',assists:'/assets/icons/soccer-shoe-134061.svg',tackles:'/assets/icons/flaticon-player-14241364.png',saves:'/assets/icons/flaticon-goalie-8011541.png'};
 for(const [metric,src] of Object.entries(expectedIcons)){
  const button=p.locator(`[data-metric="${metric}"]`),icon=button.locator('.leaderboard-icon img');
  assert.equal(await icon.getAttribute('src'),src);
  assert.equal(await icon.getAttribute('alt'),'');assert(await button.getAttribute('aria-label'));assert(fs.existsSync(`${root}/static${src}`));
  await icon.evaluate(el=>el.decode());assert(await icon.evaluate(el=>el.naturalWidth>0),`${metric}: local image must load`);
 }
 const lineupIcons=await p.evaluate(()=>({goal:reportEventIcon({kind:'goal',label:'Goal'}),assist:reportEventIcon({kind:'assist',label:'Assist'})}));
 assert(lineupIcons.goal.includes(expectedIcons.goals));assert(lineupIcons.assist.includes(expectedIcons.assists));
 assert.equal(await p.locator('.leaderboard-credits').count(),0);
 const geometry=await p.evaluate(()=>{const r=document.querySelector('.leaderboard-controls').getBoundingClientRect(),f=document.querySelector('.leaderboard-filters').getBoundingClientRect(),b=document.querySelector('[data-leaderboard-back]').getBoundingClientRect();return {offset:Math.abs((r.left+r.right-f.left-f.right)/2),overlap:f.left<b.right&&f.right>b.left&&f.top<b.bottom&&f.bottom>b.top}});
 assert(geometry.offset<1,`${width}: icons must be centered`);assert(!geometry.overlap,`${width}: icons must not overlap back button`);
 for(const [metric,fallback] of [['tackles','/assets/icons/tackle.svg'],['saves','/assets/icons/penalty-save.svg']]){
  const icon=p.locator(`[data-metric="${metric}"] img`);await icon.evaluate(el=>el.dispatchEvent(new Event('error')));
  assert.equal(await icon.getAttribute('src'),fallback);assert.equal(await icon.evaluate(el=>getComputedStyle(el).filter),'none');
 }
 await p.evaluate(()=>render());
 for(const metric of ['assists','tackles','saves']){
  await p.locator(`[data-metric="${metric}"]`).click();assert.equal(await p.locator(`[data-metric="${metric}"]`).getAttribute('aria-pressed'),'true');
  if(metric==='tackles'){assert.equal((await p.locator('.leaderboard-table th').last().textContent()).trim(),'Tackles');assert.match(await p.locator('.page-top').innerText(),/win the ball or knock it loose/);}
  if(metric==='saves')assert.match(await p.locator('.leaderboard-note').innerText(),/incomplete/);
  await p.locator('.scorer-player').click();await p.locator('[data-profile-back]').waitFor();assert.match(await p.locator('[data-profile-back]').innerText(),new RegExp(metric.toUpperCase()));
  await p.locator('[data-profile-back]').click();assert.equal(await p.locator(`[data-metric="${metric}"]`).getAttribute('aria-pressed'),'true');
 }
 await p.locator('[data-leaderboard-back]').click();assert.equal(await p.locator('.standings-table').count(),1);
 await p.evaluate(()=>{state.format='knockout';state.fixtures=[{id:'k',home:'0',away:'1',round:1,stage:'Knockout',status:'scheduled'}];competitionView=null;render()});
 assert.equal(await p.locator('.standings-table').count(),0);assert.equal(await p.locator('.bracket-columns').count(),1);assert.equal(await p.locator('[data-comp-view]').count(),0);assert.equal(await p.locator('.top-links [data-standings-label]').textContent(),'Knockout bracket');
 await p.locator('[data-page="scorers"]').click();await p.locator('.leaderboard-table, .empty').first().waitFor();await p.locator('[data-leaderboard-back]').click();assert.equal(await p.locator('.bracket-columns').count(),1);
 await p.evaluate(()=>{state.format='groups';state.group_tables={A:state.standings};state.fixtures=[{id:'g',home:'0',away:'1',round:1,stage:'Group',group:'A',status:'scheduled'}];competitionView=null;render()});
 assert.equal(await p.locator('.standings-table').count(),1);await p.locator('[data-comp-view="bracket"]').click();assert.equal(await p.locator('[data-comp-view="table"]').count(),1);await p.locator('[data-comp-view="table"]').click();
 await p.evaluate(()=>{state.fixtures[0].status='finished';state.fixtures.push({id:'k',home:'0',away:'1',round:2,stage:'Knockout',status:'scheduled'});competitionView=null;render()});
 assert.equal(await p.locator('.bracket-columns').count(),1);await p.locator('[data-comp-view="table"]').click();assert.equal(await p.locator('.standings-table').count(),1);await p.evaluate(()=>render());assert.equal(await p.locator('.standings-table').count(),1,'explicit selection survives render');
 await p.evaluate(()=>{state.format='playoffs';state.group_tables={};state.fixtures=[{id:'l',home:'0',away:'1',round:1,stage:'League',status:'finished'}];competitionView=null;render()});assert.match(await p.locator('.page-top h1').innerText(),/KNOCKOUT BRACKET/);assert.equal(await p.locator('[data-comp-view="table"]').count(),1);
 console.log(`${width}px: sort cycle, scrolling, format navigation, leaderboards and profile return passed`);await browser.close();
}
