// Run against the isolated local preview. CDN responses are mocked; no ImageKit traffic.
import {chromium} from 'playwright-core';
import assert from 'node:assert/strict';
import path from 'node:path';
import {fileURLToPath} from 'node:url';
const root=path.resolve(path.dirname(fileURLToPath(import.meta.url)),'../..');
const url=process.env.AUCTION_TEST_URL || 'http://127.0.0.1:8000';
if(!process.env.CHROMIUM_PATH) throw Error('Set CHROMIUM_PATH to a Chromium executable');
const expected='https://ik.imagekit.io/Mumu/auction-bot-faces/';
for(const [width,height] of [[1440,900],[390,844]]){
 const browser=await chromium.launch({executablePath:process.env.CHROMIUM_PATH,args:['--no-sandbox'],headless:true});
 const page=await browser.newPage({viewport:{width,height}});
 const requests=[];
 await page.route(expected+'**',async route=>{
  const filename=new URL(route.request().url()).pathname.split('/').pop();requests.push(filename);
  if(filename==='current-110718.png') await route.fulfill({path:root+'/static/assets/silhouette.png',contentType:'image/png'});
  else await route.fulfill({status:404,body:'not found'});
 });
 const player=await (await page.request.get(url+'/api/players/current-0')).json();
 assert.equal(player.face,expected+'current-110718.png');
 assert.equal((await (await page.request.get(url+'/api/players/icon-0')).json()).face,'');
 await page.goto(url, {waitUntil:'domcontentloaded'});
 const nav=width>700?'#navigation [data-page="players"]':'.mobile-nav [data-page="players"]';
 await page.waitForSelector(nav);
 await page.locator(nav).click();
 await page.locator('.player-card-mini').first().waitFor();
 await page.locator('#search-form [name="q"]').fill('Mbappé');
 await page.locator('#search-form button[type="submit"], #search-form button.filter-btn').first().click();
 const face=page.locator('[data-player="current-0"] img');
 await face.waitFor();
 await page.waitForFunction(()=>{const x=document.querySelector('[data-player="current-0"] img');return x && x.complete && x.naturalWidth>0});
 assert.equal(await face.getAttribute('src'),expected+'current-110718.png');
 assert(requests.includes('current-110718.png'));
 await page.locator('#search-form [name="q"]').fill('Vinícius');
 await page.locator('#search-form button.filter-btn').click();
 const missing=page.locator('[data-player="current-1"] img');
 await missing.waitFor();
 await page.waitForFunction(()=>document.querySelector('[data-player="current-1"] img')?.getAttribute('src')==='/assets/silhouette.png');
 assert(requests.includes('current-117047.png'));
 await browser.close();
 console.log(`${width}px: mapped ImageKit URL and missing-image fallback work (mock CDN).`);
}
