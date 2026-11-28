// MUTATES the target. Run ONLY against the isolated, paused shootout demo.
import {chromium,request} from 'playwright-core';import assert from 'node:assert/strict';
const baseURL=process.env.BASE_URL||'http://127.0.0.1:8000';
const browser=await chromium.launch({executablePath:process.env.CHROMIUM_PATH,args:['--no-sandbox']});const admin=await request.newContext({baseURL});
try{
 assert((await admin.post('/auth/demo/1')).ok());const me=await (await admin.get('/api/me')).json();assert(me.demo&&me.is_admin);
 const pages=[];
 for(const [width,height,mobile] of [[1440,900,false],[390,844,true]]){
  const page=await browser.newPage({viewport:{width,height},isMobile:mobile,hasTouch:mobile});const errors=[];page.on('pageerror',e=>errors.push(e.message));
  await page.goto(new URL('/?legacy=1',baseURL).href,{waitUntil:'domcontentloaded'});await page.waitForFunction(()=>state?.demo_seed==='shootout-preview-artificial-120-v1'&&ws?.readyState===WebSocket.OPEN);
  await page.evaluate(()=>document.querySelector('[data-page="match"]').click());assert.equal(await page.locator('.shootout-panel').count(),1);pages.push({page,errors});
 }
 const response=await admin.post('/api/action/resume_match',{data:{},headers:{'x-csrf-token':me.csrf}});assert(response.ok(),await response.text());
 for(const {page,errors} of pages){
  await page.waitForFunction(()=>state.match.shootout?.phase==='flight'||state.match.shootout.kicks.length>0,null,{timeout:20000});
  await page.waitForFunction(()=>state.match.shootout.kicks.length>=1,null,{timeout:20000});
  const details=await page.evaluate(()=>({kicks:state.match.shootout.kicks.length,score:state.match.score,private:'_shootout_private' in state.match,images:state.match.world.frames.length}));
  assert.equal(details.kicks,1);assert.deepEqual(details.score,[0,0]);assert.equal(details.private,false);
  assert.equal(await page.locator('.shootout-mark.scored,.shootout-mark.missed').count(),1);assert.deepEqual(errors,[]);
  console.log(`Actual websocket shootout updates visible at ${page.viewportSize().width}px`);
 }
}finally{await admin.dispose();await browser.close()}
