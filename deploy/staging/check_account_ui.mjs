// UI-only QA: all account/auth requests are intercepted; no server account/data mutations.
import assert from 'node:assert/strict'
import {createRequire} from 'node:module'
import fs from 'node:fs/promises'
const {webkit,chromium,devices}=createRequire(new URL('../../frontend/package.json',import.meta.url))('@playwright/test')
const before='https://riskdesk-ilybq19vy-pth-aimy04s-projects.vercel.app'
const after=process.env.PWA_PREVIEW_URL?.replace(/\/$/,'')
const api='https://idol-convicted-define-blogs.trycloudflare.com'
assert(/^https:\/\/riskdesk-[a-z0-9]+-pth-aimy04s-projects\.vercel\.app$/.test(after))
const out='pwa-account-results',results=[],errors=[]
await fs.mkdir(out,{recursive:true})
const browser=await webkit.launch()
let workerBrowser
async function make(origin,{width=393,height=852,role='analyst',theme='light',mobile=true,long=false}={}){
  const context=await browser.newContext({...mobile?devices['iPhone 13']:{},viewport:{width,height},colorScheme:theme,serviceWorkers:'block'})
  const user={id:987654,email:long?'long.account.'.repeat(12)+'@example.test':'ui-only@example.test',full_name:long?'Nguyễn Minh Anh '.repeat(12):'Nguyễn Minh Anh',role}
  await context.addInitScript(({user,theme})=>{
    localStorage.setItem('riskdesk-appearance',theme)
    localStorage.setItem('riskdesk-intro-seen','1')
    sessionStorage.setItem('riskdesk-session',JSON.stringify({token:'ui-only-not-real',expiresAt:Date.now()+3600000,user}))
  },{user,theme})
  const writes=[]
  let acceptPassword=false
  await context.route('**/*',route=>{
    const req=route.request(),url=new URL(req.url()),method=req.method()
    assert([origin,api].includes(url.origin),'Unexpected origin '+url.origin)
    if(url.pathname.startsWith('/api/')||url.pathname==='/ready'){
      if(method!=='GET')writes.push({path:url.pathname,method,body:req.postDataJSON()})
      if(url.pathname==='/api/v1/users/me'&&method==='PATCH')return route.fulfill({json:{...user,...req.postDataJSON()}})
      if(url.pathname==='/api/v1/auth/change-password')return acceptPassword?route.fulfill({status:204,body:''}):route.fulfill({status:400,json:{detail:'Invalid current password'}})
      if(url.pathname==='/api/v1/auth/logout')return route.fulfill({status:204,body:''})
      return route.fulfill({json:url.pathname==='/ready'?{status:'ready'}:url.pathname==='/api/v1/auth/me'?user:{}})
    }
    return route.continue()
  })
  const page=await context.newPage()
  page.on('pageerror',e=>errors.push(e.message))
  await page.goto(origin+'/#/more',{waitUntil:'networkidle'})
  await page.evaluate(()=>document.fonts.ready)
  const notice=page.locator('.pwa-notice').filter({hasText:'Chưa bật được chế độ mở lại khi mất mạng'})
  if(await notice.count())await notice.getByRole('button',{name:'Đóng',exact:true}).click()
  await page.locator('.mobile-account-card').click()
  const dialog=page.getByRole('dialog',{name:'Tài khoản cá nhân',exact:true})
  await dialog.waitFor()
  return {context,page,dialog,writes,accept:()=>{acceptPassword=true}}
}
async function shot(page,name){return page.screenshot({path:out+'/'+name+'.png',fullPage:false,animations:'disabled',scale:'css'})}
async function password(dialog){await dialog.locator('.segmented').getByRole('button',{name:'Đổi mật khẩu',exact:true}).click()}
async function geometry(dialog){return dialog.evaluate(el=>{
  const box=el.getBoundingClientRect()
  return {left:box.left,right:box.right,top:box.top,bottom:box.bottom,width:innerWidth,height:innerHeight,scrollWidth:el.scrollWidth,clientWidth:el.clientWidth,
    fields:[...el.querySelectorAll('input')].map(input=>({height:input.getBoundingClientRect().height,font:parseFloat(getComputedStyle(input).fontSize)})),
    eyes:[...el.querySelectorAll('.form-stack label .icon-button')].map(button=>{const b=button.getBoundingClientRect(),i=button.parentElement.querySelector('input').getBoundingClientRect();return {width:b.width,height:b.height,center:Math.abs(b.top+b.height/2-i.top-i.height/2)}}),
    closeWidth:el.querySelector('[data-slot="dialog-close"]').getBoundingClientRect().width}
})}
function fits(g,label){assert(g.left>=-1&&g.right<=g.width+1&&g.top>=-1&&g.bottom<=g.height+1&&g.scrollWidth<=g.clientWidth+1,label+' '+JSON.stringify(g))}
function mobileAligned(g,label){fits(g,label);assert(g.fields.every(f=>Math.abs(f.height-48)<0.1&&f.font>=16),label+' fields '+JSON.stringify(g));assert(g.closeWidth>=44,label+' close target');assert(g.eyes.every(e=>e.width>=44&&Math.abs(e.height-48)<0.1&&e.center<1),label+' password alignment')}
try{
  for(const theme of ['light','dark']){
    const baseline=await make(before,{theme})
    const original=await geometry(baseline.dialog)
    assert(original.fields.some(f=>f.height<48),'Reproduce baseline undersized mobile fields')
    await shot(baseline.page,'profile-before-'+theme)
    await password(baseline.dialog);const oldPassword=await geometry(baseline.dialog)
    await shot(baseline.page,'password-before-'+theme)
    results.push({kind:'baseline',theme,profile:original,password:oldPassword})
    await baseline.context.close()
    for(const width of [320,393,430]){
      const run=await make(after,{width,height:width===320?667:852,theme})
      const profile=await geometry(run.dialog);mobileAligned(profile,'profile '+width)
      assert(await run.dialog.getByLabel('Email',{exact:true}).getAttribute('readonly')!==null)
      assert(await run.dialog.getByLabel('Vai trò',{exact:true}).getAttribute('readonly')!==null)
      if(width===393)await shot(run.page,'profile-after-'+theme)
      await password(run.dialog);const pass=await geometry(run.dialog);mobileAligned(pass,'password '+width)
      if(width===393)await shot(run.page,'password-after-'+theme)
      const current=run.dialog.locator('input[name="current_password"]')
      await current.fill('Synthetic-old-123')
      await run.dialog.getByRole('button',{name:'Hiện mật khẩu hiện tại',exact:true}).click();assert.equal(await current.getAttribute('type'),'text')
      await run.dialog.getByRole('button',{name:'Ẩn mật khẩu hiện tại',exact:true}).click();assert.equal(await current.getAttribute('type'),'password')
      results.push({kind:'mobile',width,theme,profile,pass,readOnlyIdentity:true,passwordToggle:true})
      assert.deepEqual(run.writes,[])
      await run.page.keyboard.press('Escape');await run.dialog.waitFor({state:'detached'})
      await run.context.close()
    }
  }
  for(const role of ['viewer','analyst','admin'])for(const theme of ['light','dark']){
    const reference=[]
    for(const [origin,label]of [[before,'before'],[after,'after']]){
      const run=await make(origin,{role,theme,mobile:false,width:1440,height:1000})
      for(const [index,tab]of ['profile','password'].entries()){
        if(index)await password(run.dialog)
        const image=await shot(run.page,'desktop-'+role+'-'+tab+'-'+label+'-'+theme)
        if(label==='before')reference[index]=image
        else assert(reference[index].equals(image),'Desktop changed '+role+' '+tab+' '+theme)
      }
      await run.context.close()
    }
    results.push({kind:'desktop',role,theme,profilePixelIdentical:true,passwordPixelIdentical:true})
  }
  for(const role of ['viewer','admin']){
    const run=await make(after,{role,width:320,long:true})
    await run.page.addStyleTag({content:'.workspace-dialog label,.workspace-dialog input,.workspace-dialog button{font-size:20px!important}'})
    mobileAligned(await geometry(run.dialog),'long identity '+role)
    await password(run.dialog);mobileAligned(await geometry(run.dialog),'large text '+role)
    for(const [width,height]of [[393,360],[852,393]]){
      await run.page.setViewportSize({width,height})
      // WebKit reports innerWidth before recalculating mobile viewport units; wait for that layout.
      await run.page.waitForFunction(()=>{
        const el=document.querySelector('[role="dialog"]'),box=el.getBoundingClientRect()
        return Math.abs(box.width-Math.min(innerWidth-32,440))<1&&box.height<=innerHeight-23
      },null,{timeout:5000})
      fits(await geometry(run.dialog),'short/landscape '+role)
      const submit=run.dialog.locator('.form-stack button[type="submit"]')
      await submit.scrollIntoViewIfNeeded();assert(await submit.isVisible())
      const box=await submit.boundingBox();assert(box.y>=0&&box.y+box.height<=height+1,'Footer remains reachable')
    }
    await shot(run.page,'landscape-large-text-'+role)
    assert.deepEqual(run.writes,[]);await run.context.close()
    results.push({kind:'stress',role,longIdentity:true,textPx:20,shortViewport:true,landscape:true,footerReachable:true})
  }
  {
    const run=await make(after)
    await run.dialog.locator('input[name="full_name"]').fill('Tên hiển thị kiểm thử')
    await run.dialog.getByRole('button',{name:'Lưu hồ sơ',exact:true}).click()
    await run.dialog.getByText('Đã cập nhật hồ sơ cá nhân.',{exact:true}).waitFor()
    assert.deepEqual(run.writes,[{path:'/api/v1/users/me',method:'PATCH',body:{full_name:'Tên hiển thị kiểm thử'}}])
    await password(run.dialog)
    await run.dialog.locator('input[name="current_password"]').fill('Synthetic-old-123')
    await run.dialog.locator('input[name="new_password"]').fill('Synthetic-new-456')
    await run.dialog.locator('input[name="confirm_password"]').fill('Synthetic-mismatch-789')
    const submit=run.dialog.locator('.form-stack button[type="submit"]')
    await submit.click();await run.dialog.getByText('Xác nhận mật khẩu mới không khớp.',{exact:true}).waitFor()
    assert.equal(run.writes.length,1,'Invalid password confirmation must not reach API')
    await run.dialog.locator('input[name="confirm_password"]').fill('Synthetic-new-456')
    await submit.click();await run.dialog.getByText('Mật khẩu hiện tại không đúng.',{exact:true}).waitFor()
    run.accept();await submit.click()
    await run.dialog.waitFor({state:'detached'})
    await run.page.waitForFunction(()=>sessionStorage.getItem('riskdesk-session')===null)
    await run.page.getByRole('link',{name:'Đăng nhập',exact:true}).first().click()
    await run.page.getByText('Đã đổi mật khẩu thành công. Vui lòng đăng nhập lại bằng mật khẩu mới.',{exact:true}).waitFor()
    assert(run.writes.some(r=>r.path==='/api/v1/auth/logout'))
    await run.context.close()
    results.push({kind:'mocked-form-contract',profilePatch:true,readOnlyRole:true,mismatchBlocked:true,serverError:true,passwordLogout:true,realWrites:0})
  }
  {
    assert.deepEqual(await(await fetch(after+'/manifest.webmanifest')).json(),await(await fetch(before+'/manifest.webmanifest')).json(),'Manifest must remain unchanged')
    workerBrowser=await chromium.launch()
    const context=await workerBrowser.newContext({viewport:{width:393,height:852}}),page=await context.newPage()
    await page.goto(after+'/#/install',{waitUntil:'networkidle'})
    const urls=await page.evaluate(async()=>{
      await Promise.race([navigator.serviceWorker.ready,new Promise((_,reject)=>setTimeout(()=>reject(Error('SW readiness timed out')),30000))])
      const urls=[];for(const key of await caches.keys())for(const req of await(await caches.open(key)).keys())urls.push(req.url);return urls
    })
    assert(urls.length>=57&&urls.every(u=>!u.includes('/api/')&&!u.endsWith('/ready')))
    await context.setOffline(true);await page.reload({waitUntil:'domcontentloaded'});await page.locator('.mobile-install-steps').waitFor()
    await context.close();results.push({kind:'pwa',manifestUnchanged:true,staticCache:urls.length,apiNotCached:true,offlineShell:true,engine:'chromium'})
  }
  assert.deepEqual(errors,[])
}finally{
  await fs.writeFile(out+'/results.json',JSON.stringify({before,after,results,errors},null,2))
  await browser.close();await workerBrowser?.close()
}
console.log(JSON.stringify({after,cases:results.length,errors}))
