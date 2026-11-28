// Calls the real Chromium requestPermission API; headless defaults to denied, so expose default to exercise the request path.
import {chromium} from 'playwright-core';import assert from 'node:assert/strict';
const base=process.env.BASE_URL||'http://127.0.0.1:8001', browser=await chromium.launch({executablePath:process.env.CHROMIUM_PATH,args:['--no-sandbox']});
const context=await browser.newContext();
try{
 await context.addInitScript(()=>{const original=Notification.requestPermission.bind(Notification);window.nativePromptCalls=[];Object.defineProperty(Notification,'permission',{get:()=> 'default'});Notification.requestPermission=function(...args){window.nativePromptCalls.push(navigator.userActivation.isActive);return original(...args)}});
 await context.request.post(base+'/auth/demo/3');const p=await context.newPage();await p.goto(new URL('/?legacy=1',base).href);await p.waitForFunction(()=>watchlistReady&&ws?.readyState===WebSocket.OPEN);
 assert.equal(await p.evaluate(()=>Notification.permission),'default');await p.evaluate(()=>showPlayer('current-2500'));await p.locator('[data-watch="current-2500"]').click();
 await p.waitForFunction(()=>nativePromptCalls.length>0);assert.deepEqual(await p.evaluate(()=>nativePromptCalls),[true]);
 console.log('Actual Chromium requestPermission API invoked directly within user activation.');
}finally{await context.close();await browser.close()}
