// CHROMIUM_PATH=/path/to/chromium node tests/ui/missed-penalty.mjs
import {chromium} from 'playwright-core';
import {execFileSync} from 'node:child_process';
import fs from 'node:fs';
import path from 'node:path';
import {fileURLToPath} from 'node:url';
import assert from 'node:assert/strict';
const root=path.resolve(path.dirname(fileURLToPath(import.meta.url)),'../..');
const forms=JSON.parse(execFileSync('python3',['-c','import json; from app.formations import FORMATIONS; print(json.dumps(FORMATIONS))'],{cwd:root,encoding:'utf8'}));
const html=fs.readFileSync(root+'/static/index.html','utf8').replace(/<script[^>]+><\/script>/g,'').replace(/<link rel="stylesheet"[^>]+>/,`<style>${fs.readFileSync(root+'/static/style.css','utf8')}</style>`);
let source=fs.readFileSync(root+'/static/app.js','utf8');source=source.slice(0,source.indexOf('(async()=>{try{[me,window.formations'));
const browser=await chromium.launch({executablePath:process.env.CHROMIUM_PATH,args:['--no-sandbox'],headless:true});
try{
 for(const width of [1440,390,320]){
  const p=await browser.newPage({viewport:{width,height:900}});
  await p.route('http://local.test/assets/icons/missed-penalty.svg',route=>route.fulfill({status:200,contentType:'image/svg+xml',body:fs.readFileSync(root+'/static/assets/icons/missed-penalty.svg')}));
  await p.setContent('<base href="http://local.test/">'+html);await p.addScriptTag({content:fs.readFileSync(root+'/static/rework.js','utf8')});await p.addScriptTag({content:source});
  await p.evaluate(async forms=>{
   window.formations=forms;state={version:1,managers:{a:{id:'a',club:'Home',players:[]},b:{id:'b',club:'Away',players:[]}},fixtures:[{id:'f'}],sold:[],unsold:[],queue:[],match:null};me={user:null,is_admin:false};
   const a=Array.from({length:11},(_,i)=>`a${i}`),b=Array.from({length:11},(_,i)=>`b${i}`);
   for(const id of [...a,...b,'sub'])cache.set(id,{id,name:'Player '+id,position:'CM'});
   const events=[{type:'goal',team:'a',player:'a1',minute:10},
    {type:'shot',team:'a',player:'a1',set_piece:'penalty',outcome:'saved',minute:20},
    {type:'shot',team:'a',player:'a1',set_piece:'penalty',outcome:'out',minute:45,minute_label:'45+2'},
    {type:'shot',team:'a',player:'sub',set_piece:'penalty',outcome:'blocked',minute:80}];
   await showFullTime({id:'m',fixture_id:'f',home:'a',away:'b',score:[1,0],formations:{a:'4-3-3',b:'4-3-3'},starting_lineups:{a,b},starting_bench:{a:['sub'],b:[]},events,ratings:{a:[{player:'a1',rating:7,events:{missed_penalties:2}},{player:'sub',starter:false,rating:6,events:{missed_penalties:1}}],b:[]},stats:{a:{},b:{}}},true);
  },forms);
  const starter=p.locator('.report-pitch-player[data-post-player="a1"]');
  assert.equal(await starter.locator('.missed_penalty').count(),2);
  assert.equal(await starter.locator('.goal').count(),1);
  await starter.locator('.report-missed-ball').first().evaluate(el=>new Promise((resolve,reject)=>{if(el.complete){el.naturalWidth?resolve():reject(Error('SVG failed to load'));return}el.onload=resolve;el.onerror=()=>reject(Error('SVG failed to load'))}));
  assert.match(await starter.getAttribute('aria-label'),/Missed penalty 45\+2′/);
  assert.equal(await p.locator('.report-roster-player[data-post-player="sub"] .missed_penalty').count(),1);
  const measures=await starter.locator('.missed_penalty').evaluateAll(nodes=>nodes.map(n=>({w:n.getBoundingClientRect().width,h:n.getBoundingClientRect().height,background:getComputedStyle(n).backgroundColor})));
  for(const r of measures){assert(r.w>=16&&r.h>=16);assert.equal(r.background,'rgb(0, 0, 0)')}
  assert.equal(await p.locator('.post-match-card').evaluate(el=>el.scrollWidth<=el.clientWidth+1),true,`no horizontal overflow at ${width}px`);
  console.log(`${width}px: starter and substitute missed penalties visible and accessible`);
  await p.close();
 }
}finally{await browser.close()}
