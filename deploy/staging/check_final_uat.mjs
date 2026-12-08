// Real Preview + real Staging API. No route fulfillment or mock responses.
import assert from 'node:assert/strict'
import {createRequire} from 'node:module'
import {randomUUID} from 'node:crypto'
import fs from 'node:fs/promises'
const {webkit,devices}=createRequire(new URL('../../frontend/package.json',import.meta.url))('@playwright/test')
const preview='https://riskdesk-6fcpagwz7-pth-aimy04s-projects.vercel.app'
const out='pwa-final-uat-results',results=[],errors=[],apiStatuses={}
await fs.mkdir(out,{recursive:true})
const browser=await webkit.launch()
let auth,fixture
const pause=()=>new Promise(resolve=>setTimeout(resolve,1800))
async function context(mobile,standalone=false){
  const ctx=await browser.newContext(mobile?devices['iPhone 13']:{viewport:{width:1440,height:900}})
  await ctx.addInitScript(({auth,standalone})=>{
    localStorage.setItem('riskdesk-intro-seen','1')
    if(auth)sessionStorage.setItem('riskdesk-session',JSON.stringify({token:auth.access_token,expiresAt:Date.now()+1800000,user:auth.user_info}))
    if(standalone)Object.defineProperty(navigator,'standalone',{get:()=>true})
  },{auth,standalone})
  const page=await ctx.newPage()
  page.on('pageerror',err=>errors.push(err.message))
  page.on('response',response=>{
    const path=new URL(response.url()).pathname
    if(path.startsWith('/api/')||path==='/ready'){
      const status=response.status();apiStatuses[status]=(apiStatuses[status]??0)+1
      if(status>=500||status===429)errors.push('HTTP '+status+' '+path)
    }
  })
  return {ctx,page}
}
async function visit(page,path,label){
  await pause()
  await page.goto(preview+'/#'+path,{waitUntil:'networkidle'})
  await page.locator('main h1').first().waitFor({timeout:90000})
  await page.waitForFunction(()=>!document.querySelector('.page .data-state.loading, .page .widget-placeholder'),null,{timeout:90000})
  const dims=await page.evaluate(()=>({width:innerWidth,scroll:document.documentElement.scrollWidth}))
  assert(dims.scroll<=dims.width+1,label+' overflow')
  assert.equal(await page.getByText('Không thể tải dữ liệu',{exact:true}).count(),0,label+' failed data panel')
  results.push({label,path,layout:true})
}
try{
  assert.equal((await fetch(preview+'/ready')).status,200)
  const manifest=await(await fetch(preview+'/manifest.webmanifest')).json()
  assert.equal(manifest.display,'standalone');assert(manifest.icons.length>=2)
  for(const icon of manifest.icons)assert.equal((await fetch(new URL(icon.src,preview))).status,200)
  results.push({label:'manifest/icons',standalone:true})
  for(const mobile of [false,true]){
    const {ctx,page}=await context(mobile)
    for(const path of ['/','/login','/register','/forgot-password','/companies','/admin']){
      await visit(page,path,'guest '+mobile)
      if(['/companies','/admin'].includes(path))await page.getByRole('heading',{name:'Cần đăng nhập',exact:true}).waitFor()
    }
    await page.screenshot({path:out+'/guest-'+mobile+'.png'})
    await ctx.close()
  }
  const initial=await context(true),page=initial.page
  fixture='pwa-final-ui-'+Date.now()+'-'+randomUUID().slice(0,6)+'@example.test'
  const password='Stage-'+randomUUID()
  await page.goto(preview+'/#/register',{waitUntil:'networkidle'})
  await page.locator('input[name="name"]').fill('Nghiệm thu RiskDesk')
  await page.locator('input[name="email"]').fill(fixture)
  await page.locator('input[name="password"]').fill(password)
  await page.locator('input[name="confirm_password"]').fill(password)
  const response=page.waitForResponse(r=>new URL(r.url()).pathname==='/api/v1/auth/register'&&r.request().method()==='POST')
  await page.getByRole('button',{name:'Tạo tài khoản',exact:true}).click()
  const registered=await response;assert.equal(registered.status(),201)
  auth=await registered.json();assert.equal(auth.user_info.role,'analyst')
  await visit(page,'/','real UI registration')
  await initial.ctx.close()
  const registrationAuth=auth
  auth=undefined
  const login=await context(true)
  await login.page.goto(preview+'/#/login',{waitUntil:'networkidle'})
  await login.page.locator('input[name="email"]').fill(fixture)
  await login.page.locator('input[name="password"]').fill(password)
  const loginResponse=login.page.waitForResponse(r=>new URL(r.url()).pathname==='/api/v1/auth/login'&&r.request().method()==='POST')
  await login.page.getByRole('button',{name:'Đăng nhập',exact:true}).click()
  const signedIn=await loginResponse;assert.equal(signedIn.status(),200)
  auth=await signedIn.json();assert.equal(auth.user_info.id,registrationAuth.user_info.id)
  await visit(login.page,'/','real UI login')
  await fetch(preview+'/api/v1/auth/logout',{method:'POST',headers:{Authorization:'Bearer '+registrationAuth.access_token}})
  await login.ctx.close()
  for(const mobile of [false,true]){
    const {ctx,page}=await context(mobile)
    for(const path of ['/','/companies','/companies/FPT','/analytics','/screening','/compare?companies=FPT,AAA','/scoring','/bankruptcy','/watchlists','/alerts','/reports','/more','/admin']){
      await visit(page,path,'member '+mobile)
      if(path==='/admin')await page.getByText('Cần quyền quản trị',{exact:true}).waitFor()
    }
    await page.screenshot({path:out+'/member-'+mobile+'.png'})
    if(mobile){
      await visit(page,'/more','standalone before')
      await page.locator('.mobile-menu-group a[href="#/install"]').waitFor()
      // A standalone OS flag persists across reloads; a document-only override does not.
      await ctx.addInitScript(()=>Object.defineProperty(navigator,'standalone',{get:()=>true,configurable:true}))
      await page.reload({waitUntil:'networkidle'})
      assert.equal(await page.locator('.mobile-menu-group a[href="#/install"]').count(),0)
      results.push({label:'navigator.standalone simulated',installHidden:true})
    }
    await ctx.close()
  }
  const offline=await context(true,true)
  await visit(offline.page,'/more','standalone simulated')
  assert.equal(await offline.page.locator('.mobile-menu-group a[href="#/install"]').count(),0)
  const cached=await offline.page.evaluate(async()=>{
    await navigator.serviceWorker.ready
    const urls=[]
    for(const name of await caches.keys())for(const req of await(await caches.open(name)).keys())urls.push(req.url)
    return urls
  })
  assert(cached.length>0&&cached.every(url=>!url.includes('/api/')))
  await offline.ctx.setOffline(true)
  await offline.page.reload({waitUntil:'domcontentloaded'})
  await offline.page.locator('main h1').first().waitFor()
  await offline.ctx.setOffline(false)
  results.push({label:'offline shell',apiNeverCached:true,resources:cached.length})
  await offline.ctx.close()
  const logout=await fetch(preview+'/api/v1/auth/logout',{method:'POST',headers:{Authorization:'Bearer '+auth.access_token}})
  assert.equal(logout.status,204)
  const expired=await context(true)
  await visit(expired.page,'/companies','revoked session')
  assert.equal((await expired.page.request.get(preview+'/api/v1/auth/me',{headers:{Authorization:'Bearer '+auth.access_token}})).status(),401)
  await expired.ctx.close()
  assert.deepEqual(errors,[])
}finally{
  if(auth)await fetch(preview+'/api/v1/auth/logout',{method:'POST',headers:{Authorization:'Bearer '+auth.access_token}})
  await browser.close()
  await fs.writeFile(out+'/results.json',JSON.stringify({preview,fixture,results,errors,apiStatuses,physicalIPhone:false},null,2))
}
console.log(JSON.stringify({passed:results.length,errors:errors.length}))
