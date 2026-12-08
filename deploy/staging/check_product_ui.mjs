// Product presentation QA only. Every authenticated request is mocked, including all writes.
import assert from 'node:assert/strict'
import fs from 'node:fs/promises'
import {createRequire} from 'node:module'
import {responseSample} from './product_ui_fixtures.mjs'
const {webkit,chromium,devices}=createRequire(new URL('../../frontend/package.json',import.meta.url))('@playwright/test')
const before='https://riskdesk-6ds7asdvn-pth-aimy04s-projects.vercel.app',after=process.env.PWA_PREVIEW_URL?.replace(/\/$/,'')
const api='https://idol-convicted-define-blogs.trycloudflare.com'
assert(/^https:\/\/riskdesk-[a-z0-9]+-pth-aimy04s-projects\.vercel\.app$/.test(after))
const out='pwa-product-results',results=[],issues=[],misses=new Set()
const phase=process.env.PWA_QA_PHASE??'all'
await fs.mkdir(out,{recursive:true})
const read=async name=>JSON.parse(await fs.readFile('release/bankruptcy/'+name+'.json','utf8'))
const contract=await read('feature_contract'),metadata=await read('metadata'),metrics=await read('metrics'),examples=await read('examples')
const bankruptcyInfo={...contract,...metadata,metrics,examples}
const live=await fetch(after+'/api/v1/public/overview');assert.equal(live.status,200)
const overview=await live.json()
const browser=await webkit.launch();let workerBrowser
const forbidden=/\b(?:API|endpoint|localhost|SQL Server|Redis|backend|frontend|Vercel|staging|production|service worker|cache|Traceback|TypeError|value_error|new_password|debug_reset_token|viewer|analyst)\b|Chuyên viên|Người xem/ig
const ratios=['debt_to_assets','equity_to_assets','current_ratio','quick_ratio','cash_to_assets','revenue_to_assets','net_margin','roa','ebit_to_assets','interest_to_assets','cfo_to_liabilities','cfo_to_assets']
const routes=['/','/analytics','/companies','/companies/AAA','/watchlists','/watchlists/1','/alerts','/alerts?view=rules','/screening','/compare?companies=AAA,AAM','/scoring','/bankruptcy','/bankruptcy?tab=batch','/bankruptcy?tab=history','/reports','/more']
function data(path,mode,user){
  const filled=mode==='ready'
  if(path==='/ready')return {status:'ready'}
  if(path==='/api/v1/auth/me')return user
  if(path==='/api/v1/auth/register')return {enabled:true}
  if(path==='/api/v1/public/overview')return overview
  if(path==='/api/v1/bankruptcy/model-info')return bankruptcyInfo
  if(path==='/api/v1/inference/company/model-info'||path==='/api/v1/inference/model-info')return {model_version:'model-1',feature_names:[...ratios,...ratios.slice(0,5).map(k=>k+'_lag1')],statement_input_supported:true}
  if(path==='/api/v1/portfolio/summary')return filled?overview.summary:{year:null,total_companies:0,risk_levels:{},previous_year:null,delta:null}
  if(path==='/api/v1/portfolio/trend')return filled?overview.trend:{items:[]}
  if(path==='/api/v1/analytics/market'&&!filled)return {year:null,available_years:[]}
  if(path==='/api/v1/screening/options')return {years:[2025,2024],metrics:ratios,threshold:0.6}
  let sample=responseSample(path,filled)
  if(sample===null){misses.add(path);return {}}
  if(sample&&typeof sample==='object'&&!Array.isArray(sample)){
    if('company' in sample){sample.company={ticker:'AAA',name:'Doanh nghiệp minh họa',exchange:'HOSE'}}
    if('owner_id' in sample)sample.owner_id=user?.id
    if('year' in sample&&!filled&&path.includes('/portfolio/'))sample.year=null
  }
  if(Array.isArray(sample))sample=sample.map(row=>row&&typeof row==='object'&&'owner_id' in row?{...row,owner_id:user?.id}:row)
  if(path==='/api/v1/admin/model-versions'&&filled)sample=sample.map((row,index)=>({...row,id:index+1,version:'v'+(index+1),model_family:index?'us_bankruptcy':'vn_distress',stage:index?'staging':'production',rolled_back_at:null,rollback_target_version:null,metrics:{AP:0.7,ROC_AUC:0.85,precision:0.4,recall:0.8,F2:0.7}}))
  return sample
}
async function make(origin,{role='analyst',mobile=true,theme='light',mode='ready'}={}){
  const context=await browser.newContext({...mobile?devices['iPhone 13']:{},viewport:mobile?{width:393,height:852}:{width:1440,height:1000},colorScheme:theme,serviceWorkers:'block'})
  const user=role==='guest'?null:{id:987654,email:'ui-only@example.test',full_name:'Nguyễn Minh Anh',role}
  const config={mode},calls=[]
  await context.addInitScript(({user,theme})=>{
    localStorage.setItem('riskdesk-appearance',theme);localStorage.setItem('riskdesk-intro-seen','1')
    if(user)sessionStorage.setItem('riskdesk-session',JSON.stringify({token:'ui-only-not-a-real-token',expiresAt:Date.now()+3600000,user}))
  },{user,theme})
  await context.route('**/*',async route=>{
    const request=route.request(),url=new URL(request.url()),path=url.pathname
    if(![origin,api].includes(url.origin)){issues.push('Unexpected origin '+url.origin);return route.abort()}
    if(path==='/ready'||path.startsWith('/api/')){
      calls.push({path,method:request.method()})
      if(path==='/ready'||path==='/api/v1/auth/me'||(path==='/api/v1/auth/register'&&request.method()==='GET'))return route.fulfill({json:data(path,config.mode,user)})
      if(request.method()!=='GET'){
        if(path==='/api/v1/auth/forgot-password')return route.fulfill({json:{accepted:true,debug_reset_token:'ui-private-reset-token'}})
        if(config.mode==='error')return route.fulfill({status:422,json:{detail:[{loc:['body','new_password'],type:'value_error',msg:'SQL Server localhost Traceback'}]}})
        const result=responseSample(path,true,request.method().toLowerCase())
        if(path==='/api/v1/bankruptcy/predict'&&result){
          const values=[0.1,-0.05,0.1,-0.05,0.1,-0.05,0.1,0.05]
          Object.assign(result,{score:0.4,prediction:0.4>=metadata.threshold?1:0,threshold_used:metadata.threshold,calibrated:false,base_value:0.1,explanation_space:'output',model_version:metadata.model_version,
            scope_warning:'Kết quả minh họa để kiểm tra giao diện. Không dùng để đánh giá doanh nghiệp.',data_warnings:[],
            contributions:contract.features.slice(0,8).map((feature,index)=>({feature:feature.key,label:feature.label,value:examples[0].features[feature.key],contribution:values[index]}))})
        }
        return route.fulfill({json:result??{}})
      }
      if(config.mode==='crash'&&path==='/api/v1/public/overview')return route.fulfill({json:{...overview,summary:{...overview.summary,risk_levels:null}}})
      if(config.mode==='loading')return // Intentionally pending until the isolated context closes.
      if(config.mode==='error')return route.fulfill({status:422,headers:{'X-Request-ID':'internal-only-diagnostic'},json:{detail:[{loc:['body','new_password'],type:'value_error',msg:'SQL Server localhost Traceback'}]}})
      return route.fulfill({json:data(path,config.mode,user)})
    }
    return route.continue()
  })
  const page=await context.newPage()
  page.on('pageerror',error=>{if(config.mode!=='crash')issues.push(error.message)})
  return {context,page,calls,config}
}
async function dismissTestNotice(page){
  const n=page.locator('.pwa-notice').filter({hasText:'Chưa bật được chế độ mở lại khi mất mạng'})
  if(await n.count())await n.getByRole('button',{name:'Đóng',exact:true}).click()
}
async function visit(run,origin,path,loading=false){
  await run.page.goto(origin+'/#'+path,{waitUntil:'domcontentloaded'})
  if(loading)await run.page.locator('.data-state.loading:visible,.widget-placeholder:visible').first().waitFor()
  else{
    await run.page.locator('main h1').first().waitFor()
    await run.page.waitForFunction(()=>!document.querySelector('.data-state.loading,.widget-placeholder'),null,{timeout:20000})
  }
  await dismissTestNotice(run.page)
}
async function check(run,label,{scan=true}={}){
  const page=run.page
  await page.evaluate(()=>new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(resolve))))
  const layout=await page.evaluate(()=>({width:innerWidth,scroll:document.documentElement.scrollWidth}))
  assert(layout.scroll<=layout.width+1,label+' overflow '+JSON.stringify(layout))
  assert.equal(await page.locator('.screen-recovery').count(),0,label+' unexpected render recovery')
  if(scan){const text=await page.locator('body').innerText();const words=text.match(forbidden);assert(!words,label+' technical/legacy text: '+words)}
}
async function shot(page,name){await page.evaluate(()=>document.fonts.ready);await page.screenshot({path:out+'/'+name+'.png',fullPage:false,animations:'disabled',scale:'css'})}
try{
  if(phase!=='tail'){
  for(const mobile of [false,true])for(const theme of ['light','dark']){
    const run=await make(after,{role:'guest',mobile,theme})
    for(const path of ['/','/login','/register','/forgot-password','/reset-password','/activate','/install','/companies','/admin']){
      await visit(run,after,path);await check(run,'guest '+mobile+' '+theme+' '+path)
      if(path==='/')await shot(run.page,'guest-'+(mobile?'mobile':'desktop')+'-'+theme)
      if(['/companies','/admin'].includes(path))await run.page.getByRole('heading',{name:'Cần đăng nhập',exact:true}).waitFor()
      if(mobile&&theme==='light'&&path==='/register')await shot(run.page,'register-after')
    }
    results.push({kind:'guest',mobile,theme,routes:9,gates:true});await run.context.close()
  }
  for(const role of ['viewer','analyst'])for(const mobile of [false,true])for(const theme of ['light','dark']){
    const run=await make(after,{role,mobile,theme})
    for(const path of routes){
      await visit(run,after,path);await check(run,role+' '+mobile+' '+theme+' '+path)
      if(role==='analyst'&&theme==='light'&&['/','/companies','/scoring','/bankruptcy','/reports'].includes(path))await shot(run.page,path==='/'?'member-dashboard-'+(mobile?'mobile':'desktop'):path.slice(1)+'-'+(mobile?'mobile':'desktop'))
      if(path==='/more'){
        await run.page.locator('.mobile-account-card').click()
        const dialog=run.page.getByRole('dialog',{name:'Tài khoản cá nhân',exact:true});await dialog.waitFor()
        await check(run,'account profile '+role+' '+mobile)
        await dialog.locator('.segmented').getByRole('button',{name:'Đổi mật khẩu',exact:true}).click()
        await check(run,'account password '+role+' '+mobile)
        if(role==='analyst'&&mobile&&theme==='light')await shot(run.page,'account-password-after')
        await run.page.keyboard.press('Escape')
      }
      if(path==='/companies/AAA'&&role==='analyst'&&theme==='light'){
        const tabs=await run.page.locator('.research-tabs a').evaluateAll(links=>links.map(a=>a.getAttribute('href')))
        for(const href of tabs){await visit(run,after,href.slice(1));await check(run,'company detail tab '+href)}
      }
    }
    await visit(run,after,'/admin');await run.page.getByText('Cần quyền quản trị',{exact:true}).waitFor()
    results.push({kind:'member-ready',role,mobile,theme,routes:routes.length,accountTabs:2,adminGate:true});await run.context.close()
  }
  for(const mobile of [false,true])for(const theme of ['light','dark']){
    const run=await make(after,{role:'admin',mobile,theme})
    await visit(run,after,'/admin');await check(run,'admin models '+mobile+' '+theme)
    await shot(run.page,'admin-models-'+(mobile?'mobile':'desktop')+'-'+theme)
    for(const tab of ['Tài khoản','Nhật ký']){
      await run.page.getByRole('group',{name:'Phần quản trị',exact:true}).getByRole('button',{name:tab,exact:true}).click()
      await run.page.waitForFunction(()=>!document.querySelector('.data-state.loading'))
      await check(run,'admin '+tab+' '+mobile+' '+theme)
    }
    results.push({kind:'admin',mobile,theme,tabs:3});await run.context.close()
  }
  for(const mode of ['empty','error','loading'])for(const mobile of [false,true]){
    const run=await make(after,{mode,mobile})
    for(const path of ['/','/analytics','/companies','/companies/AAA','/watchlists','/watchlists/1','/alerts','/screening','/compare?companies=AAA','/scoring','/bankruptcy','/reports']){
      console.log('Checking state',mode,mobile?'mobile':'desktop',path)
      await visit(run,after,path,mode==='loading');await check(run,mode+' '+mobile+' '+path)
      if(mobile&&path==='/companies')await shot(run.page,'companies-'+mode+'-after')
    }
    results.push({kind:'states',mode,mobile,routes:12});await run.context.close()
  }
  for(const mode of ['empty','error','loading'])for(const mobile of [false,true]){
    const run=await make(after,{role:'admin',mode,mobile})
    await visit(run,after,'/admin',mode==='loading');await check(run,'admin '+mode+' models')
    for(const tab of ['Tài khoản','Nhật ký']){
      await run.page.getByRole('group',{name:'Phần quản trị',exact:true}).getByRole('button',{name:tab,exact:true}).click()
      if(mode==='loading')await run.page.locator('.data-state.loading:visible').first().waitFor()
      else await run.page.waitForFunction(()=>!document.querySelector('.data-state.loading'))
      await check(run,'admin '+mode+' '+tab)
    }
    results.push({kind:'admin-states',mode,mobile,tabs:3});await run.context.close()
  }
  for(const [origin,label]of [[before,'before'],[after,'after']]){
    const error=await make(origin,{mode:'error'})
    await visit(error,origin,'/companies');await shot(error.page,'errors-'+label)
    if(label==='after')await check(error,'safe error')
    await error.context.close()
    const forgot=await make(origin,{role:'guest'})
    await visit(forgot,origin,'/forgot-password')
    await forgot.page.locator('input[name="email"]').fill('ui-only@example.test')
    await forgot.page.getByRole('button',{name:'Gửi yêu cầu đặt lại mật khẩu',exact:true}).click()
    await forgot.page.locator('.feedback[role="status"]').first().waitFor()
    await shot(forgot.page,'forgot-password-'+label)
    if(label==='after'){
      assert.equal(await forgot.page.locator('a[href*="ui-private-reset-token"]').count(),0)
      assert(!(await forgot.page.locator('body').innerText()).includes('ui-private-reset-token'))
      await check(forgot,'forgot no debug')
    }
    await forgot.context.close()
  }
  results.push({kind:'before-after',rawDetailsRemoved:true,debugResetLinkRemoved:true})
  }
  if(phase!=='matrix'){
  {
    const run=await make(after)
    await visit(run,after,'/bankruptcy')
    const limits=run.page.locator('details').filter({has:run.page.getByText('Giới hạn cần biết về mô hình',{exact:true})})
    await limits.locator('summary').click();assert.equal(await limits.locator('li').count(),metadata.limitations.length)
    await check(run,'research limits translated');await shot(run.page,'model-limits-after')
    await run.page.getByRole('button',{name:'Điền mẫu',exact:true}).click()
    await run.page.getByRole('button',{name:'Phân tích rủi ro',exact:true}).click()
    await run.page.locator('.bk-score-chart').waitFor();await check(run,'US prediction fixture')
    await shot(run.page,'us-result-after')
    await visit(run,after,'/scoring')
    await run.page.getByRole('button',{name:'Chỉ số có sẵn',exact:true}).click()
    const inputs=run.page.locator('.scoring-period input[inputmode="decimal"]:visible:not([readonly]):not([disabled])')
    assert(await inputs.count()>0)
    for(const input of await inputs.all())await input.fill('10')
    await run.page.getByRole('button',{name:'Xem dự báo',exact:true}).click()
    await run.page.locator('.scoring-outcome .risk-readout:visible').first().waitFor();await check(run,'VN prediction fixture')
    results.push({kind:'model-results',limits:metadata.limitations.length,vn:true,us:true,realWrites:0})
    await run.context.close()
  }
  {
    const run=await make(after,{role:'guest',mobile:false,mode:'crash'})
    await run.page.goto(after,{waitUntil:'domcontentloaded'})
    await run.page.locator('.screen-recovery').waitFor()
    const text=await run.page.locator('body').innerText();assert(!text.match(forbidden))
    assert(await run.page.getByRole('button',{name:'Tải lại RiskDesk',exact:true}).isVisible())
    results.push({kind:'render-recovery',honestFailure:true,technicalDetailsHidden:true})
    await run.context.close()
  }
  workerBrowser=await chromium.launch()
  const context=await workerBrowser.newContext({viewport:{width:393,height:852}}),page=await context.newPage()
  await page.goto(after+'/#/install',{waitUntil:'networkidle'})
  assert.deepEqual(await(await fetch(after+'/manifest.webmanifest')).json(),await(await fetch(before+'/manifest.webmanifest')).json())
  const cached=await page.evaluate(async()=>{await navigator.serviceWorker.ready;const all=[];for(const key of await caches.keys())for(const request of await(await caches.open(key)).keys())all.push(request.url);return all})
  assert(cached.length>=57&&cached.every(url=>!url.includes('/api/')&&!url.endsWith('/ready')))
  await context.setOffline(true);await page.reload({waitUntil:'domcontentloaded'});await page.locator('.mobile-install-steps').waitFor()
  results.push({kind:'pwa',manifestUnchanged:true,offlineShell:true,staticResources:cached.length,apiNotCached:true});await context.close()
  }
  assert.deepEqual(issues,[])
  assert.deepEqual([...misses],[],'Unmocked typed API paths')
}finally{
  await fs.writeFile(out+'/results.json',JSON.stringify({before,after,phase,results,issues,unmockedPaths:[...misses]},null,2))
  await browser.close();await workerBrowser?.close()
}
console.log(JSON.stringify({after,groups:results.length,issues}))
