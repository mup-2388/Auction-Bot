// CHROMIUM_PATH=/tmp/chromium node tests/ui/matchday-layout.mjs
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
for(const [width,height] of [[320,480],[568,320],[667,375],[844,390],[1440,900],[1024,600],[768,700],[600,700],[480,800],[390,844],[390,640],[360,640],[320,568]]){
 const p=await browser.newPage({viewport:{width,height},hasTouch:width<500,isMobile:width<500});
 await p.setContent(html);await p.addScriptTag({content:fs.readFileSync(root+'/static/rework.js','utf8')});await p.addScriptTag({content:source});
 const issues=await p.evaluate(([forms,tactics])=>{
  window.formations=forms;window.tacticsConfig=tactics;const ids=Array.from({length:16},(_,i)=>`p${i}`);
  for(const id of ids)cache.set(id,{id,name:`Example Player ${id}`,position:id==='p0'||id==='p11'?'GK':'CM',ovr:80});
  state={version:1,managers:{a:{id:'a',club:'Arsenal',players:ids},b:{id:'b',club:'Chelsea',players:[]}},fixtures:[],sold:[],unsold:[],queue:[],match:null};me={user:{id:'a'},is_admin:false};
  const fails=[];
  for(const formation of Object.keys(forms)){
   state.match={id:'m',home:'a',away:'b',status:'live',formations:{a:formation},lineups:{a:ids.slice(0,11)},bench:{a:ids.slice(11)},subs:{a:0},pending:{},live_incidents:[{type:'goal',team:'a',player:'p1',assist:'p2',minute:4},{type:'yellow_card',team:'a',player:'p1',minute:10}],live_ratings:{a:ids.map((player,i)=>({player,rating:i===1?8.2:7.8,events:{}}))}};
   matchDraft={matchId:'m',uid:'a',formation,expected:ids.slice(0,11),slots:ids.slice(0,11),bench:ids.slice(11)};drawMatchEditor();
   const modal=document.querySelector('.match-modal'),pitch=modal.querySelector('.formation-pitch'),pb=pitch.getBoundingClientRect(),buttons=[...modal.querySelectorAll('[data-match-slot]')],bench=[...modal.querySelectorAll('[data-match-bench]')],footer=modal.querySelector('#match-editor-submit').getBoundingClientRect(),mb=modal.getBoundingClientRect();
   const short=innerHeight<=500;
   if(!short&&modal.scrollHeight>modal.clientHeight+1)fails.push([formation,'modal scrolls',modal.scrollHeight,modal.clientHeight]);
   for(const [i,el] of [...buttons,...bench].entries()){
    const r=el.getBoundingClientRect(),face=el.querySelector('.formation-face').getBoundingClientRect();
    if((!short&&(r.top<mb.top-1||r.bottom>footer.top+1))||r.left<mb.left-1||r.right>mb.right+1)fails.push([formation,'player not fully visible',i,Math.round(r.top),Math.round(r.bottom),Math.round(footer.top)]);
    const rating=el.querySelector('.match-live-rating .post-rating')?.getBoundingClientRect();
    if(rating&&(rating.top<face.bottom-1||rating.left<r.left-1||rating.right>r.right+1||rating.bottom>r.bottom+1))fails.push([formation,'rating outside caption or covering face',i]);
    if(rating)for(const icon of el.querySelectorAll('.report-event-icon')){const b=icon.getBoundingClientRect();if(Math.min(rating.right,b.right)-Math.max(rating.left,b.left)>1&&Math.min(rating.bottom,b.bottom)-Math.max(rating.top,b.top)>1)fails.push([formation,'rating overlaps incident badge',i]);}

    if(!short&&document.elementFromPoint(r.left+r.width/2,r.top+r.height/2)?.closest('button')!==el)fails.push([formation,'player not clickable',i]);
    if(i<11&&(face.top<pb.top-1||face.bottom>pb.bottom+1||face.left<pb.left-1||face.right>pb.right+1))fails.push([formation,'clipped face',i]);
    if(i<11)for(let j=i+1;j<11;j++){const b=buttons[j].getBoundingClientRect();if(Math.min(r.right,b.right)-Math.max(r.left,b.left)>1&&Math.min(r.bottom,b.bottom)-Math.max(r.top,b.top)>1)fails.push([formation,'overlapping players',i,j]);}
   }
   if(footer.top<0||footer.bottom>innerHeight)fails.push([formation,'footer outside viewport']);
   if(short){modal.scrollTop=modal.scrollHeight;const after=modal.querySelector('#match-editor-submit').getBoundingClientRect();if(after.top<0||after.bottom>innerHeight)fails.push([formation,'footer hidden while scrolling']);}
   closeMatchEditor();
  }return fails;
 },setup);
 assert.deepEqual(issues,[],`${width}x${height} ${JSON.stringify(issues)}`);
 console.log(`${width}x${height}: 14 formations, ${height<=500?'scroll fallback with sticky action':'bench and action fit without scrolling'}`);await p.close();
}
await browser.close();
