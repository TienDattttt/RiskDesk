import assert from 'node:assert/strict'
import {createRequire} from 'node:module'
import fs from 'node:fs/promises'
const {webkit, devices} = createRequire(new URL('../../frontend/package.json', import.meta.url))('@playwright/test')
const preview = 'https://riskdesk-7ybbeunza-pth-aimy04s-projects.vercel.app'
const api = 'https://idol-convicted-define-blogs.trycloudflare.com'
const browser = await webkit.launch()
const results = []
await fs.mkdir('pwa-browser-results', {recursive: true})
try {
  for (const width of [375,390,430]) {
    const context = await browser.newContext({...devices['iPhone 13'], viewport:{width,height:844}, colorScheme:'dark'})
    const page = await context.newPage()
    const errors = [], unexpected = []
    page.on('pageerror', error => errors.push(error.message))
    await context.route('**/*', async route => {
      const origin = new URL(route.request().url()).origin
      if (![preview,api].includes(origin)) {
        unexpected.push(origin)
        return route.abort()
      }
      return route.continue()
    })
    const fits = async () => assert(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1), 'Horizontal page overflow at '+width)
    await page.goto(preview, {waitUntil:'networkidle'})
    await page.getByRole('button',{name:'Bắt đầu',exact:true}).waitFor()
    await fits()
    const overview = page.waitForResponse(response => response.url() === api+'/api/v1/public/overview' && response.status() === 200)
    await page.getByRole('button',{name:'Bắt đầu',exact:true}).click()
    await overview
    await page.getByRole('heading',{name:'Tổng quan thị trường',exact:true}).waitFor()
    await page.getByText('629',{exact:true}).waitFor()
    await fits()
    await page.screenshot({path:`pwa-browser-results/overview-${width}.png`,fullPage:true})
    await page.locator('.mobile-bottom-nav a[href="#/watchlists"]').click()
    await page.getByRole('heading',{name:'Cần đăng nhập',exact:true}).waitFor()
    for (const path of ['/login','/register','/forgot-password']) {
      await page.goto(preview+'/#'+path,{waitUntil:'networkidle'})
      assert(await page.locator('input').count() > 0, 'Missing account form '+path)
      await fits()
    }
    await page.goto(preview+'/#/install',{waitUntil:'networkidle'})
    await page.getByRole('heading',{name:'Cài RiskDesk trên iPhone',exact:true}).waitFor()
    await fits()
    const worker = await page.evaluate(async () => {
      const registration = await navigator.serviceWorker.ready
      const names = await caches.keys()
      const urls = []
      for (const name of names) for (const req of await (await caches.open(name)).keys()) urls.push(req.url)
      return {active:!!registration.active, urls}
    })
    assert(worker.active && worker.urls.length>0, 'Service worker not active')
    assert(worker.urls.every(url => url.startsWith(preview) && !url.includes('/api/')), 'Private/API response cached')
    await context.setOffline(true)
    await page.reload({waitUntil:'domcontentloaded'})
    await page.getByRole('heading',{name:'Cài RiskDesk trên iPhone',exact:true}).waitFor()
    await context.setOffline(false)
    assert.deepEqual(errors, [], 'Browser runtime errors')
    assert.deepEqual(unexpected, [], 'Unexpected external origin')
    results.push({width,engine:'WebKit iPhone emulation',intro:true,overview:true,guestGate:true,accountForms:true,installPage:true,offlineShell:true,staticCacheResources:worker.urls.length})
    await context.close()
  }
} finally {
  await browser.close()
  await fs.writeFile('pwa-browser-results/results.json',JSON.stringify(results,null,2))
}
console.log(JSON.stringify(results))
