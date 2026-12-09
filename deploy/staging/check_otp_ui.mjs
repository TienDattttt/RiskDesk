// Real Preview/isolated Staging OTP browser UAT. Own synthetic accounts only.
// No intercepted requests, external inbox access, credentials or response bodies logged.
import assert from 'node:assert/strict'
import { randomUUID } from 'node:crypto'
import { createRequire } from 'node:module'
import { spawnSync } from 'node:child_process'
import fs from 'node:fs/promises'
import { stagingPasswordOtp } from '../../frontend/e2e/staging-mail.ts'
const { chromium, webkit, devices, expect } = createRequire(new URL('../../frontend/package.json', import.meta.url))('@playwright/test')
const preview = process.env.PLAYWRIGHT_BASE_URL
assert.equal(preview, 'https://riskdesk-eu5bmgi50-pth-aimy04s-projects.vercel.app', 'Expected the reviewed OTP Preview')
assert.equal(process.env.RISKDESK_STAGING_PREVIEW_ORIGIN, preview, 'Explicit Preview approval required')
const key = process.env.RISKDESK_STAGING_SSH_KEY
assert(key, 'Approved isolated Staging SSH key path required')
const owned = [], results = []
let phase = 'guards', failed = false
const pause = () => new Promise(resolve => setTimeout(resolve, 2100))
const auth = '/api/v1/auth/'
async function responseFor(page, suffix, action, status) {
  await pause()
  const [response] = await Promise.all([
    page.waitForResponse(value => new URL(value.url()).pathname === auth + suffix && value.request().method() === 'POST'),
    action(),
  ])
  assert.equal(response.status(), status, 'Unexpected status for ' + suffix)
  return response
}
async function enterOtp(page, email, purpose, after) {
  const field = page.getByRole('textbox', { name: 'Chữ số 1 của mã xác nhận', exact: true })
  await expect(field).toBeVisible()
  await field.evaluate((element, code) => {
    Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value').set.call(element, code)
    element.dispatchEvent(new Event('input', { bubbles: true }))
  }, await stagingPasswordOtp(email, purpose, after))
}
async function signIn(page, email, password) {
  await page.goto(preview + '/#/login?next=%2Fmore', { waitUntil: 'networkidle' })
  await page.getByLabel('Email', { exact: true }).fill(email)
  await page.getByLabel('Mật khẩu', { exact: true }).fill(password)
  const response = await responseFor(page, 'login', () => page.getByRole('button', { name: 'Đăng nhập', exact: true }).click(), 200)
  const data = await response.json()
  await expect(page.getByRole('heading', { name: 'Không gian làm việc', exact: true })).toBeVisible()
  assert.equal(await page.getByRole('textbox', { name: 'Chữ số 1 của mã xác nhận', exact: true }).count(), 0, 'Normal login unexpectedly requested OTP')
  return data.access_token
}
function cleanup() {
  if (!owned.length) return
  const code = `
import json,re
from sqlalchemy import text
from app.core.config import get_settings
from app.db.session import create_database_engine
items=json.loads(${JSON.stringify(JSON.stringify(owned))})
s=get_settings();assert s.env=='staging'
e=create_database_engine(s.database_url)
try:
 with e.begin() as c:
  assert c.scalar(text('SELECT DB_NAME()'))=='riskdesk_pwa_stage_20261208'
  assert c.scalar(text('SELECT ORIGINAL_LOGIN()'))=='riskdesk_pwa_app_20261208'
  for item in items:
   assert re.fullmatch(r'e2e-audit-analyst-[a-f0-9]{8}@example[.]test',item['email'])
   assert type(item['id']) is int and item['id']>0
   result=c.execute(text('UPDATE users SET is_active=0,auth_version=auth_version+1 WHERE id=:id AND email=:email'),item)
   assert result.rowcount==1
finally:e.dispose()
print('Own synthetic fixtures deactivated')
`
  const command = 'docker run --rm -i --network riskdesk-pwa-stage-private --env-file /home/ubuntu/riskdesk-staging-20261208/deploy/staging/.env.stage --entrypoint python riskdesk-pwa-backend:otp-a094fb4 -'
  const result = spawnSync('ssh', ['-o', 'BatchMode=yes', '-i', key, 'ubuntu@52.77.1.54', command], { input: code, encoding: 'utf8', timeout: 60000, maxBuffer: 4096 })
  assert(result.status === 0, 'Owned fixture cleanup failed; private output suppressed')
}
try {
  await fs.mkdir('.superpowers', { recursive: true })
  const engines = (process.env.RISKDESK_OTP_UI_BROWSERS || 'chromium,webkit').split(',')
  assert(engines.length <= 2 && engines.every(engine => ['chromium', 'webkit'].includes(engine)))
  for (const engine of engines) {
    phase = engine + ':launch'
    const browser = await ({ chromium, webkit })[engine].launch({ headless: true })
    try {
      const context = await browser.newContext(engine === 'webkit' ? { ...devices['iPhone 13'] } : { viewport: { width: 1440, height: 900 } })
      const page = await context.newPage()
      page.setDefaultTimeout(25000)
      const errors = []
      page.on('pageerror', () => errors.push('uncaught page error'))
      page.on('response', response => { if (response.status() >= 500) errors.push('HTTP ' + response.status() + ' ' + new URL(response.url()).pathname) })
      if (engine === 'webkit') await page.addInitScript(() => Object.defineProperty(navigator, 'standalone', { configurable: true, get: () => true }))
      const email = 'e2e-audit-analyst-' + randomUUID().slice(0, 8) + '@example.test'
      const initial = 'Initial-' + randomUUID(), reset = 'Reset-' + randomUUID(), changed = 'Changed-' + randomUUID()
      phase = engine + ':register'
      await pause()
      const registered = await context.request.post(preview + auth + 'register', { data: { email, full_name: 'OTP Browser Test', password: initial } })
      assert.equal(registered.status(), 201, 'Disposable registration failed')
      const initialSession = await registered.json()
      owned.push({ id: initialSession.user_info.id, email })
      phase = engine + ':forgot'
      phase = engine + ':forgot-navigation'
      await page.goto(preview + '/#/forgot-password', { waitUntil: 'networkidle' })
      phase = engine + ':forgot-email'
      await page.getByLabel('Email tài khoản', { exact: true }).fill(email)
      const requestedAt = Date.now()
      phase = engine + ':forgot-issue'
      const issued = await responseFor(page, 'forgot-password', () => page.getByRole('button', { name: 'Gửi mã xác nhận', exact: true }).click(), 200)
      const issueInfo = await issued.json()
      assert.deepEqual(Object.keys(issueInfo).sort(), ['challenge_id', 'expires_in', 'message', 'resend_after'])
      phase = engine + ':forgot-code-fields'
      const first = page.getByRole('textbox', { name: 'Chữ số 1 của mã xác nhận', exact: true })
      await expect(first).toHaveValue('')
      await expect(first).toHaveAttribute('autocomplete', 'one-time-code')
      await expect(first).toHaveAttribute('inputmode', 'numeric')
      phase = engine + ':forgot-width'
      assert(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1), 'OTP form overflows')
      phase = engine + ':forgot-screenshot'
      await page.screenshot({ path: '.superpowers/otp-preview-' + engine + '-empty.png', fullPage: true, scale: 'css' })
      phase = engine + ':verify-reset'
      await enterOtp(page, email, 'password_reset', requestedAt)
      await responseFor(page, 'password-reset/verify-otp', () => page.getByRole('button', { name: 'Xác nhận mã', exact: true }).click(), 200)
      await page.getByLabel('Mật khẩu mới', { exact: true }).fill(reset)
      await page.getByLabel('Xác nhận mật khẩu mới', { exact: true }).fill(reset)
      phase = engine + ':save-reset'
      await responseFor(page, 'reset-password', () => page.getByRole('button', { name: 'Đặt lại mật khẩu', exact: true }).click(), 204)
      await expect(page.getByRole('heading', { name: 'Đăng nhập RiskDesk', exact: true })).toBeVisible()
      assert.equal((await context.request.get(preview + auth + 'me', { headers: { Authorization: 'Bearer ' + initialSession.access_token } })).status(), 401, 'Reset did not revoke prior session')
      phase = engine + ':normal-login'
      const active = await signIn(page, email, reset)
      phase = engine + ':change-request'
      await page.getByRole('button', { name: /Tài khoản & giao diện/ }).click()
      const dialog = page.getByRole('dialog', { name: 'Tài khoản cá nhân' })
      await dialog.getByRole('group', { name: 'Thiết lập tài khoản' }).getByRole('button', { name: 'Đổi mật khẩu', exact: true }).click()
      await dialog.getByLabel('Mật khẩu hiện tại', { exact: true }).fill(reset)
      const changeAt = Date.now()
      await responseFor(page, 'change-password/request-otp', () => dialog.getByRole('button', { name: 'Gửi mã xác nhận', exact: true }).click(), 200)
      phase = engine + ':verify-change'
      await enterOtp(page, email, 'password_change', changeAt)
      await responseFor(page, 'change-password/verify-otp', () => dialog.getByRole('button', { name: 'Xác nhận mã', exact: true }).click(), 200)
      await dialog.getByLabel('Mật khẩu mới', { exact: true }).fill(changed)
      await dialog.getByLabel('Xác nhận mật khẩu mới', { exact: true }).fill(changed)
      phase = engine + ':save-change'
      await responseFor(page, 'change-password', () => dialog.locator('form').getByRole('button', { name: 'Đổi mật khẩu', exact: true }).click(), 204)
      await expect.poll(() => page.evaluate(() => sessionStorage.getItem('riskdesk-session'))).toBeNull()
      assert.equal((await context.request.get(preview + auth + 'me', { headers: { Authorization: 'Bearer ' + active } })).status(), 401, 'Change did not revoke session')
      phase = engine + ':relogin'
      await signIn(page, email, changed)
      assert.deepEqual(errors, [], 'Unexpected page or service errors')
      results.push({ browser: engine, emulatedIPhoneStandalone: engine === 'webkit', physicalIPhone: false, forgotReset: true, changePassword: true, normalLoginWithoutOtp: true, sessionsRevoked: true, otpRequests: 2, otpVerifications: 2, screenshot: 'otp-preview-' + engine + '-empty.png' })
      await context.close()
    } finally { await browser.close() }
  }
  phase = 'complete'
} catch (error) {
  // Only fixed error type; Playwright messages may contain credentials.
  phase += ':' + (error instanceof assert.AssertionError ? 'assertion' : error?.name === 'TimeoutError' ? 'timeout' : 'error')
  failed = true
} finally {
  let cleaned = false
  try { cleanup(); cleaned = true } catch { failed = true; phase += ':cleanup-failed' }
  const report = { status: failed ? 'failed' : 'passed', preview, phase, results, ownAccountsDeactivated: cleaned && owned.length, physicalIPhone: false, requestsMocked: false }
  await fs.writeFile('.superpowers/otp-preview-browser-results.json', JSON.stringify(report, null, 2))
  await fs.writeFile('.superpowers/otp-preview-browser-results-' + Date.now() + '.json', JSON.stringify(report, null, 2))
  console.log(JSON.stringify(report))
}
if (failed) process.exitCode = 1
