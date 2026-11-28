// With the isolated groups demo server running, BASE_URL=http://127.0.0.1:8000 CHROMIUM_PATH=/path/to/chromium node tests/ui/groups-demo.mjs
import {chromium} from 'playwright-core';
import assert from 'node:assert/strict';
const browser=await chromium.launch({executablePath:process.env.CHROMIUM_PATH,args:['--no-sandbox']});
for(const [width,height,mobile] of [[1440,900,false],[390,844,true]]){
 const p=await browser.newPage({viewport:{width,height},isMobile:mobile,hasTouch:mobile});
 const errors=[];p.on('pageerror',err=>errors.push(err.message));
 await p.goto(new URL('/?legacy=1',process.env.BASE_URL||'http://127.0.0.1:8000/').href,{waitUntil:'domcontentloaded'});
 await p.waitForFunction(()=>typeof state!=='undefined'&&state!==null&&window.tacticsConfig);
 const details=await p.evaluate(()=>({format:state.format,groups:Object.keys(state.group_tables),fixtureCount:state.fixtures.length,seed:state.demo_seed}));
 assert.equal(details.format,'groups');assert.equal(details.seed,'groups-32-tactics-v1');assert.equal(details.groups.length,8);assert.equal(details.fixtureCount,48);
 await p.evaluate(()=>document.querySelector('[data-page="standings"]').click());
 assert.equal(await p.locator('.standings-table').count(),8);await p.locator('[data-comp-view="bracket"]').click();assert.match(await p.locator('#app').innerText(),/No knockout bracket yet/);await p.locator('[data-comp-view="table"]').click();
 await p.evaluate(()=>document.querySelector('[data-page="fixtures"]').click());assert.equal(await p.locator('.fixture-card').count(),16);assert.equal(await p.locator('.md-pill').count(),3);
 await p.evaluate(()=>document.querySelector('[data-page="teams"]').click());assert.equal(await p.locator('[data-view-squad]').count(),32);await p.locator('[data-view-squad="1"]').click();
 assert.match(await p.locator('.demo-tactics').innerText(),/FICTIONAL PRESET/i);assert.equal(await p.locator('.demo-tactic-grid>div').count(),14);assert.equal(await p.locator('.formation-node').count(),11);
 assert.deepEqual(errors,[]);console.log(`${width}px: groups, fixtures, squads and fictional tactics passed`);await p.close();
}
await browser.close();
