// Read-only integration smoke against an isolated knockout demo server.
// BASE_URL=http://127.0.0.1:8000 CHROMIUM_PATH=/path/to/chromium node tests/ui/bracket-live.mjs
import {chromium} from 'playwright-core';
import assert from 'node:assert/strict';
const browser=await chromium.launch({executablePath:process.env.CHROMIUM_PATH,args:['--no-sandbox']});
try{
 for(const [width,height,mobile] of [[1440,900,false],[390,844,true]]){
  const p=await browser.newPage({viewport:{width,height},isMobile:mobile,hasTouch:mobile});const errors=[];p.on('pageerror',e=>errors.push(e.message));
  await p.goto(new URL('/?legacy=1',process.env.BASE_URL||'http://127.0.0.1:8000/').href,{waitUntil:'domcontentloaded'});
  await p.waitForFunction(()=>typeof state!=='undefined'&&state?.format==='knockout');
  await p.evaluate(()=>document.querySelector('[data-page="standings"]').click());
  assert.equal(await p.locator('.bk-col-wrap').count(),7);assert.equal(await p.locator('button.bk-match').count(),8);assert.equal(await p.locator('.bk-placeholder').count(),7);assert.equal(await p.locator('.bracket-svg path').count(),14);
  const label=await p.locator('button.bk-match').first().getAttribute('aria-label');assert.match(label,/versus.*Scheduled/);
  assert(await p.locator('button.bk-match img').first().evaluate(async el=>{await el.decode();return el.naturalWidth>0}));
  await p.locator('button.bk-match').first().click();await p.locator('#fulltime-notice.visible').waitFor();assert.equal(await p.evaluate(()=>postMatchMode),'preview');await p.locator('[data-report-close]').first().click();
  assert.deepEqual(errors,[]);console.log(`${width}px: actual demo data, crest, bracket and lineup preview passed`);await p.close();
 }
}finally{await browser.close()}
