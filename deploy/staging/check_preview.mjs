import assert from 'node:assert/strict'
import {createRequire} from 'node:module'
import {randomUUID} from 'node:crypto'
import fs from 'node:fs/promises'
const {webkit,devices}=createRequire(new URL('../../frontend/package.json',import.meta.url))('@playwright/test')
const preview=process.env.PWA_PREVIEW_URL?.replace(/\/$/,'')
assert(preview && /^https:\/\/riskdesk-[a-z0-9]+-pth-aimy04s-projects\.vercel\.app$/.test(preview),'Require the audited new Preview URL')
const api='https://idol-convicted-define-blogs.trycloudflare.com'
const results=[],browser=await webkit.launch()
await fs.mkdir('pwa-browser-results',{recursive:true})
const pause=()=>new Promise(resolve=>setTimeout(resolve,800))
const issues=[]
async function contextFor(width,height,theme,mobile=true){
  const context=await browser.newContext({...mobile?devices['iPhone 13']:{},viewport:{width,height},colorScheme:theme})
  await context.addInitScript(theme=>localStorage.setItem('riskdesk-appearance',theme),theme)
  await context.route('**/*',route=>{
    const origin=new URL(route.request().url()).origin
    if(![preview,api].includes(origin)){issues.push('Unexpected origin '+origin);return route.abort()}
    return route.continue()
  })
  const page=await context.newPage()
  page.on('pageerror',error=>issues.push(error.message))
  return {context,page}
}
async function fits(page,label){
  const layout=await page.evaluate(()=>({width:innerWidth,scroll:document.documentElement.scrollWidth,heading:document.querySelector('.page-heading>div:first-child')?.getBoundingClientRect().height??0}))
  assert(layout.scroll<=layout.width+1,label+' overflow '+JSON.stringify(layout))
  assert(layout.heading<240,label+' oversized heading '+layout.heading)
}
async function shot(page,name){await page.screenshot({path:'pwa-browser-results/'+name+'.png',fullPage:true})}
async function settled(page){
  await page.evaluate(()=>new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(resolve))))
  await page.locator('main h1').first().waitFor()
  await page.waitForFunction(()=>!document.querySelector('.page .data-state.loading, .page .widget-placeholder'),null,{timeout:90000})
}
let token,watchlist,rule
async function apiRequest(method,path,body,expected=200){
  const response=await fetch(api+path,{method,headers:{'Content-Type':'application/json',...token?{Authorization:'Bearer '+token}:{}},...body?{body:JSON.stringify(body)}:{}})
  assert.equal(response.status,expected,method+' '+path)
  return response.status===204?null:response.json()
}
try{
  for(const [width,height] of [[320,667],[375,812],[430,932]])for(const theme of ['light','dark']){
    const {context,page}=await contextFor(width,height,theme)
    await page.goto(preview,{waitUntil:'networkidle'})
    await page.getByRole('button',{name:'Bắt đầu',exact:true}).click()
    await page.getByRole('heading',{name:'Tổng quan thị trường',exact:true}).waitFor()
    await page.locator('.public-overview .kpi-strip-card').first().waitFor()
    await fits(page,'guest '+width+' '+theme)
    assert(await page.evaluate(()=>scrollY<5),'Start must reset scroll position')
    const metrics=await page.locator('.public-overview .kpi-strip').evaluate(el=>getComputedStyle(el).gridTemplateColumns.split(' ').length)
    assert.equal(metrics,2,'Mobile metric columns')
    await shot(page,'guest-'+width+'-'+theme)
    await page.locator('.mobile-bottom-nav a[href="#/watchlists"]').click()
    await page.getByRole('heading',{name:'Cần đăng nhập',exact:true}).waitFor()
    await fits(page,'gate '+width)
    for(const path of ['/login','/register','/forgot-password']){
      await page.goto(preview+'/#'+path,{waitUntil:'networkidle'})
      assert(await page.locator('input').count()>0,'Missing form '+path)
      await fits(page,path+' '+width+' '+theme)
      if(width===375)await shot(page,path.slice(1)+'-'+theme)
    }
    await page.goto(preview+'/#/install',{waitUntil:'networkidle'})
    await page.getByRole('heading',{name:'Cài RiskDesk trên iPhone',exact:true}).waitFor()
    await fits(page,'install '+width)
    const cache=await page.evaluate(async()=>{
      const reg=await navigator.serviceWorker.ready,urls=[]
      for(const name of await caches.keys())for(const req of await(await caches.open(name)).keys())urls.push(req.url)
      return {active:!!reg.active,urls}
    })
    assert(cache.active&&cache.urls.length>=56)
    assert(cache.urls.every(url=>url.startsWith(preview)&&!url.includes('/api/')))
    await context.setOffline(true);await page.reload({waitUntil:'domcontentloaded'})
    await page.getByRole('heading',{name:'Cài RiskDesk trên iPhone',exact:true}).waitFor()
    await context.setOffline(false)
    results.push({kind:'guest',width,height,theme,intro:true,twoColumnMetrics:true,accountForms:true,gate:true,offlineShell:true,staticCacheResources:cache.urls.length})
    await context.close()
  }
  const address='pwa-ui-'+Date.now()+'-'+randomUUID().slice(0,6)+'@example.test',password='Stage-'+randomUUID()
  const {context,page}=await contextFor(390,844,'light')
  await page.goto(preview+'/#/register',{waitUntil:'networkidle'})
  await page.locator('input[name="name"]').fill('Kiểm thử giao diện PWA')
  await page.locator('input[name="email"]').fill(address)
  await page.locator('input[name="password"]').fill(password)
  await page.locator('input[name="confirm_password"]').fill(password)
  const registered=page.waitForResponse(r=>r.url()===api+'/api/v1/auth/register'&&r.request().method()==='POST')
  await page.getByRole('button',{name:'Tạo tài khoản',exact:true}).click()
  const response=await registered;assert.equal(response.status(),201)
  const auth=await response.json();assert.equal(auth.user_info.role,'analyst');token=auth.access_token
  await page.getByRole('heading',{name:'Góc nhìn rủi ro',exact:true}).waitFor()
  await settled(page);await fits(page,'member dashboard');await shot(page,'member-dashboard-light')
  watchlist=await apiRequest('POST','/api/v1/watchlists',{name:'Danh mục kiểm thử giao diện'},201)
  await apiRequest('POST','/api/v1/watchlists/'+watchlist.id+'/items',{ticker:'AAA'},201)
  rule=await apiRequest('POST','/api/v1/alerts/rules',{name:'Quy tắc kiểm thử giao diện',rule_type:'score_threshold',config:{threshold:0.6}},201)
  const paths=['/companies','/companies/AAA','/watchlists','/watchlists/'+watchlist.id,'/alerts','/analytics','/screening','/compare?companies=AAA,AAM','/scoring','/bankruptcy','/reports','/more','/install']
  for(const path of paths){
    await pause();await page.goto(preview+'/#'+path,{waitUntil:'networkidle'})
    await settled(page)
    assert(await page.locator('h1').count()>0,'Missing heading '+path)
    await fits(page,'member '+path)
    const failures=await page.getByText('Không thể tải dữ liệu',{exact:true}).count()
    assert.equal(failures,0,'Failed API panel on '+path)
    if(path==='/companies'){
      await page.locator('.mobile-company-row').first().waitFor()
      assert.equal(await page.locator('.company-directory .table-region').count(),0)
      assert(await page.getByText(/Năm tài chính 20/).count()>0)
    }
    if(path==='/more'){
      await page.getByText('Kiểm thử giao diện PWA',{exact:true}).waitFor()
      assert.equal(await page.locator('.mobile-menu-group').count(),2)
    }
    await shot(page,'member-'+path.replace(/[^a-z0-9]+/gi,'-')+'-light')
    results.push({kind:'member',width:390,theme:'light',path,layout:true,apiPanels:true})
  }
  await page.getByRole('button',{name:'Chuyển sang giao diện tối',exact:true}).click()
  for(const path of ['/companies','/companies/AAA','/more','/bankruptcy']){
    await pause();await page.goto(preview+'/#'+path,{waitUntil:'networkidle'})
    await settled(page)
    // Hash navigation keeps the current document and its theme; full loads run the init script.
    if(await page.evaluate(()=>document.documentElement.dataset.theme)!=='dark')
      await page.getByRole('button',{name:'Chuyển sang giao diện tối',exact:true}).click()
    assert.equal(await page.evaluate(()=>document.documentElement.dataset.theme),'dark')
    await fits(page,'member dark '+path);await shot(page,'member-'+path.replace(/[^a-z0-9]+/gi,'-')+'-dark')
    results.push({kind:'member',width:390,theme:'dark',path,layout:true})
  }
  await page.setViewportSize({width:844,height:390});await fits(page,'landscape')
  await page.setViewportSize({width:1440,height:900})
  await page.goto(preview+'/#/companies',{waitUntil:'networkidle'})
  await page.locator('.company-directory .table-region').waitFor()
  assert.equal(await page.locator('.mobile-company-list').count(),0)
  await fits(page,'desktop');await shot(page,'desktop-companies')
  results.push({kind:'desktop',width:1440,tablePreserved:true})
  await context.close()
  assert.deepEqual(issues,[],'Browser errors or unexpected origin')
}finally{
  if(token){
    if(rule)await apiRequest('DELETE','/api/v1/alerts/rules/'+rule.id,undefined,204)
    if(watchlist)await apiRequest('DELETE','/api/v1/watchlists/'+watchlist.id,undefined,204)
    await apiRequest('POST','/api/v1/auth/logout',undefined,204)
  }
  await browser.close()
  await fs.writeFile('pwa-browser-results/results.json',JSON.stringify({preview,results,issues},null,2))
}
console.log(JSON.stringify({preview,passed:results.length,results}))
