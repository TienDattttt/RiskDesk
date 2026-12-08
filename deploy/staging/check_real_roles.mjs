// Local headless Chromium + temporary Staging fixtures. No credentials in logs/files.
import assert from 'node:assert/strict'
import {createRequire} from 'node:module'
import {randomUUID} from 'node:crypto'
import {spawnSync} from 'node:child_process'
import fs from 'node:fs/promises'
const {chromium,devices}=createRequire(new URL('../../frontend/package.json',import.meta.url))('@playwright/test')
const preview='https://riskdesk-6fcpagwz7-pth-aimy04s-projects.vercel.app'
const key=process.env.RISKDESK_STAGING_SSH_KEY
assert(key,'Provide the existing Staging SSH key path')
const run=Date.now()+'-'+randomUUID().slice(0,6)
const credentials=['viewer','admin'].map(role=>({role,email:'pwa-final-role-'+run+'-'+role+'@example.test',password:'Stage-'+randomUUID()}))
function remote(code){
  const result=spawnSync('ssh',['-i',key,'ubuntu@52.77.1.54','docker exec -i riskdesk-pwa-stage-api-1 python -'],{input:code,encoding:'utf8',timeout:60000})
  assert.equal(result.status,0,'Private Staging fixture operation failed; output suppressed')
  return result.stdout.trim()
}
const prefix=`
import json
from sqlalchemy import text
from sqlalchemy.orm import Session
from app.core.config import get_settings
from app.core.security import hash_password
from app.db.session import create_database_engine
from app.modules.users.models import User
s=get_settings();assert s.env=='staging'
e=create_database_engine(s.database_url)
with e.connect() as c:
 assert c.scalar(text('SELECT DB_NAME()'))=='riskdesk_pwa_stage_20261208'
 assert c.scalar(text('SELECT ORIGINAL_LOGIN()'))=='riskdesk_pwa_app_20261208'
data=json.loads(${JSON.stringify(JSON.stringify(credentials))})
`
const results=[],errors=[]
let browser,created=false
try{
  remote(prefix+`
with Session(e) as session,session.begin():
 for item in data:
  session.add(User(email=item['email'],full_name='Role UAT '+item['role'],role=item['role'],hashed_password=hash_password(item['password'])))
e.dispose()
print('created')
`);created=true
  browser=await chromium.launch({headless:true})
  for(const item of credentials)for(const mobile of [false,true]){
    const ctx=await browser.newContext(mobile?devices['iPhone 13']:{viewport:{width:1440,height:900}})
    const page=await ctx.newPage()
    page.on('pageerror',e=>errors.push(e.message))
    page.on('response',response=>{if(response.status()>=500)errors.push('HTTP '+response.status()+' '+new URL(response.url()).pathname)})
    await page.addInitScript(()=>localStorage.setItem('riskdesk-intro-seen','1'))
    await page.goto(preview+'/#/login',{waitUntil:'networkidle'})
    await page.locator('input[name="email"]').fill(item.email)
    await page.locator('input[name="password"]').fill(item.password)
    const response=page.waitForResponse(r=>new URL(r.url()).pathname==='/api/v1/auth/login'&&r.request().method()==='POST')
    await page.getByRole('button',{name:'Đăng nhập',exact:true}).click()
    const signedIn=await response;assert.equal(signedIn.status(),200)
    const auth=await signedIn.json();assert.equal(auth.user_info.role,item.role)
    for(const path of ['/companies','/watchlists','/alerts','/reports','/more','/admin']){
      await new Promise(resolve=>setTimeout(resolve,1100))
      await page.goto(preview+'/#'+path,{waitUntil:'networkidle'})
      await page.locator('main h1').first().waitFor()
      await page.waitForFunction(()=>!document.querySelector('.data-state.loading,.widget-placeholder'),null,{timeout:90000})
      assert.equal(await page.locator('.data-state.error').count(),0,'Failed real panel '+item.role+' '+path)
      assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1),'Overflow')
      if(path==='/admin'){
        if(item.role==='viewer')await page.getByText('Cần quyền quản trị',{exact:true}).waitFor()
        else for(const tab of ['Tài khoản','Nhật ký']){
          await page.getByRole('group',{name:'Phần quản trị',exact:true}).getByRole('button',{name:tab,exact:true}).click()
          await page.waitForFunction(()=>!document.querySelector('.data-state.loading'),null,{timeout:90000})
          assert.equal(await page.locator('.data-state.error').count(),0,'Failed admin tab '+tab)
        }
      }
      results.push({role:item.role,mobile,path,passed:true})
    }
    const access=await ctx.request.get(preview+'/api/v1/admin/users',{headers:{Authorization:'Bearer '+auth.access_token}})
    assert.equal(access.status(),item.role==='admin'?200:403)
    assert.equal((await ctx.request.post(preview+'/api/v1/auth/logout',{headers:{Authorization:'Bearer '+auth.access_token}})).status(),204)
    await ctx.close()
  }
  assert.deepEqual(errors,[])
}finally{
  if(browser)await browser.close()
  if(created)remote(prefix+`
with e.begin() as c:
 for item in data:
  result=c.execute(text('UPDATE users SET is_active=0,auth_version=auth_version+1 WHERE email=:email'),{'email':item['email']})
  assert result.rowcount==1
e.dispose()
print('deactivated')
`)
  await fs.mkdir('.superpowers',{recursive:true})
  await fs.writeFile('.superpowers/final-real-roles.json',JSON.stringify({preview,browser:'Chromium',physicalIPhone:false,results,errors,fixturesDeactivated:created},null,2))
}
console.log(JSON.stringify({passed:results.length,errors:errors.length,fixturesDeactivated:created}))
