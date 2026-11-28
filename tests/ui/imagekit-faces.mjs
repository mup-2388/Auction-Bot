// Run against an isolated local preview. CDN responses are mocked; no ImageKit traffic.
import {chromium} from 'playwright-core';
import assert from 'node:assert/strict';
import path from 'node:path';
import {fileURLToPath} from 'node:url';
const root=path.resolve(path.dirname(fileURLToPath(import.meta.url)),'../..');
const url=process.env.AUCTION_TEST_URL || 'http://127.0.0.1:8000';
if(!process.env.CHROMIUM_PATH) throw Error('Set CHROMIUM_PATH to a Chromium executable');
const cutouts='https://ik.imagekit.io/Mumu/auction-bot-cutouts/';
const originals='https://ik.imagekit.io/Mumu/auction-bot-faces/';
const icons='https://ik.imagekit.io/Mumu/auction-bot-icons/';
for(const [width,height] of [[1440,900],[390,844]]){
 const browser=await chromium.launch({executablePath:process.env.CHROMIUM_PATH,args:['--no-sandbox'],headless:true});
 const page=await browser.newPage({viewport:{width,height}});
 const requests=[];
 await page.route('https://ik.imagekit.io/Mumu/**',async route=>{
  const request=route.request().url();requests.push(request);
  if(request===cutouts+'current-110718.png'||request===originals+'current-117047.png'||request===icons+'icon-2453.png')
   await route.fulfill({path:root+'/static/assets/silhouette.png',contentType:'image/png'});
  else await route.fulfill({status:404,body:'not found'});
 });
 const player=await (await page.request.get(url+'/api/players/current-0')).json();
 assert.equal(player.face,cutouts+'current-110718.png');
 assert.equal(player.face_fallback,originals+'current-110718.png');
 const icon=await (await page.request.get(url+'/api/players/icon-0')).json();
 assert.equal(icon.face,icons+'icon-2453.png');
 assert.equal(icon.face_fallback,'');
 await page.goto(new URL('/?legacy=1',url).href, {waitUntil:'domcontentloaded'});
 const nav=width>700?'#navigation [data-page="players"]':'.mobile-nav [data-page="players"]';
 await page.waitForSelector(nav);await page.locator(nav).click();
 await page.locator('.player-card-mini').first().waitFor();
 const search=async (query,id)=>{
  await page.locator('#search-form [name="q"]').fill(query);
  await page.locator('#search-form button.filter-btn').click();
  const image=page.locator(`[data-player="${id}"] img`);await image.waitFor();return image;
 };
 const face=await search('Mbappé','current-0');
 await page.waitForFunction(()=>{const x=document.querySelector('[data-player="current-0"] img');return x && x.complete && x.naturalWidth>0});
 assert.equal(await face.getAttribute('src'),cutouts+'current-110718.png');
 assert(requests.includes(cutouts+'current-110718.png'));
 const awaiting=await search('Vinícius','current-1');
 await page.waitForFunction(expected=>document.querySelector('[data-player="current-1"] img')?.getAttribute('src')===expected,originals+'current-117047.png');
 assert.equal(await awaiting.getAttribute('src'),originals+'current-117047.png');
 assert(requests.includes(cutouts+'current-117047.png')&&requests.includes(originals+'current-117047.png'));
 await search('Courtois','current-2');
 await page.waitForFunction(()=>document.querySelector('[data-player="current-2"] img')?.getAttribute('src')==='/assets/silhouette.png');
 assert(requests.includes(cutouts+'current-44383.png')&&requests.includes(originals+'current-44383.png'));
 const legend=await search('Maradona','icon-0');
 await page.waitForFunction(()=>{const x=document.querySelector('[data-player="icon-0"] img');return x && x.complete && x.naturalWidth>0});
 assert.equal(await legend.getAttribute('src'),icons+'icon-2453.png');
 assert(requests.includes(icons+'icon-2453.png'));
 await browser.close();
 console.log(`${width}px: current, icon, original and silhouette fallback work (mock CDN).`);
}
