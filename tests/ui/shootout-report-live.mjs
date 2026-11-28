// Read-only smoke test against an isolated completed-shootout demo server.
import {chromium} from 'playwright-core';import assert from 'node:assert/strict';
const base=process.env.BASE_URL||'http://127.0.0.1:8000';
const browser=await chromium.launch({executablePath:process.env.CHROMIUM_PATH,args:['--no-sandbox']});
try{for(const [width,height,mobile] of [[1440,900,false],[390,844,true]]){
 const p=await browser.newPage({viewport:{width,height},isMobile:mobile,hasTouch:mobile});const errors=[];p.on('pageerror',e=>errors.push(e.message));
 await p.goto(new URL('/?legacy=1',base).href,{waitUntil:'domcontentloaded'});await p.waitForFunction(()=>state?.demo_seed==='shootout-report-preview-artificial-120-v1');
 const result=await p.evaluate(()=>({fixture:state.fixtures.find(f=>f.status==='finished'),score:state.match.shootout.score,kicks:state.match.shootout.kicks}));
 await p.evaluate(()=>document.querySelector('[data-page="fixtures"]').click());await p.locator(`[data-fixture="${result.fixture.id}"]`).click();
 await p.locator('#fulltime-notice.visible').waitFor();assert.equal(await p.locator('.penalty-kick').count(),result.kicks.length);
 assert.equal((await p.locator('.post-penalty-score').innerText()).trim(),`Pen: ${result.score[0]} – ${result.score[1]}`);
 assert.match(await p.locator('.penalty-kick').first().getAttribute('aria-label'),/Kick 1:/);
 assert.equal(await p.locator('.penalty-dot.scored').count(),result.kicks.filter(k=>k.outcome==='goal').length);
 assert(await p.evaluate(()=>{const el=document.querySelector('.post-match-card');return el.scrollWidth<=el.clientWidth}));
 await p.locator('[data-report-close]').first().click();assert.equal(await p.evaluate(()=>document.activeElement?.dataset.fixture),result.fixture.id);
 assert.deepEqual(errors,[]);console.log(`${width}px: persisted shootout report and fixture return passed`);await p.close();
}}finally{await browser.close()}
