// CHROMIUM_PATH=/path/to/chromium node tests/ui/shootout.mjs
import {chromium} from 'playwright-core';
import fs from 'node:fs';import path from 'node:path';import {fileURLToPath} from 'node:url';import assert from 'node:assert/strict';
const root=path.resolve(path.dirname(fileURLToPath(import.meta.url)),'../..');
const html=fs.readFileSync(root+'/static/index.html','utf8').replace(/<script[^>]+><\/script>/g,'').replace(/<link rel="stylesheet"[^>]+>/,`<style>${fs.readFileSync(root+'/static/style.css','utf8')}</style>`);
let source=fs.readFileSync(root+'/static/app.js','utf8');source=source.slice(0,source.indexOf('(async()=>{try{[me,window.formations'));
const browser=await chromium.launch({executablePath:process.env.CHROMIUM_PATH,args:['--no-sandbox']});
try{for(const [width,height] of [[1440,900],[390,844],[320,568]]){
 const p=await browser.newPage({viewport:{width,height}});const errors=[];p.on('pageerror',e=>errors.push(e.message));
 await p.setContent(html);await p.addScriptTag({content:fs.readFileSync(root+'/static/rework.js','utf8')});await p.addScriptTag({content:source});
 await p.evaluate(()=>{
  const managers={a:{id:'a',name:'A',club:'Arsenal',players:[],lineup:[]},b:{id:'b',name:'B',club:'Chelsea',players:[],lineup:[]}};
  const fixture={id:'f',home:'a',away:'b',stage:'Knockout',round:1,status:'live'};
  const so={status:'active',score:[0,0],kicks:[],phase:'setup',current:{team:'a',player:'p1',goalkeeper:'p2'}};
  const m={id:'m',fixture_id:'f',home:'a',away:'b',score:[1,1],minute:120,clock_label:'120',clock:{half:4},status:'live',speed:1,shootout:so,events:[],stats:{a:{},b:{}},lineups:{a:[],b:[]},formations:{a:'4-3-3',b:'4-3-3'},bench:{a:[],b:[]},subs:{a:0,b:0},pending:{}};
  state={version:1,managers,fixtures:[fixture],sold:[],unsold:[],queue:[],match:m};me={user:null,is_admin:false};page='match';window.formations={};render();
 });
 assert.match(await p.evaluate(()=>matchPresentation({...state.match,presentation:{kind:'extra_time_break'}})),/EXTRA TIME/);
 assert.equal(await p.locator('.shootout-panel').count(),1);assert.match(await p.locator('.shootout-heading').innerText(),/to take/i);
 assert.equal(await p.locator('.shootout-mark.pending').count(),10);assert.equal(await p.locator('.shootout-mark.scored').count(),0);
 await p.evaluate(()=>{let so=state.match.shootout;so.kicks.push({team:'a',player:'p1',outcome:'goal'});so.score=[1,0];so.phase='result';patchMatchPage()});
 assert.equal(await p.locator('.shootout-mark.scored').count(),1);assert.match(await p.locator('.shootout-heading').innerText(),/scores/i);
 await p.evaluate(()=>{let m=state.match;m.status='finished';m.shootout.status='complete';m.shootout.winner='a';m.shootout.phase='complete';state.fixtures[0].winner='a';postMatch=m;postMatchMode='historical';drawPostMatch()});
 assert.match(await p.locator('#post-match-heading').innerText(),/ARSENAL WIN ON PENALTIES/i);assert.match(await p.locator('.shootout-report .penalty-kick').first().getAttribute('aria-label'),/scored/i);
 assert.equal(await p.locator('.post-goal').count(),0);assert(await p.evaluate(()=>document.documentElement.scrollWidth<=document.documentElement.clientWidth));
 assert.deepEqual(errors,[]);console.log(`${width}px: staged shootout, score, kick history and report passed`);await p.close();
}}finally{await browser.close()}
