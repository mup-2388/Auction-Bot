// CHROMIUM_PATH=/path/to/chromium npm run test:formations --prefix tests/ui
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
if(!process.env.CHROMIUM_PATH)throw Error('Set CHROMIUM_PATH to an installed Chromium executable');
const browser=await chromium.launch({executablePath:process.env.CHROMIUM_PATH,args:['--no-sandbox'],headless:true});
const p=await browser.newPage({viewport:{width:1440,height:900}});await p.setContent(html);
await p.addScriptTag({content:fs.readFileSync(root+'/static/rework.js','utf8')});await p.addScriptTag({content:source});
for(const width of [1440,390,320]){
await p.setViewportSize({width,height:900});
const problems=await p.evaluate(async ({forms,mobile})=>{
 window.formations=forms;state={version:1,managers:{a:{id:'a',club:'Home',players:[]},b:{id:'b',club:'Away',players:[]}},fixtures:[{id:'f'}],sold:[],unsold:[],queue:[],match:null};me={user:null,is_admin:false};
 const a=Array.from({length:11},(_,i)=>`a${i}`),b=Array.from({length:11},(_,i)=>`b${i}`);for(const id of [...a,...b])cache.set(id,{id,name:'Player',position:'CM'});
 const failures={};
 for(const formation of Object.keys(forms)){
  await showFullTime({id:'m',fixture_id:'f',home:'a',away:'b',score:[0,0],formations:{a:formation,b:formation},starting_lineups:{a,b},starting_bench:{a:[],b:[]},events:[],ratings:{a:[],b:[]},stats:{a:{},b:{}}},true);
  const nodes=[...document.querySelectorAll('.report-pitch-player')],rects=nodes.map(node=>({id:node.dataset.postPlayer,rect:node.getBoundingClientRect()}));
  const overlaps=[];for(let i=0;i<rects.length;i++)for(let j=i+1;j<rects.length;j++){const x=rects[i].rect,y=rects[j].rect;if(Math.min(x.right,y.right)-Math.max(x.left,y.left)>2&&Math.min(x.bottom,y.bottom)-Math.max(x.top,y.top)>2)overlaps.push([rects[i].id,rects[j].id])}
  if(nodes.length!==22||overlaps.length)failures[formation]={count:nodes.length,overlaps};
  const expectedFace=mobile?40:52;
  if(nodes.some(node=>Math.abs(node.querySelector('.report-player-face').getBoundingClientRect().width-expectedFace)>.5))failures[formation]={faceSize:'unexpected'};

  const slots=formationSlots(formation);const axis=node=>mobile?node.getBoundingClientRect().y:node.getBoundingClientRect().x;const homeX=nodes.slice(0,11).map(axis),awayX=nodes.slice(11).map(axis);
  const pitch=document.querySelector('.report-pitch'),wrap=document.querySelector('.report-pitch-scroll');if(mobile&&(pitch.scrollWidth>wrap.clientWidth+1||pitch.clientHeight<=pitch.clientWidth))failures[formation]={notPortrait:true};
  for(let i=1;i<11;i++)if(slots[i].y<slots[i-1].y&&!(homeX[i]>homeX[i-1]&&awayX[i]<awayX[i-1]))failures[formation]={badOrder:i};
  closeFullTime(false);
 }
 // Bench order must follow the pitch regardless of who is watching or winning.
 for(const viewer of ['a','b',null])for(const preview of [false,true]){
  me.user=viewer?{id:viewer}:null;
  const report={preview,home:'a',away:'b',fixture_id:'f',score:[0,2],formations:{a:'4-3-3',b:'4-3-3'},starting_lineups:{a,b},starting_bench:{a:[],b:[]},events:[],ratings:{a:[],b:[]}};
  document.querySelector('main').innerHTML=reportLineups(report);
  const host=document.querySelector('main');const head=[...host.querySelectorAll('.report-pitch-team strong')].map(x=>x.textContent);
  const lists=[...host.querySelectorAll('.report-subs-head + .report-roster-columns section')];
  if(head.join(',')!=='Home,Away'||lists.map(x=>x.querySelector('h4').textContent).join(',')!=='Home,Away')failures[`bench-${viewer}-${preview}`]={head,lists:lists.map(x=>x.textContent)};
  const [h,away]=lists.map(x=>x.getBoundingClientRect());
  if(mobile?!(h.top<away.top):!(h.left<away.left))failures[`bench-position-${viewer}-${preview}`]={h:h.toJSON(),away:away.toJSON()};
 }
 document.querySelector('main').innerHTML='';
 return failures;
},{forms,mobile:width<=700});
assert.equal(Object.keys(forms).length,14);assert.deepEqual(problems,{},`${width}: formation layout`);console.log(`${width}: all 14 recorded formations correctly ordered, non-overlapping`);
}
await browser.close();
