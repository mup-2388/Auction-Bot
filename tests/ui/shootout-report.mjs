// CHROMIUM_PATH=/path/to/chromium node tests/ui/shootout-report.mjs
import {chromium} from 'playwright-core';
import fs from 'node:fs';import path from 'node:path';import {fileURLToPath} from 'node:url';import assert from 'node:assert/strict';
const root=path.resolve(path.dirname(fileURLToPath(import.meta.url)),'../..');
const html=fs.readFileSync(root+'/static/index.html','utf8').replace('<head>','<head><base href="http://ui-test.local/">').replace(/<script[^>]+><\/script>/g,'').replace(/<link rel="stylesheet"[^>]+>/,`<style>${fs.readFileSync(root+'/static/style.css','utf8')}</style>`);
let source=fs.readFileSync(root+'/static/app.js','utf8');source=source.slice(0,source.indexOf('(async()=>{try{[me,window.formations'));
const browser=await chromium.launch({executablePath:process.env.CHROMIUM_PATH,args:['--no-sandbox']});
try{for(const [width,height,mobile] of [[1440,900,false],[390,844,true],[320,568,true]]){
 const p=await browser.newPage({viewport:{width,height},isMobile:mobile,hasTouch:mobile});const errors=[];p.on('pageerror',e=>errors.push(e.message));
 await p.route('http://ui-test.local/assets/**',route=>{const file=root+'/static'+new URL(route.request().url()).pathname;fs.existsSync(file)?route.fulfill({path:file}):route.abort()});
 await p.setContent(html);await p.addScriptTag({content:fs.readFileSync(root+'/static/rework.js','utf8')});await p.addScriptTag({content:source});
 await p.evaluate(()=>{
  const managers={a:{id:'a',name:'Manager A',club:'Fulham',players:[],lineup:[]},b:{id:'b',name:'Manager B',club:'Dortmund',players:[],lineup:[]}};
  const fixture={id:'f',home:'a',away:'b',stage:'Knockout',round:1,status:'finished',winner:'b',home_goals:0,away_goals:0};
  const names=['Samuel Eto’o','Diego Forlán','Miroslav Klose','Serhou Guirassy','Yaya Touré','Nico Williams','Bukayo Saka','Hakan Çalhanoğlu','Socrates'];names.forEach((name,i)=>cache.set('p'+i,{id:'p'+i,name,position:'—',ovr:90,face:''}));
  const kicks=names.map((_,i)=>({team:i%2?'a':'b',player:'p'+i,outcome:i===3?'saved':'goal'}));
  const so={status:'complete',score:[3,5],kicks,phase:'complete',winner:'b'};
  const m={id:'m',fixture_id:'f',home:'a',away:'b',score:[0,0],minute:120,clock_label:'120',clock:{half:4},status:'finished',speed:1,shootout:so,events:[],stats:{a:{},b:{}},lineups:{a:[],b:[]},formations:{a:'4-3-3',b:'4-3-3'},bench:{a:[],b:[]},subs:{a:0,b:0},pending:{}};
  state={version:1,managers,fixtures:[fixture],sold:[],unsold:[],queue:[],match:m};me={user:null,is_admin:false};page='fixtures';window.formations={};postMatch=m;postMatchMode='historical';drawPostMatch();
 });
 assert.match(await p.locator('.post-score-number').innerText(),/0\s*–\s*0/);
 assert.equal((await p.locator('.post-penalty-score').innerText()).trim(),'Pen: 3 – 5');
 assert.equal(await p.locator('.penalty-kick').count(),9);assert.equal(await p.locator('.penalty-dot.scored').count(),8);assert.equal(await p.locator('.penalty-dot.missed').count(),1);assert.equal(await p.locator('.penalty-dot.pending').count(),1);
 assert(await p.evaluate(()=>[...document.querySelectorAll('.penalty-series-side')].every(side=>new Set([...side.querySelectorAll('.penalty-dot')].map(dot=>Math.round(dot.getBoundingClientRect().top))).size===1)),'five kicks per side remain in a single row');
 assert.match(await p.locator('.penalty-series-side.home .penalty-dot.pending').getAttribute('aria-label'),/5: not taken/);
 assert.equal(await p.locator('.penalty-kick.away').count(),5);assert.equal(await p.locator('.penalty-kick.home').count(),4);
 assert.match(await p.locator('.penalty-kick').first().getAttribute('aria-label'),/Dortmund.*Eto’o.*Scored.*0–1/);
 assert.match(await p.locator('.penalty-kick').nth(3).getAttribute('aria-label'),/Guirassy.*Saved.*1–2/);
 assert.match(await p.locator('.penalty-kick').last().getAttribute('aria-label'),/Socrates.*3–5/);
 const goalsBefore=await p.evaluate(()=>{let g=document.querySelector('.post-goals'),s=document.querySelector('.shootout-report');return !!(g.compareDocumentPosition(s)&Node.DOCUMENT_POSITION_FOLLOWING)});assert(goalsBefore);
 assert(await p.evaluate(()=>document.documentElement.scrollWidth<=document.documentElement.clientWidth));
 assert(await p.evaluate(()=>{const el=document.querySelector('.post-match-card');return el.scrollWidth<=el.clientWidth}));
 if(process.env.SHOOTOUT_SCREENSHOTS){await p.waitForTimeout(300);await p.locator('.post-match-card').evaluate(el=>el.scrollTop=0);await p.screenshot({path:`${process.env.SHOOTOUT_SCREENSHOTS}/shootout-${width}.png`})}
 const close=p.locator('[data-report-close]').first(),beforeClose=await close.boundingBox();
 await p.locator('.post-match-card').evaluate(el=>el.scrollTop=400);const afterClose=await close.boundingBox();
 assert(Math.abs(afterClose.y-beforeClose.y)<2,'close control remains visible while the long shootout scrolls');
 // Sudden death is shown in recorded order, with additional numbered kicks.
 await p.evaluate(()=>{const m=postMatch;m.shootout.kicks=Array.from({length:14},(_,i)=>({team:i%2?'a':'b',player:'p'+(i%9),outcome:i===13?'off_target':'goal'}));m.shootout.score=[6,7];drawPostMatch()});
 assert.equal(await p.locator('.penalty-kick').count(),14);assert.equal(await p.locator('.penalty-series-side.home .penalty-dot').count(),7);assert.equal(await p.locator('.penalty-series-side.away .penalty-dot').count(),7);
 assert.equal((await p.locator('.penalty-kick').last().locator('.penalty-running').innerText()).trim(),'(6 – 7)');
 assert(await p.evaluate(()=>{const el=document.querySelector('.post-match-card');return el.scrollWidth<=el.clientWidth}));
 // Old results and incomplete data are never presented as invented kicks.
 await p.evaluate(()=>{delete postMatch.shootout;drawPostMatch()});assert.equal(await p.locator('.shootout-report').count(),0);assert.equal(await p.locator('.post-penalty-score').count(),0);
 await p.evaluate(()=>{postMatch.shootout={score:[2,1],kicks:[]};drawPostMatch()});assert.match(await p.locator('.shootout-report').innerText(),/details unavailable/i);assert.equal(await p.locator('.penalty-dot').count(),0);
 await p.evaluate(()=>{postMatch.shootout={score:[2,1],kicks:[{team:'a',player:'p1',outcome:'unknown'},{team:'b',player:'p2',outcome:'goal'}]};drawPostMatch()});assert.equal(await p.locator('.penalty-running').count(),0);assert.match(await p.locator('.penalty-kick').first().innerText(),/Result unavailable/);
 await p.evaluate(()=>{postMatch.shootout={status:'complete',score:[2,1],kicks:[{team:'a',player:'p1',outcome:'goal'}]};drawPostMatch()});assert.equal(await p.locator('.penalty-running').count(),0);assert.match(await p.locator('.penalty-unavailable').innerText(),/details may be missing/);assert.match(await p.locator('.penalty-dot.pending').first().getAttribute('aria-label'),/not recorded/);
 // A recorded taker is loaded even if absent from a partial event list.
 const loaded=await p.evaluate(async()=>{
  postMatch.shootout={status:'complete',score:[1,0],kicks:[{team:'a',player:'missing-kicker',outcome:'goal'}]};postMatch.events=[];
  let requests=[];window.fetch=async url=>{requests.push(String(url));return {ok:true,json:async()=>[{id:'missing-kicker',name:'Long Name with a Recorded Player',position:'—',ovr:90,face:''}]}};
  await showFullTime(postMatch,true,'historical');return requests;
 });
 assert(loaded.some(x=>x.includes('missing-kicker')));assert.match(await p.locator('.penalty-kick').innerText(),/Long Name with a Recorded Player/);
 assert(await p.evaluate(()=>{const el=document.querySelector('.post-match-card');return el.scrollWidth<=el.clientWidth}));
 assert.deepEqual(errors,[]);console.log(`${width}px: shootout score, kick order, sudden death and unavailable history passed`);await p.close();
}}finally{await browser.close()}
