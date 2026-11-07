// CHROMIUM_PATH=/path/to/chromium node tests/ui/pitch-alignment.mjs
import { chromium } from 'playwright-core';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import assert from 'node:assert/strict';
const root=path.resolve(path.dirname(fileURLToPath(import.meta.url)),'../..');
const html=fs.readFileSync(root+'/static/index.html','utf8').replace(/<script[^>]+><\/script>/g,'');
let source=fs.readFileSync(root+'/static/app.js','utf8');source=source.slice(0,source.indexOf('(async()=>{try{[me,window.formations'));
const browser=await chromium.launch({executablePath:process.env.CHROMIUM_PATH,args:['--no-sandbox']});
try {
 for(const width of [1440,390,320]){
  const p=await browser.newPage({viewport:{width,height:900}});
  await p.setContent('<base href="http://local.test/">'+html);
  await p.addScriptTag({content:fs.readFileSync(root+'/static/rework.js','utf8')});await p.addScriptTag({content:source});
  const result=await p.evaluate(width=>{
   let cb;window.requestAnimationFrame=f=>{cb=f};
   document.querySelector('#app').innerHTML=`<canvas id="pitch-canvas" style="width:${width-30}px;height:${Math.min(600,(width-30)*.68)}px"></canvas>`;
   const c=document.querySelector('#pitch-canvas').getContext('2d'),rects=[],arcs=[];
   const rect=c.strokeRect.bind(c),arc=c.arc.bind(c);
   c.strokeRect=(...args)=>{rects.push(args);rect(...args)};c.arc=(...args)=>{arcs.push(args);arc(...args)};
   const f={players:{a:[[16.5/105,13.85/68]],b:[[88.5/105,54.15/68]]},ball:[88.5/105,.5],at:0};
   page='match';state={managers:{a:{club:'Home'},b:{club:'Away'}},match:{id:'m',home:'a',away:'b',status:'live',speed:1,formations:{},events:[],world:{sequence:1,duration:1,frames:[f]}}};
   startPitch();cb(1000);const box=document.querySelector('#pitch-canvas').getBoundingClientRect();return {rects,arcs,pitch:pitchBounds(box.width,box.height)};
  },width);
  const {rects,arcs,pitch}=result,{l,r,top,pw,ph}=pitch,m=pw/105;
  const close=(a,b)=>assert(Math.abs(a-b)<1e-7,`${a} != ${b}`);
  const left=rects[1],right=rects[2],sixLeft=rects[3],sixRight=rects[4];
  close(left[0],l);close(right[0],r-16.5*m);close(left[2],16.5*m);close(right[2],16.5*m);
  close(left[1],top+13.85/68*ph);close(left[3],40.3*m);close(right[1],left[1]);close(right[3],left[3]);
  close(sixLeft[2],5.5*m);close(sixLeft[3],18.32*m);close(sixRight[0],r-5.5*m);
  close(arcs[0][2],9.15*m);close(arcs[1][0],l+11*m);close(arcs[2][0],r-11*m);
  close(arcs[1][2],9.15*m);close(arcs[2][2],9.15*m);
  close(arcs[3][0],l+11*m);close(arcs[5][0],r-11*m);
  const [a,b,ball]=arcs.slice(-3);
  close(a[0],left[0]+left[2]);close(a[1],left[1]);close(b[0],right[0]);close(b[1],right[1]+right[3]);
  close(ball[0],right[0]);close(ball[1],top+ph/2);
  console.log(`${width}px: both penalty areas, goal areas, player and ball align`);await p.close();
 }
} finally {await browser.close()}
