// Isolated localhost mirror of frozen Preview assets. API responses are proxied,
// never mocked; only the local worker cache version changes between test phases.
import assert from 'node:assert/strict'
import {createRequire} from 'node:module'
import {createServer} from 'node:http'
import fs from 'node:fs/promises'
const {chromium}=createRequire(new URL('../../frontend/package.json',import.meta.url))('@playwright/test')
const preview='https://riskdesk-6fcpagwz7-pth-aimy04s-projects.vercel.app'
const worker=await(await fetch(preview+'/sw.js')).text()
assert(worker.includes("const CACHE = CACHE_PREFIX + '"))
let phase=1,browser
const memory=new Map(),errors=[]
const server=createServer(async(req,res)=>{
  try{
    assert.equal(req.method,'GET','Update test must not write to any API')
    const path=req.url
    if(path==='/sw.js'){
      res.writeHead(200,{'Content-Type':'application/javascript','Cache-Control':'no-store'})
      return res.end(worker.replace(/const CACHE = CACHE_PREFIX \+ '[^']+'/,"const CACHE = CACHE_PREFIX + 'uat-final-"+phase+"'"))
    }
    const privateRoute=/^\/(api(?:\/|$)|ready(?:\/|$)|health(?:\/|$))/.test(path)
    let value=!privateRoute&&memory.get(path)
    if(!value){
      const upstream=await fetch(preview+path)
      value={status:upstream.status,type:upstream.headers.get('content-type')??'application/octet-stream',body:Buffer.from(await upstream.arrayBuffer())}
      if(!privateRoute&&value.status===200)memory.set(path,value)
    }
    res.writeHead(value.status,{'Content-Type':value.type,'Cache-Control':'no-store'})
    res.end(value.body)
  }catch(e){errors.push(e.message);res.writeHead(502);res.end('UAT mirror unavailable')}
})
await new Promise(resolve=>server.listen(0,'127.0.0.1',resolve))
const origin='http://127.0.0.1:'+server.address().port
try{
  browser=await chromium.launch({headless:true})
  const ctx=await browser.newContext(),page=await ctx.newPage()
  page.on('pageerror',e=>errors.push(e.message))
  await page.addInitScript(()=>localStorage.setItem('riskdesk-intro-seen','1'))
  await page.goto(origin+'/#/register',{waitUntil:'networkidle'})
  await page.evaluate(()=>navigator.serviceWorker.ready)
  await page.waitForFunction(()=>!!navigator.serviceWorker.controller)
  await page.locator('input[name="name"]').fill('Nội dung chưa lưu')
  phase=2
  await page.evaluate(async()=>(await navigator.serviceWorker.getRegistration()).update())
  await page.getByText('Có phiên bản RiskDesk mới.',{exact:false}).waitFor({timeout:90000})
  page.once('dialog',dialog=>dialog.dismiss())
  await page.getByRole('button',{name:'Cập nhật ngay',exact:true}).click()
  assert.equal(await page.locator('input[name="name"]').inputValue(),'Nội dung chưa lưu')
  assert(await page.evaluate(async()=>!!(await navigator.serviceWorker.getRegistration()).waiting))
  const loaded=page.waitForEvent('load')
  page.once('dialog',dialog=>dialog.accept())
  await page.getByRole('button',{name:'Cập nhật ngay',exact:true}).click()
  await loaded
  await page.locator('input[name="name"]').waitFor()
  await page.waitForFunction(async()=>{
    const names=await caches.keys()
    return names.includes('riskdesk-shell-uat-final-2')&&!names.includes('riskdesk-shell-uat-final-1')
  })
  assert.equal(await page.locator('input[name="name"]').inputValue(),'')
  const urls=await page.evaluate(async()=>{
    const urls=[]
    for(const name of await caches.keys())for(const req of await(await caches.open(name)).keys())urls.push(req.url)
    return urls
  })
  assert(urls.length===57&&urls.every(url=>!/^\/(api(?:\/|$)|ready(?:\/|$))/.test(new URL(url).pathname)))
  await ctx.setOffline(true)
  await page.reload({waitUntil:'domcontentloaded'})
  await page.locator('input[name="name"]').waitFor()
  assert.deepEqual(errors,[])
  const result={status:'passed',browser:'Chromium',origin:'isolated localhost mirror',preview,
    realServiceWorker:true,realProductUpdateUI:true,api:'real GET proxy; no writes',
    updatePrompt:true,cancelPreservesDraft:true,acceptActivatesAndReloads:true,
    previousCacheRemoved:true,offlineShellAfterUpdate:true,resources:urls.length,apiNeverCached:true,
    physicalIPhone:false,errors}
  await fs.mkdir('.superpowers',{recursive:true})
  await fs.writeFile('.superpowers/final-worker-update.json',JSON.stringify(result,null,2))
  console.log(JSON.stringify(result))
}finally{
  if(browser)await browser.close()
  await new Promise(resolve=>server.close(resolve))
}
