// Non-destructive; use a demo server with a nominated lot.
import {chromium} from 'playwright-core';
import assert from 'node:assert/strict';
const base=process.env.BASE_URL||'http://127.0.0.1:8000';
const browser=await chromium.launch({executablePath:process.env.CHROMIUM_PATH,args:['--no-sandbox']});
try{
 for(const width of [1440,1024,761,760,390,320]){
  const context=await browser.newContext({viewport:{width,height:width<=390?844:900},hasTouch:width<=390});
  assert((await context.request.post(`${base}/auth/demo/1`)).ok());
  const page=await context.newPage();const errors=[];page.on('pageerror',e=>errors.push(e.message));
  await page.goto(new URL('/?legacy=1',base).href);await page.waitForFunction(()=>state?.lot&&ws?.readyState===1);
  for(const price of [25,85]){
   await page.evaluate(price=>{state.lot.price=price;state.lot.status='live';state.lot.leader=null;render()},price);
   const geometry=await page.locator('.bid-controls').evaluate(row=>{
    const rect=el=>{const r=el.getBoundingClientRect();return {left:r.left,right:r.right,top:r.top,bottom:r.bottom,width:r.width,height:r.height}};
    const form=row.querySelector('#bid-form'),input=form.querySelector('input'),submit=form.querySelector('button');
    const range=document.createRange();range.selectNodeContents(submit);
    return {pageWidth:document.documentElement.scrollWidth,viewport:innerWidth,row:rect(row),quick:[...row.querySelectorAll('[data-quick]')].map(rect),form:rect(form),input:rect(input),submit:rect(submit),textLines:range.getClientRects().length,inputFont:parseFloat(getComputedStyle(input).fontSize)};
   });
   assert(geometry.pageWidth<=geometry.viewport,`${width}: document overflow`);
   assert.equal(geometry.quick.length,3);assert.equal(geometry.textLines,1,`${width}: submit label wraps`);
   for(const button of [...geometry.quick,geometry.submit])assert(button.width>=44&&button.height>=44&&button.height<=48,`${width}: bid button size ${JSON.stringify(button)}`);
   assert(geometry.input.width>=110&&geometry.input.height>=44&&geometry.input.height<=48,`${width}: input size`);
   assert(geometry.inputFont>=16,`${width}: small input font can trigger mobile zoom`);
   assert(geometry.submit.right<=geometry.row.right+1&&geometry.input.right<=geometry.submit.left,`${width}: form overflows`);
   if(width<=760){assert(geometry.form.top>=geometry.quick[0].bottom,`${width}: mobile form should be on its own row`);assert(geometry.row.width<=440,`${width}: mobile controls too wide`)}
   else if(width>=1024){assert(Math.abs(geometry.form.top-geometry.quick[0].top)<1,`${width}: desktop controls should share a row`);assert(geometry.form.width<=320)}
  }
  assert.deepEqual(errors,[]);await context.close();console.log(`${width}px: compact controls, both bid increment states and fitting form passed`);
 }
}finally{await browser.close()}
