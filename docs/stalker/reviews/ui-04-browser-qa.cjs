// Run against the Stalker fixture with Playwright installed; set QA_URL, CHROMIUM_PATH (optional), QA_RESULT (optional), BASELINE=1 for prior build. Wall-clock timings are machine-dependent.
const {chromium}=require('playwright');
const assert=require('node:assert/strict');
const url=process.env.QA_URL||'http://localhost:5181/stalker-composer.html#chat';
const baseline=process.env.BASELINE==='1';
const dims=process.env.DEBUG?[[390,844]]:[[390,844],[360,780],[844,390]];
const out=[];
(async()=>{
 for(const [width,height] of dims){
  const b=await chromium.launch({executablePath:process.env.CHROMIUM_PATH||undefined,headless:true,args:['--no-sandbox','--disable-dev-shm-usage','--single-process','--no-zygote','--disable-gpu']});
  try {
   const ctx=await b.newContext({viewport:{width,height},isMobile:true,hasTouch:true,deviceScaleFactor:1});
   await ctx.grantPermissions(['clipboard-read','clipboard-write'],{origin:new URL(url).origin});
   const p=await ctx.newPage(), errs=[],ext=[];
   p.on('pageerror',e=>errs.push(e.message)); p.on('request',r=>{if(!r.url().startsWith(new URL(url).origin)&&!r.url().startsWith('data:'))ext.push(r.url())});
   await p.goto(url); const root=p.locator('.stalker-drawer-root');
   await root.waitFor(); const c=await ctx.newCDPSession(p);
   const ws=await p.locator('.stalker-drawer').evaluate(el=>el.offsetWidth);
   const x=()=>p.locator('.stalker-drawer-stage').evaluate(el=>new DOMMatrixReadOnly(getComputedStyle(el).transform).m41);
   const leg=(type,points)=>c.send('Input.dispatchTouchEvent',{type,touchPoints:points});
   async function move(from,to,steps=10,delay=12){
    let trace=[];
    for(let i=1;i<=steps;i++){const px=from.x+(to.x-from.x)*i/steps,py=from.y+(to.y-from.y)*i/steps;
     await leg('touchMove',[{x:px,y:py}]); await p.waitForTimeout(delay);
     trace.push({dx:px-from.x,x:await x()});
    }return trace;
   }
   async function waitSettle(expected){await p.waitForFunction(({expected})=>Math.abs(new DOMMatrixReadOnly(getComputedStyle(document.querySelector('.stalker-drawer-stage')).transform).m41-expected)<1.25,{expected},{timeout:1500});await p.waitForTimeout(35);}
   async function motion(button,target){
    // capture true painted transform on animation frames, not state/transition duration.
    return p.evaluate(({button,target})=>new Promise((res,rej)=>{
      const stage=document.querySelector('.stalker-drawer-stage'),get=()=>new DOMMatrixReadOnly(getComputedStyle(stage).transform).m41;
      const el=[...document.querySelectorAll('button')].find(e=>e.getAttribute('aria-label')===button);
      const t=performance.now();let stable=0,first=null,trace=[];
      el.click();
      function sample(now){const xx=get(); trace.push([Math.round(now-t),Math.round(xx*100)/100]);if(first===null&&Math.abs(xx-trace[0][1])>1)first=Math.round(now-t);
        if(Math.abs(xx-target)<1.25)stable++;else stable=0;
        if(stable>=3)res({settle_ms:trace.at(-3)[0],first_motion_ms:first,frames:trace.length,largest_jump:Math.max(...trace.slice(1).map((e,i)=>Math.abs(e[1]-trace[i][1])))});
        else if(now-t>1400)rej(new Error('motion timeout '+JSON.stringify(trace)));else requestAnimationFrame(sample);
      } requestAnimationFrame(sample);
    }),{button,target});
   }
   const opening=await motion('Open chat history',ws); const closing=await motion('Close chat history',0);
   // track direct finger travel after directional lock
   const y=Math.min(270,height-125); const start={x:8,y}; const end={x:8+ws*.72,y:y+1};
   await leg('touchStart',[start]);const drag=await move(start,end,12,16);
   const error= Math.max(...drag.slice(2).map(z=>Math.abs(z.dx-z.x)));
   await leg('touchEnd',[]);if(process.env.DEBUG){console.log('drag',drag,'after release',await x(),await root.getAttribute('data-drawer-open'));await p.waitForTimeout(400);console.log('after 400',await x(),await root.getAttribute('data-drawer-open'));}await waitSettle(ws);
   // Reverse a closing drag while still moving; release with positive velocity should stay open.
   let from={x:Math.floor(ws*.68),y},to={x:Math.floor(ws*.38),y};
   await leg('touchStart',[from]);await move(from,to,6,16);
   await move(to,{x:from.x-8,y},5,12);await leg('touchEnd',[]);await waitSettle(ws);
   // Close by swipe now.
   from={x:Math.floor(ws*.68),y};to={x:Math.floor(ws*.15),y};
   await leg('touchStart',[from]);await move(from,to,8,15);await leg('touchEnd',[]);await waitSettle(0);
   await leg('touchStart',[{x:8,y}]);await move({x:8,y},{x:10,y:y+100},8,12);await leg('touchEnd',[]);await waitSettle(0);
   // Open and rapidly close using the close affordance mid-transition.
   await p.getByRole('button',{name:'Open chat history'}).evaluate(el=>el.click());
   await p.waitForTimeout(45);
   await p.getByRole('button',{name:'Close chat history'}).evaluate(el=>el.click());
   await waitSettle(0);
   assert.equal(await root.getAttribute('data-drawer-open'),'false');
   // search, thread switch, draft restore
   const panel=()=>p.locator('.stalker-panel[data-active=true]');
   const composer=()=>panel().locator('textarea');
   await composer().fill('qa draft');await p.getByRole('button',{name:'Open chat history'}).tap();await waitSettle(ws);
   await p.getByRole('textbox',{name:'Search chats'}).fill('rosemary');assert.equal(await p.locator('.stalker-drawer-thread').count(),1);
   await p.locator('.stalker-drawer-thread').tap();await waitSettle(0);
   assert.equal(await panel().getAttribute('data-thread-id'),'fixture-garden');
   await p.getByRole('button',{name:'Open chat history'}).tap();await waitSettle(ws);
   await p.getByRole('button',{name:/^Why the sky is blue/}).tap();await waitSettle(0);
   assert.equal(await composer().inputValue(),'qa draft');
   // copy from actual reply and inspect computed resting surfaces.
   const copy=panel().getByRole('button',{name:'Copy reply'}).last();await copy.scrollIntoViewIfNeeded();
   const css=await copy.evaluate(el=>{const s=getComputedStyle(el);const r=el.getBoundingClientRect();return {background:s.backgroundColor,border:s.borderTopWidth,borderColor:s.borderTopColor,shadow:s.boxShadow,width:r.width,height:r.height,pseudo:getComputedStyle(el,'::after').opacity}});
   await copy.tap();await p.waitForTimeout(100);
   const clip=await p.evaluate(()=>navigator.clipboard.readText());assert(clip.length>10);
   // exercise real generated rich message with code block.
   await composer().fill('show markdown code table');await p.getByRole('button',{name:'Send message'}).tap();
   await panel().getByRole('button',{name:'Copy code'}).last().waitFor({timeout:12000});
   await p.waitForTimeout(3000);
   const code=panel().getByRole('button',{name:'Copy code'}).last();await code.scrollIntoViewIfNeeded();await code.tap();await p.waitForTimeout(100);
   const codeClip=await p.evaluate(()=>navigator.clipboard.readText());assert(codeClip.includes('const greeting'));
   const table=panel().locator('.stalker-table-scroll').last();await table.scrollIntoViewIfNeeded();
   // Ensure overflow at any viewport from fixture content in a synthetic DOM-only QA variation.
   await table.evaluate(el=>{el.querySelector('table').style.minWidth=(el.clientWidth+500)+'px';el.scrollLeft=0;});
   const bb=await table.boundingBox();const yy=Math.min(height-20,bb.y+bb.height/2);let sx=Math.min(bb.x+bb.width-8,width-10),ex=Math.max(bb.x+10,sx-130);
   await leg('touchStart',[{x:sx,y:yy}]);await move({x:sx,y:yy},{x:ex,y:yy},8,12);await leg('touchEnd',[]);await p.waitForTimeout(140);
   const scrollLeft=await table.evaluate(el=>el.scrollLeft);assert(scrollLeft>20,'horizontal table did not scroll '+scrollLeft);assert.equal(await root.getAttribute('data-drawer-open'),'false');
   assert.deepEqual(errs,[]);assert.deepEqual(ext,[]);
   if(!baseline){assert(error<=4,'finger tracking error '+error);assert(opening.settle_ms<300,'opening >300ms '+opening.settle_ms);assert(closing.settle_ms<300,'closing >300ms '+closing.settle_ms);assert(css.background==='rgba(0, 0, 0, 0)','copy has bubble '+css.background);assert(css.shadow==='none');assert(css.border==='0px'||css.borderColor==='rgba(0, 0, 0, 0)');}
   const result={width,height,opening,closing,max_drag_error_px:error,copy_css:css,clipboard:true,code_clipboard:true,table_scroll_px:scrollLeft,reverse:true,quick_tap:true,vertical_cancel:true,history:true,page_errors:errs.length,external_requests:ext.length};
   out.push(result);console.log(JSON.stringify(result));
  }catch(e){console.error(width+'x'+height,e);process.exitCode=1}finally{await b.close()}
 }
 require('fs').writeFileSync(process.env.QA_RESULT||'drawer-qa-results.json',JSON.stringify(out,null,2));
})()
