import { chromium } from 'playwright-core';
import assert from 'node:assert/strict';

const base=process.env.BASE_URL||'http://127.0.0.1:8000';
const browser=await chromium.launch({executablePath:process.env.CHROMIUM_PATH||'/tmp/chromium',args:['--no-sandbox']});
const contexts=[];
const pageErrors=[];
async function page(width=1280){
 const ctx=await browser.newContext({viewport:{width,height:850}});contexts.push(ctx);
 const p=await ctx.newPage();p.on('pageerror',err=>pageErrors.push(err.message));p.on('dialog',dialog=>dialog.accept());return p;
}
async function ready(p){await p.waitForFunction(()=>state&&ws?.readyState===1&&me.user,undefined,{timeout:15000})}
try{
 const host=await page();await host.goto(base);await host.locator('#host-name').fill('Alice');await host.locator('#room-create-form button').click();await ready(host);
 const link=host.url();assert.match(link,/room=[a-f0-9]{20}/);assert.equal(await host.evaluate(()=>me.is_admin),true);
 const guest=await page(390);await guest.goto(link);await guest.locator('#room-name').fill('Bob');await guest.locator('#room-join-form button').click();await ready(guest);
 await host.waitForFunction(()=>Object.keys(state.managers).length===2);assert.equal(await guest.evaluate(()=>me.is_admin),false);
 await guest.waitForFunction(()=>onlineManagers?.length===2);
 const isolated=await page();await isolated.goto(base);await isolated.locator('#host-name').fill('Other');await isolated.locator('#room-create-form button').click();await ready(isolated);
 await host.locator('#admin-nav [data-page="admin"]').click();await host.locator('#room-pool-form select').selectOption('ucl');await host.locator('#room-pool-form button').click();await host.waitForFunction(()=>roomPoolInfo?.selection.kind==='ucl');assert.match(await host.locator('#room-pool-form').locator('..').innerText(),/matchday 3/i);await host.locator('#room-pool-form select').selectOption('ucl_extended');await host.locator('#room-pool-form button').click();await host.waitForFunction(()=>roomPoolInfo?.selection.kind==='ucl_extended');await host.getByText('UCL evidence coverage and excluded names').click();assert.match(await host.locator('#room-pool-form').locator('..').innerText(),/not a complete registration/i);assert.match(await host.locator('#room-pool-form').locator('..').innerText(),/Arsenal 22\/22/);await host.locator('#room-pool-form select').selectOption('squad:La Liga');await host.locator('#room-pool-form button').click();await host.waitForFunction(()=>roomPoolInfo?.selection.kind==='league_squad');
 await host.getByText('Squad coverage and excluded names').click();assert.match(await host.locator('#room-pool-form').locator('..').innerText(),/excluded/i);
 await host.locator('.top-links [data-page="players"]').click();await host.locator('input[name="q"]').fill('Bernardo Silva');await host.locator('#search-form button[type="submit"], #search-form .filter-btn').first().click();await host.waitForSelector('[data-player="current-54"]');assert.match(await host.locator('[data-player="current-54"]').innerText(),/Real Madrid/);
 await host.locator('[data-player="current-54"]').click();assert.match(await host.locator('.profile-aside').innerText(),/historical FL26 club: Manchester City/);
 await host.locator('#admin-nav [data-page="admin"]').click();await host.locator('#room-pool-form select').selectOption('country:France');await host.locator('#room-pool-form button').click();await host.waitForFunction(()=>roomPoolInfo?.selection.kind==='country');
 await host.locator('.top-links [data-page="players"]').click();await host.locator('[data-clear-filters]').click();await host.locator('#admin-nav [data-page="admin"]').click();
 await host.locator('[data-draw="all"]').click();await guest.waitForFunction(()=>Object.values(state.managers).every(m=>m.club));
 assert.equal(await isolated.evaluate(()=>Object.keys(state.managers).length),1);await isolated.waitForFunction(()=>onlineManagers?.length===1&&onlineManagers[0]===me.user.id);
 await host.locator('.top-links [data-page="players"]').click();await host.waitForSelector('[data-nominate="current-0"]');await host.locator('[data-nominate="current-0"]').click();
 await guest.waitForFunction(()=>state.lot?.player_id==='current-0');await guest.locator('[data-quick="1"]').click();await host.waitForFunction(()=>state.lot?.leader===Object.values(state.managers).find(m=>m.name==='Bob')?.id);
 assert.equal(await isolated.evaluate(()=>state.lot),null);
 const spectator=await page();await spectator.goto(link);await spectator.getByText('WATCH AS SPECTATOR').click();await spectator.waitForFunction(()=>state&&ws?.readyState===1);assert.equal(await spectator.evaluate(()=>me.user),null);assert.equal(await spectator.locator('[data-quick="1"]').isDisabled(),true);
 await guest.reload();await ready(guest);assert.equal(await guest.evaluate(()=>me.user.name),'Bob');assert.equal(await guest.evaluate(()=>state.lot.player_id),'current-0');
 assert.equal(await guest.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),true);
 assert.deepEqual(pageErrors,[]);
 console.log('Room creation, share link, name-only join, room isolation, pool, draw, bidding, presence and reload passed (desktop + mobile viewport).');
}finally{for(const c of contexts)await c.close();await browser.close()}
