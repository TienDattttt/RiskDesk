// Existing UI + real cloned backend. No business API response is mocked.
import assert from 'node:assert/strict'
import {createRequire} from 'node:module'
import {createServer} from 'node:http'
import {spawn} from 'node:child_process'
import fs from 'node:fs/promises'
import path from 'node:path'
const require=createRequire('F:/RiskDesk/artifacts/integration-20261209/frontend/package.json')
const {chromium,webkit,devices}=require('@playwright/test')
const root='F:/RiskDesk/artifacts/release-readiness',privateRoot='F:/RiskDesk/artifacts/readiness-private'
const auth=JSON.parse(await fs.readFile(privateRoot+'/browser-auth.json','utf8'))
const dist=root+'/results/frontend-dist',origin='http://127.0.0.1:18490'
const api='http://127.0.0.1:18491',officialApi='https://api-52-77-1-54.sslip.io'
const baseWorker=await fs.readFile(dist+'/sw.js','utf8'),retire=await fs.readFile(root+'/deploy/release/retire-worker.js','utf8')
let phase=1
const checks=[],errors=[]
const mime={'.html':'text/html','.js':'application/javascript','.css':'text/css','.json':'application/json','.webmanifest':'application/manifest+json','.png':'image/png','.woff':'font/woff','.woff2':'font/woff2'}
const server=createServer(async(req,res)=>{
  try{
    const url=new URL(req.url,origin)
    if(url.pathname==='/sw.js'){
      res.writeHead(200,{'Content-Type':'application/javascript','Cache-Control':'no-store'})
      return res.end(phase===4?retire:baseWorker.replace(/const CACHE = CACHE_PREFIX \+ '[^']+'/,"const CACHE = CACHE_PREFIX + 'readiness-"+phase+"'"))
    }
    const servingRoot=phase===4?root+'/results/legacy-dist':dist
    let file=path.resolve(servingRoot,'.'+decodeURIComponent(url.pathname==='/'?'/index.html':url.pathname))
    assert(file.startsWith(path.resolve(servingRoot)+path.sep))
    const body=await fs.readFile(file)
    res.writeHead(200,{'Content-Type':mime[path.extname(file)]||'application/octet-stream','Cache-Control':'no-store'})
    res.end(body)
  }catch{res.writeHead(404);res.end('Not found')}
})
await new Promise(resolve=>server.listen(18490,'127.0.0.1',resolve))
async function realCloneHttp(request) {
  const code=`import sys,json,urllib.request,urllib.error,base64
v=json.load(sys.stdin)
assert v['path'].startswith('/api/') or v['path'] in ('/ready','/health')
r=urllib.request.Request('http://127.0.0.1:8000'+v['path'],data=v['body'].encode() if v['body'] else None,headers=v['headers'],method=v['method'])
try: response=urllib.request.urlopen(r,timeout=60)
except urllib.error.HTTPError as error: response=error
print(json.dumps({'status':response.status,'headers':dict(response.headers),'body':base64.b64encode(response.read()).decode()}))`
  return await new Promise((resolve,reject)=>{
    const child=spawn('docker',['exec','-i','riskdesk-readiness-api-new','python','-c',code],{windowsHide:true})
    let out='',err=''
    child.stdout.on('data',value=>out+=value);child.stderr.on('data',value=>err+=value)
    child.on('error',reject)
    child.on('close',status=>{if(status!==0)return reject(new Error('Local clone transport failed'));try{resolve(JSON.parse(out))}catch{reject(new Error('Invalid clone transport response'))}})
    child.stdin.end(JSON.stringify(request))
  })
}
async function context(browser,profile,role,workers='block'){
  const ctx=await browser.newContext({...profile,serviceWorkers:workers})
  await ctx.route(officialApi+'/**',async route=>{
    const url=new URL(route.request().url())
    try {
      const req=route.request()
      const response=await realCloneHttp({path:url.pathname+url.search,method:req.method(),headers:req.headers(),body:req.postData()})
      await route.fulfill({status:response.status,headers:response.headers,body:Buffer.from(response.body,'base64')})
    } catch {errors.push('Clone transport '+url.pathname);await route.abort()}
  })
  await ctx.route('**/*',async route=>{
    const url=new URL(route.request().url())
    if(url.origin===officialApi)return route.fallback()
    assert.equal(url.origin,origin,'Unexpected external network request')
    return route.continue()
  })
  await ctx.addInitScript(({data})=>{
    localStorage.setItem('riskdesk-intro-seen','1')
    if(data)sessionStorage.setItem('riskdesk-session',JSON.stringify({token:data.access_token,expiresAt:Date.now()+600000,user:data.user_info}))
  },{data:role?auth[role]:null})
  const page=await ctx.newPage()
  page.on('pageerror',error=>errors.push(error.message))
  return {ctx,page}
}
async function visit(page,route,accessDenied=false){
  await page.goto(origin+'/#'+route,{waitUntil:'networkidle'})
  await page.locator('main h1').first().waitFor({timeout:45000})
  await page.waitForFunction(()=>!document.querySelector('.data-state.loading,.widget-placeholder'),null,{timeout:45000})
  assert.equal(await page.locator('.screen-recovery').count(),0,'Runtime recovery screen')
  if(accessDenied) await page.getByText('Cần quyền quản trị',{exact:true}).waitFor()
  else assert.equal(await page.locator('.data-state.error').count(),0,'API error rendered at '+route)
  const overflow=await page.evaluate(()=>document.documentElement.scrollWidth>innerWidth+2)
  assert.equal(overflow,false,'Horizontal overflow at '+route)
}
const browsers=[]
try{
  if(process.env.ONLY_SW==='1'){
    const fixtures=JSON.parse(await fs.readFile(privateRoot+'/clone-fixtures.json','utf8'));const account=fixtures.accounts.analyst;const fresh=await realCloneHttp({path:'/api/v1/auth/login',method:'POST',headers:{'content-type':'application/json'},body:JSON.stringify({email:account.email,password:account.password||fixtures.password})});assert.equal(fresh.status,200);auth.analyst=JSON.parse(Buffer.from(fresh.body,'base64').toString())
    const previous=JSON.parse(await fs.readFile(root+'/results/multi-device-browser.json','utf8'));checks.push(...previous.checks.filter(check=>check.route));browsers.push(await chromium.launch({headless:true}))
  }
  for(const [label,engine,profile] of (process.env.ONLY_SW==='1'?[]:[
    ['desktop-chromium',chromium,{viewport:{width:1440,height:900}}],
    ['iphone-webkit',webkit,devices['iPhone 13']],
    ['android-chrome',chromium,devices['Pixel 7']]
  ])){
    const browser=await engine.launch({headless:true});browsers.push(browser)
    for(const [role,routes] of [
      [null,['/','/login','/forgot-password']],
      ['viewer',['/companies/FPT','/watchlists','/reports','/admin']],
      ['analyst',['/screening','/scoring','/bankruptcy','/alerts']],
      ['admin',['/admin']]
    ]){
      const {ctx,page}=await context(browser,profile,role)
      for(const route of routes){
        await visit(page,route,role==='viewer'&&route==='/admin')
        if(role==='viewer'&&route==='/admin')await page.getByText('Cần quyền quản trị',{exact:true}).waitFor()
        checks.push({browser:label,role:role||'guest',route,passed:true,api:'real isolated Production clone'})
      }
      await ctx.close()
    }
  }
  const browser=browsers[0],{ctx,page}=await context(browser,{},null,'allow')
  await page.goto(origin+'/#/register',{waitUntil:'networkidle'})
  await page.evaluate(()=>navigator.serviceWorker.ready)
  await page.waitForFunction(()=>!!navigator.serviceWorker.controller)
  await page.locator('input[name="name"]').fill('Bản nháp chưa lưu')
  await page.evaluate(async()=>{sessionStorage.setItem('riskdesk:draft:readiness','preserve');await(await caches.open('unrelated-cache')).put('/unrelated-marker',new Response('keep'))})
  phase=2
  await page.evaluate(async()=>(await navigator.serviceWorker.getRegistration()).update())
  await page.getByText('Có phiên bản RiskDesk mới.',{exact:false}).waitFor()
  page.once('dialog',dialog=>dialog.dismiss())
  await page.getByRole('button',{name:'Cập nhật ngay',exact:true}).click()
  assert.equal(await page.locator('input[name="name"]').inputValue(),'Bản nháp chưa lưu')
  await page.getByRole('button',{name:'Để sau',exact:true}).click()
  assert.equal(await page.locator('input[name="name"]').inputValue(),'Bản nháp chưa lưu')
  phase=3
  await page.evaluate(async()=>(await navigator.serviceWorker.getRegistration()).update())
  await page.getByText('Có phiên bản RiskDesk mới.',{exact:false}).waitFor()
  const updatedLoad=page.waitForEvent('load')
  page.once('dialog',dialog=>dialog.accept())
  await page.getByRole('button',{name:'Cập nhật ngay',exact:true}).click()
  await updatedLoad
  await page.waitForLoadState('networkidle')
  await page.waitForFunction(async()=>{const keys=await caches.keys();return keys.includes('riskdesk-shell-readiness-3')&&!keys.includes('riskdesk-shell-readiness-1')})
  const cached=await page.evaluate(async()=>{const urls=[];for(const key of await caches.keys())for(const request of await(await caches.open(key)).keys())urls.push(request.url);return urls})
  assert(cached.length>=57&&cached.every(url=>!url.includes('/api/')))
  await ctx.setOffline(true);await page.reload({waitUntil:'domcontentloaded'})
  await page.getByText('Bạn đang ngoại tuyến.',{exact:false}).waitFor()
  await ctx.setOffline(false);await page.reload({waitUntil:'networkidle'})
  await page.evaluate(({data})=>{sessionStorage.setItem('riskdesk-session',JSON.stringify({token:data.access_token,expiresAt:Date.now()+600000,user:data.user_info}));sessionStorage.setItem('riskdesk:draft:readiness','preserve')},{data:auth.analyst})
  const session=await page.evaluate(()=>sessionStorage.getItem('riskdesk-session'))
  phase=4
  await page.evaluate(async()=>(await navigator.serviceWorker.getRegistration()).update())
  await page.waitForFunction(async()=>!(await navigator.serviceWorker.getRegistration())&&(await caches.keys()).every(key=>!key.startsWith('riskdesk-shell-')))
  assert.equal(await page.evaluate(()=>sessionStorage.getItem('riskdesk-session')),session)
  assert.equal(await page.evaluate(()=>sessionStorage.getItem('riskdesk:draft:readiness')),'preserve')
  // Explicit user navigation to the paired legacy artifact drains old shell fetches.
  await page.reload({waitUntil:'networkidle'})
  await page.waitForFunction(()=>window.riskdeskRollbackCleanupComplete===true)
  assert.equal(await page.evaluate(()=>sessionStorage.getItem('riskdesk-session')),session)
  assert.equal(await page.evaluate(()=>sessionStorage.getItem('riskdesk:draft:readiness')),'preserve')
  const remaining=await page.evaluate(()=>caches.keys())
  assert(remaining.includes('unrelated-cache')&&remaining.every(key=>!key.startsWith('riskdesk-shell-')),JSON.stringify(remaining))
  checks.push({browser:'desktop-chromium',kind:'real service worker update/retirement',passed:true,cancelPreservesUnsavedForm:true,deferPreservesForm:true,offlineShell:true,apiNeverCached:true,retirementPreservesSessionAndDrafts:true,unrelatedCachePreserved:true})
  await ctx.close()
  assert.deepEqual(errors,[])
}finally{
  await fs.writeFile(root+'/results/multi-device-browser.json',JSON.stringify({checks,errors,physicalDevices:false,sameOrigin:'isolated localhost',realBackend:true},null,2))
  for(const browser of browsers)await browser.close()
  await new Promise(resolve=>server.close(resolve))
}
console.log(JSON.stringify({passed:checks.length,errors,physicalDevices:false,realBackend:true}))
