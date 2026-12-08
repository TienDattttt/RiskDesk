// Read-only browser QA. Private UI sessions/data are mocked only inside Playwright.
import assert from 'node:assert/strict'
import {createRequire} from 'node:module'
import fs from 'node:fs/promises'
const {webkit,chromium,devices}=createRequire(new URL('../../frontend/package.json',import.meta.url))('@playwright/test')
const preview=process.env.PWA_PREVIEW_URL?.replace(/\/$/,'')
const before='https://riskdesk-m4mjzmc41-pth-aimy04s-projects.vercel.app'
const staging='https://idol-convicted-define-blogs.trycloudflare.com'
assert(/^https:\/\/riskdesk-[a-z0-9]+-pth-aimy04s-projects\.vercel\.app$/.test(preview))
const dir='pwa-browser-results',results=[],errors=[]
await fs.mkdir(dir,{recursive:true})
const browser=await webkit.launch()
let cacheBrowser
const overviewResponse=await fetch(preview+'/api/v1/public/overview')
assert.equal(overviewResponse.status,200,'Preview proxy public API')
assert.match(overviewResponse.headers.get('cache-control')??'',/no-store/)
const overview=await overviewResponse.json()
const privateResponse=await fetch(preview+'/api/v1/watchlists')
assert.equal(privateResponse.status,401,'Proxy must preserve backend authentication')
results.push({kind:'live-read-only-api',publicStatus:200,privateStatus:401,total:overview.summary.total_companies,uncached:true})
async function make(origin,{role=null,width=1440,theme='light',standalone=null,mobile=false,ua=null}={}){
  const context=await browser.newContext({...mobile?devices['iPhone 13']:{},viewport:{width,height:mobile?844:1000},colorScheme:theme,serviceWorkers:'block',...ua?{userAgent:ua}:{}})
  const user={id:987654,email:'ui-only@example.test',full_name:'Nguyễn Minh Anh',role}
  await context.addInitScript(({role,user,theme,standalone})=>{
    localStorage.setItem('riskdesk-appearance',theme)
    localStorage.setItem('riskdesk-intro-seen','1')
    if(role)sessionStorage.setItem('riskdesk-session',JSON.stringify({token:'ui-test-not-a-real-token',expiresAt:Date.now()+3600000,user}))
    if(standalone==='navigator')Object.defineProperty(navigator,'standalone',{get:()=>true})
    if(standalone==='media'){
      const native=window.matchMedia.bind(window)
      window.matchMedia=query=>query==='(display-mode: standalone)'?Object.assign(new EventTarget(),{matches:true,media:query}):native(query)
    }
  },{role,user,theme,standalone})
  await context.route('**/*',route=>{
    const req=route.request(),url=new URL(req.url())
    if(![origin,staging].includes(url.origin)){errors.push('Unexpected origin '+url.origin);return route.abort()}
    if(url.pathname.startsWith('/api/')||url.pathname==='/ready'){
      assert.equal(req.method(),'GET','Read-only QA must not write data')
      let body
      if(url.pathname==='/ready')body={status:'ready'}
      else if(url.pathname==='/api/v1/auth/me')body=user
      else if(url.pathname==='/api/v1/public/overview')body=overview
      else if(url.pathname==='/api/v1/companies')body={items:[],page:1,page_size:30,total:0}
      else body=[]
      return route.fulfill({status:200,contentType:'application/json',body:JSON.stringify(body)})
    }
    return route.continue()
  })
  const page=await context.newPage()
  page.on('pageerror',e=>errors.push(e.message))
  return {context,page}
}
async function visit(page,origin,path='/'){
  await page.goto(origin+'/#'+path,{waitUntil:'networkidle'})
  await page.locator('main h1').first().waitFor()
  await page.evaluate(()=>document.fonts.ready)
  await page.waitForFunction(()=>!document.querySelector('.data-state.loading,.widget-placeholder'))
}
async function fits(page,label){assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1),label+' overflow')}
async function shot(page,name){
  // SW is intentionally blocked in mock contexts. Dismiss its test-only notice through the UI.
  const notice=page.locator('.pwa-notice').filter({hasText:'Chưa bật được chế độ mở lại khi mất mạng'})
  if(await notice.count())await notice.getByRole('button',{name:'Đóng',exact:true}).click()
  return page.screenshot({path:dir+'/'+name+'.png',fullPage:true,animations:'disabled',scale:'css'})
}
async function searchGeometry(page,selector){return page.locator(selector).evaluate(el=>{
  const icon=el.querySelector('svg').getBoundingClientRect(),input=el.querySelector('input'),box=input.getBoundingClientRect()
  return {inset:icon.left-box.left,center:Math.abs(icon.top+icon.height/2-box.top-box.height/2),padding:parseFloat(getComputedStyle(input).paddingLeft),height:box.height}
})}
try{
  for(const theme of ['light','dark']){
    for(const [origin,label]of [[before,'before'],[preview,'after']]){
      const {context,page}=await make(origin,{theme})
      await visit(page,origin);await fits(page,'desktop '+label)
      if(label==='after'){
        assert.equal(await page.locator('.public-desktop-header nav').count(),1)
        assert.equal(await page.locator('.guest-desktop-nav').count(),0)
        assert.equal(await page.locator('.kpi-strip-card').count(),4)
        assert.equal(await page.locator('.kpi-strip-card strong').first().innerText(),new Intl.NumberFormat('vi-VN').format(overview.summary.total_companies))
        assert.equal(await page.locator('.public-distribution-panel li').count(),3)
        await page.getByRole('button',{name:'Cơ cấu',exact:true}).click()
        await page.locator('.stacked-trend-plot').waitFor()
        await page.getByRole('button',{name:'Xu hướng',exact:true}).click()
      }
      await shot(page,'desktop-'+label+'-'+theme)
      if(label==='after'){
        await page.locator('.public-member-tools a[href="#/watchlists"]').click()
        await page.getByRole('heading',{name:'Cần đăng nhập',exact:true}).waitFor()
        assert.equal(await page.locator('.public-desktop-header a[href="#/login"]').count(),1)
      }
      await context.close()
    }
    for(const width of [900,1024,1280]){
      const {context,page}=await make(preview,{theme,width});await visit(page,preview);await fits(page,'desktop '+width);await context.close()
    }
    results.push({kind:'guest-desktop',theme,widths:[900,1024,1280,1440],realSnapshot:true,chartModes:2,protectedGate:true})
  }
  for(const role of ['viewer','analyst','admin'])for(const theme of ['light','dark']){
    let reference
    for(const [origin,label]of [[before,'before'],[preview,'after']]){
      const {context,page}=await make(origin,{role,theme});await visit(page,origin,'/more')
      const image=await shot(page,'private-desktop-'+role+'-'+label+'-'+theme)
      if(reference)assert(reference.equals(image),'Signed-in desktop pixel regression '+role+' '+theme)
      else reference=image
      await context.close()
    }
    results.push({kind:'signed-in-desktop',role,theme,pixelIdentical:true})
  }
  for(const width of [320,375,430])for(const theme of ['light','dark']){
    for(const [origin,label]of [[before,'before'],[preview,'after']]){
      if(label==='before'&&width!==375)continue
      const {context,page}=await make(origin,{role:'analyst',mobile:true,width,theme})
      await visit(page,origin,'/companies');await fits(page,'search '+label+' '+width)
      const geometry=await searchGeometry(page,'.company-directory .search-input')
      if(label==='after'){
        assert(Math.abs(geometry.inset-14)<1&&geometry.center<1&&geometry.padding===44&&geometry.height===48,JSON.stringify(geometry))
        const heights=await page.locator('.company-directory .panel-toolbar').evaluate(el=>[el.querySelector('.search-input input'),el.querySelector('.select-field select'),el.querySelector('.segmented')].map(e=>e.getBoundingClientRect().height))
        assert(heights.every(h=>h>=48&&h<=50),'Controls height '+heights)
        results.push({kind:'mobile-search',width,theme,geometry,heights})
      }
      if(width===375)await shot(page,'search-'+label+'-'+theme)
      await page.getByRole('button',{name:'Tìm doanh nghiệp',exact:true}).click()
      await page.locator('.search-dialog').waitFor()
      const dialog=await searchGeometry(page,'.search-dialog .search-input')
      if(label==='after')assert(Math.abs(dialog.inset-14)<1&&dialog.center<1&&dialog.padding===44,'Dialog alignment '+JSON.stringify(dialog))
      await fits(page,'dialog '+width);await context.close()
    }
  }
  for(const role of [null,'viewer','analyst','admin'])for(const standalone of [null,'media','navigator']){
    const {context,page}=await make(preview,{role,mobile:true,width:390,standalone})
    await visit(page,preview,role?'/more':'/install')
    if(role){
      assert.equal(await page.locator('.mobile-more-page a[href="#/install"]').count(),standalone?0:1,'Install entry '+role+' '+standalone)
      if(standalone)assert.equal(await page.locator('.mobile-menu-group').last().locator(':scope > *').count(),1,'No empty install row')
      if(role==='analyst')await shot(page,'more-'+(standalone??'safari'))
      await visit(page,preview,'/install')
    }
    assert.equal(await page.locator('.mobile-install-steps').count(),standalone?0:1,'Install steps '+role+' '+standalone)
    if(standalone&&!role){
      await visit(page,preview);assert.equal(await page.locator('a[href="#/install"]').count(),0)
    }
    await fits(page,'install '+role+' '+standalone)
    results.push({kind:'install-state',role:role??'guest',standalone:standalone??'safari',hidden:!!standalone})
    await context.close()
  }
  // A live media change must hide the entry immediately, without login/reload/storage flags.
  {
    const {context,page}=await make(preview,{role:'analyst',mobile:true,width:390})
    await context.addInitScript(()=>{
      const native=window.matchMedia.bind(window),media=Object.assign(new EventTarget(),{matches:false,media:'(display-mode: standalone)'})
      window.matchMedia=query=>query===media.media?media:native(query)
      window.__enterStandalone=()=>{media.matches=true;media.dispatchEvent(new Event('change'))}
    })
    await visit(page,preview,'/more');assert.equal(await page.locator('main a[href="#/install"]').count(),1)
    await page.evaluate(()=>window.__enterStandalone())
    await page.locator('main a[href="#/install"]').waitFor({state:'detached'})
    results.push({kind:'live-display-mode-change',passed:true});await context.close()
  }
  {
    const ua=devices['iPhone 13'].userAgent.replace(/Version\/[\d.]+/,'CriOS/130.0.0.0')
    const {context,page}=await make(preview,{role:'analyst',mobile:true,width:390,ua})
    await visit(page,preview,'/more');assert.equal(await page.locator('main a[href="#/install"]').count(),0)
    await visit(page,preview,'/install');assert.equal(await page.locator('.mobile-install-steps').count(),0)
    results.push({kind:'unsupported-ios-browser',guidanceHidden:true});await context.close()
  }
  {
    // Verify the real worker separately from UI mocks, in Chromium's automation-supported SW context.
    cacheBrowser=await chromium.launch()
    const context=await cacheBrowser.newContext({viewport:{width:390,height:844}})
    const page=await context.newPage()
    await page.goto(preview+'/#/install',{waitUntil:'networkidle'})
    const manifest=await(await fetch(preview+'/manifest.webmanifest')).json()
    assert.equal(manifest.display,'standalone')
    const cache=await page.evaluate(async()=>{
      await Promise.race([navigator.serviceWorker.ready,new Promise((_,reject)=>setTimeout(async()=>{
        const registrations=await navigator.serviceWorker.getRegistrations()
        reject(new Error('SW readiness timeout: '+JSON.stringify({registrations:registrations.map(r=>({scope:r.scope,active:r.active?.state,waiting:r.waiting?.state,installing:r.installing?.state})),caches:await caches.keys()})))
      },30000))])
      const urls=[];for(const name of await caches.keys())for(const request of await(await caches.open(name)).keys())urls.push(request.url)
      return urls
    })
    assert(cache.length>=56&&cache.every(url=>!url.includes('/api/')&&!url.endsWith('/ready')))
    await context.setOffline(true);await page.reload({waitUntil:'domcontentloaded'})
    await page.locator('.mobile-install-steps').waitFor()
    results.push({kind:'pwa',engine:'chromium',manifestStandalone:true,offlineShell:true,apiNotCached:true,staticResources:cache.length})
    await context.close()
  }
  assert.deepEqual(errors,[],'Browser errors/unexpected origins')
}finally{
  await fs.writeFile(dir+'/results.json',JSON.stringify({preview,before,results,errors},null,2))
  await browser.close()
  await cacheBrowser?.close()
}
console.log(JSON.stringify({preview,cases:results.length,errors}))
