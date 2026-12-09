import { openSignIn, isPreviewToolbarCspMessage } from './auth-navigation'
import { capturedMailAvailable, stagingAccountToken, stagingPasswordOtp } from './staging-mail'
import { randomUUID } from 'node:crypto'
import { expect, test, type Page } from '@playwright/test'
import type { Schema } from '../src/lib/api'

const auth = '/api/v1/auth'

async function enterPrivateOtp(page: Page, email: string, purpose: 'password_reset' | 'password_change', after: number) {
  const field = page.getByRole('textbox', { name: 'Chữ số 1 của mã xác nhận', exact: true })
  await expect(field).toBeVisible()
  // An evaluation keeps the credential out of Playwright action call logs.
  await field.evaluate((element, code) => {
    Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value')!.set!.call(element, code)
    element.dispatchEvent(new Event('input', { bubbles: true }))
  }, await stagingPasswordOtp(email, purpose, after))
}

async function signIn(page: Page, email: string, password: string, expectedStatus = 200) {
  await openSignIn(page)
  await page.getByLabel('Email', { exact: true }).fill(email)
  await page.getByLabel('Mật khẩu', { exact: true }).fill(password)
  const [response] = await Promise.all([
    page.waitForResponse(result => new URL(result.url()).pathname === `${auth}/login`),
    page.getByRole('button', { name: 'Đăng nhập', exact: true }).click(),
  ])
  expect(response.status()).toBe(expectedStatus)
  return expectedStatus === 200 ? await response.json() as Schema<'TokenResponse'> : null
}

test('business logic remediation audit: invite onboarding, personal isolation, forgot/reset, account dialog, and market/analytics fixes', async ({ page, request }) => {
  const adminEmail = process.env.PLAYWRIGHT_EMAIL!
  const adminPassword = process.env.PLAYWRIGHT_PASSWORD!
  expect(adminEmail, 'Set PLAYWRIGHT_EMAIL to a disposable real-stack admin').toBeTruthy()
  expect(adminPassword, 'Set PLAYWRIGHT_PASSWORD for that disposable account').toBeTruthy()

  const analystEmail = `e2e-audit-analyst-${randomUUID().slice(0, 8)}@example.test`
  const analystPassword1 = `AuditPass1-${randomUUID().slice(0, 8)}`
  const analystPassword2 = `AuditPass2-${randomUUID().slice(0, 8)}`
  const analystPassword3 = `AuditPass3-${randomUUID().slice(0, 8)}`
  const auditAdminEmail = `e2e-audit-admin-${randomUUID().slice(0, 8)}@example.test`
  const auditAdminPassword = `AuditAdmin-${randomUUID().slice(0, 8)}`
  const analystListName = `Audit Isolation ${randomUUID().slice(0, 8)}`

  const browserErrors: string[] = []
  const serverErrors: string[] = []
  let allowOneExpected401 = false
  let allowOneExpected400 = false
  page.on('console', message => {
    if (message.type() === 'error') {
      const text = message.text()
      if (isPreviewToolbarCspMessage(text)) return
      if (allowOneExpected401 && text.includes('status of 401')) {
        allowOneExpected401 = false
        return
      }
      if (allowOneExpected400 && text.includes('status of 400')) {
        allowOneExpected400 = false
        return
      }
      browserErrors.push(text)
    }
  })
  page.on('pageerror', error => browserErrors.push(error.message))
  page.on('response', response => {
    if (response.status() >= 500) {
      serverErrors.push(`${response.status()} ${response.request().method()} ${new URL(response.url()).pathname}`)
    }
  })

  try {
    // (a) Admin creates an Analyst via invite (NO password field) -> copies #/activate?token=... -> Analyst sets own password & logs in.
    await page.goto('/#/admin')
    const adminSession = await signIn(page, adminEmail, adminPassword)
    // Provision a dedicated second admin for step (b) so adminEmail stays within the 5/min per-account login limit across all specs.
    const adminCreateResp = await request.post('/api/v1/admin/users', {
      headers: { Authorization: `Bearer ${adminSession!.access_token}` },
      data: { email: auditAdminEmail, full_name: 'Audit Admin Two', role: 'admin' },
    })
    expect(adminCreateResp.status()).toBe(201)
    const adminProvisioned = await adminCreateResp.json() as Schema<'UserProvisioned'>
    const adminActivateResp = await request.post(`${auth}/activate-invite`, {
      data: { token: capturedMailAvailable() ? stagingAccountToken(auditAdminEmail, 'invite') : adminProvisioned.invite_token, new_password: auditAdminPassword },
    })
    expect(adminActivateResp.status()).toBe(200)
    await expect(page.getByRole('heading', { name: 'Quản trị' })).toBeVisible()
    await page.getByRole('button', { name: 'Tài khoản', exact: true }).click()
    await page.getByRole('button', { name: 'Tạo tài khoản', exact: true }).click()

    const createDialog = page.getByRole('dialog', { name: 'Tạo tài khoản' })
    await expect(createDialog.getByLabel('Mật khẩu', { exact: true })).toHaveCount(0)
    await createDialog.getByLabel('Email', { exact: true }).fill(analystEmail)
    await createDialog.getByLabel('Họ tên', { exact: true }).fill('Audit Analyst')
    await createDialog.getByLabel('Vai trò', { exact: true }).selectOption('analyst')
    await createDialog.getByRole('button', { name: 'Tạo tài khoản', exact: true }).click()

    const inviteDialog = page.getByRole('dialog', { name: 'Liên kết kích hoạt tài khoản' })
    await expect(inviteDialog).toBeVisible()
    const inviteUrl = capturedMailAvailable()
      ? new URL(page.url()).origin + '/#/activate?token=' + stagingAccountToken(analystEmail, 'invite')
      : await inviteDialog.getByLabel('Liên kết dùng một lần', { exact: true }).inputValue()
    expect(inviteUrl).toContain('#/activate?token=')
    await inviteDialog.getByRole('button', { name: 'Đóng', exact: true }).first().click()

    await Promise.all([
      page.waitForResponse(res => new URL(res.url()).pathname === `${auth}/logout`),
      page.getByRole('button', { name: 'Đăng xuất', exact: true }).click(),
    ])
    await expect(page.getByRole('heading', { name: 'Tổng quan rủi ro doanh nghiệp' })).toBeVisible()

    await page.goto('/' + new URL(inviteUrl).hash)
    await expect(page.getByRole('heading', { name: 'Kích hoạt tài khoản' })).toBeVisible()
    await page.getByLabel('Mật khẩu mới', { exact: true }).fill(analystPassword1)
    await page.getByLabel('Xác nhận mật khẩu', { exact: true }).fill(analystPassword1)
    const [activateResp] = await Promise.all([
      page.waitForResponse(res => new URL(res.url()).pathname === `${auth}/activate-invite`),
      page.getByRole('button', { name: 'Kích hoạt tài khoản', exact: true }).click(),
    ])
    expect(activateResp.status()).toBe(200)
    await expect(page.getByRole('heading', { name: 'Tổng quan doanh nghiệp' })).toBeVisible()
    await expect(page.getByRole('button', { name: 'Tài khoản và đổi mật khẩu', exact: true })).toContainText('Audit Analyst')

    // (b) Analyst creates a Watchlist + adds FPT + types draft values into #/scoring -> logs out -> hash resets to #/, draft cleared -> Admin logs in -> ZERO analyst watchlists, empty scoring draft.
    await page.goto('/#/watchlists')
    await page.getByRole('button', { name: 'Tạo danh sách', exact: true }).click()
    const wlDialog = page.getByRole('dialog', { name: 'Tạo danh sách theo dõi' })
    await wlDialog.getByLabel('Tên danh sách', { exact: true }).fill(analystListName)
    await wlDialog.getByRole('button', { name: 'Tạo danh sách', exact: true }).click()
    await expect(page).toHaveURL(/#\/watchlists\/\d+$/)

    await page.getByRole('button', { name: 'Thêm doanh nghiệp', exact: true }).click()
    const addDialog = page.getByRole('dialog', { name: 'Thêm doanh nghiệp' })
    await addDialog.getByLabel('Mã chứng khoán', { exact: true }).fill('FPT')
    await addDialog.getByRole('button', { name: 'Thêm doanh nghiệp', exact: true }).click()
    await expect(page.getByRole('link').filter({ has: page.getByText('FPT', { exact: true }) })).toBeVisible()

    await page.goto('/#/scoring')
    const workspace = page.locator('div:not([hidden]) > .scoring-workspace')
    await expect(workspace).toBeVisible()
    const currentYear = await workspace.getByLabel('Năm tài chính gần nhất', { exact: true }).inputValue()
    await workspace.getByLabel(`Tổng tài sản · ${currentYear}`, { exact: true }).fill('123.456')

    const draftKeysBeforeLogout = await page.evaluate(() =>
      Object.keys(sessionStorage).filter(k => k.startsWith('riskdesk:draft:')),
    )
    expect(draftKeysBeforeLogout.length).toBeGreaterThan(0)

    await Promise.all([
      page.waitForResponse(res => new URL(res.url()).pathname === `${auth}/logout`),
      page.getByRole('button', { name: 'Đăng xuất', exact: true }).click(),
    ])
    await expect(page.getByRole('heading', { name: 'Tổng quan rủi ro doanh nghiệp' })).toBeVisible()
    expect(new URL(page.url()).hash).toBe('#/')

    const draftKeysAfterLogout = await page.evaluate(() =>
      Object.keys(sessionStorage).filter(k => k.startsWith('riskdesk:draft:')),
    )
    expect(draftKeysAfterLogout).toEqual([])

    await signIn(page, auditAdminEmail, auditAdminPassword)
    await expect(page.getByRole('heading', { name: 'Tổng quan doanh nghiệp' })).toBeVisible()

    await page.goto('/#/watchlists')
    await expect(page.getByText('Chưa có danh sách theo dõi. Chọn Tạo danh sách để bắt đầu.', { exact: true })).toBeVisible()
    await expect(page.getByText(analystListName, { exact: true })).toHaveCount(0)

    await page.goto('/#/scoring')
    const adminWorkspace = page.locator('div:not([hidden]) > .scoring-workspace')
    await expect(adminWorkspace).toBeVisible()
    await expect(adminWorkspace.getByLabel(`Tổng tài sản · ${currentYear}`, { exact: true })).toHaveValue('')

    // (e) Dashboard "Thoát vùng Cao" drill-down, /analytics ExchangeHeatmap keeps HOSE + HNX visible, Company Profile EBIT vs Interest positive scale, Compare Decree 155 "Ngoài phạm vi" for VCB.
    await page.goto('/#/')
    const improvedCard = page.locator('a.kpi-strip-card[href*="transition=improved_from_high"]')
    await expect(improvedCard).toBeVisible()
    await expect(improvedCard).not.toContainText('…')
    expect(await improvedCard.getAttribute('href')).toContain('transition=improved_from_high')

    await Promise.all([
      page.waitForResponse(res => new URL(res.url()).pathname === '/api/v1/screening/ranking' && new URL(res.url()).searchParams.get('transition') === 'improved_from_high' && res.status() === 200),
      improvedCard.click(),
    ])
    await expect(page).toHaveURL(/#\/screening\?.*transition=improved_from_high/)
    await expect(page.getByText('Chuyển dịch: Thoát vùng Cao')).toBeVisible()

    await page.goto('/#/analytics')
    const heatmap = page.locator('table.heatmap')
    await expect(heatmap).toBeVisible()
    const hoseRow = heatmap.locator('tbody tr').filter({ has: page.locator('th', { hasText: /^HOSE$/ }) })
    const hnxRow = heatmap.locator('tbody tr').filter({ has: page.locator('th', { hasText: /^HNX$/ }) })
    await expect(hoseRow.locator('.heatmap-cell').last()).toBeVisible()
    await expect(hnxRow.locator('.heatmap-cell').last()).toBeVisible()

    await Promise.all([
      page.waitForResponse(res => new URL(res.url()).pathname === '/api/v1/analytics/market' && new URL(res.url()).searchParams.get('exchange') === 'HOSE' && res.status() === 200),
      hoseRow.locator('.heatmap-cell').last().click(),
    ])
    await expect(page).toHaveURL(/#\/analytics\?.*exchange=HOSE/)
    await expect(hoseRow.locator('.heatmap-cell').last()).toBeVisible()
    await expect(hnxRow.locator('.heatmap-cell').last()).toBeVisible()

    await page.goto('/#/companies/FPT?tab=financials')
    await expect(page.getByRole('heading', { name: 'EBIT và Chi phí lãi vay (tỷ đồng)' })).toBeVisible()
    await expect(page.getByLabel('So sánh EBIT và chi phí lãi vay theo năm, tỷ đồng')).toBeVisible()
    await page.getByText('Xem bảng EBIT, chi phí lãi vay và biên lợi nhuận', { exact: true }).click()
    const ebitTable = page.getByRole('region', { name: 'Bảng đối chiếu EBIT, chi phí lãi vay và biên lợi nhuận theo năm' })
    await expect(ebitTable).toBeVisible()
    const interestCells = await ebitTable.locator('tbody tr td:nth-child(3)').allInnerTexts()
    const numericInterest = interestCells
      .map(text => text.trim())
      .filter(text => text !== '—')
    expect(numericInterest.length).toBeGreaterThan(0)
    const parseBillions = (text: string) => Number(text.replace(/\s*tỷ đồng$/, '').replaceAll('.', '').replace(',', '.'))
    for (const cellText of numericInterest) {
      expect(cellText).not.toMatch(/^[−-]/)
      const parsed = parseBillions(cellText)
      expect(Number.isFinite(parsed) && parsed >= 0, `Expected non-negative interest expense, got "${cellText}"`).toBe(true)
    }
    expect(numericInterest.some(text => parseBillions(text) > 0)).toBe(true)

    await page.goto('/#/compare?companies=FPT,VCB')
    const vcbCard = page.locator('.compare-card').filter({ hasText: 'VCB' })
    await expect(vcbCard).toBeVisible()
    await expect(vcbCard.locator('.risk-badge', { hasText: 'Ngoài phạm vi' })).toBeVisible()
    await expect(vcbCard.locator('.compare-flag')).toHaveText('Ngoài phạm vi')
    const decreeRow = page.getByRole('row').filter({ has: page.getByText('Cảnh báo NĐ 155', { exact: true }) })
    await expect(decreeRow).toContainText('Ngoài phạm vi')

    // (c) Real SMTP forgot-password OTP -> verify -> reset -> old password fails.
    await Promise.all([
      page.waitForResponse(res => new URL(res.url()).pathname === `${auth}/logout`),
      page.getByRole('button', { name: 'Đăng xuất', exact: true }).click(),
    ])
    await expect(page.getByRole('heading', { name: 'Tổng quan rủi ro doanh nghiệp' })).toBeVisible()
    await page.goto('/#/login')
    await page.getByRole('button', { name: 'Quên mật khẩu?', exact: true }).click()
    await expect(page.getByRole('heading', { name: 'Quên mật khẩu' })).toBeVisible()
    await page.getByLabel('Email tài khoản', { exact: true }).fill(analystEmail)
    const forgotRequestedAt = Date.now()
    const [forgotResp] = await Promise.all([
      page.waitForResponse(res => new URL(res.url()).pathname === `${auth}/forgot-password`),
      page.getByRole('button', { name: 'Gửi mã xác nhận', exact: true }).click(),
    ])
    expect(forgotResp.status()).toBe(200)
    const forgotJson = await forgotResp.json() as { challenge_id: string; expires_in: number; resend_after: number }
    expect(Object.keys(forgotJson).sort()).toEqual(['challenge_id', 'expires_in', 'message', 'resend_after'])
    expect(forgotJson.expires_in).toBeGreaterThan(0)
    expect(forgotJson.resend_after).toBeGreaterThan(0)
    await enterPrivateOtp(page, analystEmail, 'password_reset', forgotRequestedAt)
    const [verifyResetResp] = await Promise.all([
      page.waitForResponse(res => new URL(res.url()).pathname === `${auth}/password-reset/verify-otp`),
      page.getByRole('button', { name: 'Xác nhận mã', exact: true }).click(),
    ])
    expect(verifyResetResp.status()).toBe(200)
    await page.getByLabel('Mật khẩu mới', { exact: true }).fill(analystPassword2)
    await page.getByLabel('Xác nhận mật khẩu mới', { exact: true }).fill(analystPassword2)
    const [resetResp] = await Promise.all([
      page.waitForResponse(res => new URL(res.url()).pathname === `${auth}/reset-password`),
      page.getByRole('button', { name: 'Đặt lại mật khẩu', exact: true }).click(),
    ])
    expect(resetResp.status()).toBe(204)
    await expect(page.getByRole('heading', { name: 'Đăng nhập' })).toBeVisible()
    await expect(page.getByText('Đã đặt lại mật khẩu thành công. Vui lòng đăng nhập bằng mật khẩu mới.')).toBeVisible()

    allowOneExpected401 = true
    await signIn(page, analystEmail, analystPassword1, 401)
    await expect(page.getByRole('alert')).toBeVisible()
    const analystSession = await signIn(page, analystEmail, analystPassword2, 200)
    expect(analystSession?.user_info.role).toBe('analyst')
    await expect(page.getByRole('heading', { name: 'Tổng quan doanh nghiệp' })).toBeVisible()

    // (d) Account Dialog: update full_name (PATCH /users/me) + Change Password (wrong current password returns 400 & keeps user logged in; valid change prompts clean re-login).
    await page.getByRole('button', { name: 'Tài khoản và đổi mật khẩu', exact: true }).click()
    // The account dialog title follows the current task (profile, OTP, password).
    const accountDialog = page.getByRole('dialog').filter({
      has: page.getByRole('group', { name: 'Thiết lập tài khoản', exact: true }),
    })
    await expect(accountDialog).toBeVisible()
    await accountDialog.getByLabel('Họ và tên', { exact: true }).fill('Audit Analyst Updated')
    const [patchMeResp] = await Promise.all([
      page.waitForResponse(res => res.request().method() === 'PATCH' && new URL(res.url()).pathname === '/api/v1/users/me'),
      accountDialog.getByRole('button', { name: 'Lưu hồ sơ', exact: true }).click(),
    ])
    expect(patchMeResp.status()).toBe(200)
    expect((await patchMeResp.json() as Schema<'UserInfo'>).full_name).toBe('Audit Analyst Updated')
    await expect(accountDialog.getByText('Đã cập nhật hồ sơ cá nhân.', { exact: true })).toBeVisible()

    await accountDialog.getByRole('group', { name: 'Thiết lập tài khoản' }).getByRole('button', { name: 'Đổi mật khẩu', exact: true }).click()
    await accountDialog.getByLabel('Mật khẩu hiện tại', { exact: true }).fill('WrongCurrentPassword!')
    allowOneExpected400 = true
    const [badChangeResp] = await Promise.all([
      page.waitForResponse(res => new URL(res.url()).pathname === `${auth}/change-password/request-otp`),
      accountDialog.getByRole('button', { name: 'Gửi mã xác nhận', exact: true }).click(),
    ])
    expect(badChangeResp.status()).toBe(400)
    await expect(accountDialog).toBeVisible()
    await expect(accountDialog.getByRole('alert')).toBeVisible()
    expect(await page.evaluate(() => Boolean(sessionStorage.getItem('riskdesk-session')))).toBe(true)

    await accountDialog.getByLabel('Mật khẩu hiện tại', { exact: true }).fill(analystPassword2)
    const changeRequestedAt = Date.now()
    const [changeOtpResp] = await Promise.all([
      page.waitForResponse(res => new URL(res.url()).pathname === `${auth}/change-password/request-otp`),
      accountDialog.getByRole('button', { name: 'Gửi mã xác nhận', exact: true }).click(),
    ])
    expect(changeOtpResp.status()).toBe(200)
    await enterPrivateOtp(page, analystEmail, 'password_change', changeRequestedAt)
    const [verifyChangeResp] = await Promise.all([
      page.waitForResponse(res => new URL(res.url()).pathname === `${auth}/change-password/verify-otp`),
      accountDialog.getByRole('button', { name: 'Xác nhận mã', exact: true }).click(),
    ])
    expect(verifyChangeResp.status()).toBe(200)
    await accountDialog.getByLabel('Mật khẩu mới', { exact: true }).fill(analystPassword3)
    await accountDialog.getByLabel('Xác nhận mật khẩu mới', { exact: true }).fill(analystPassword3)
    // change-password increments auth_version, so the follow-up fail-safe POST /auth/logout receives 401 before clearing storage.
    allowOneExpected401 = true
    const [goodChangeResp] = await Promise.all([
      page.waitForResponse(res => new URL(res.url()).pathname === `${auth}/change-password`),
      accountDialog.locator('form').getByRole('button', { name: 'Đổi mật khẩu', exact: true }).click(),
    ])
    expect(goodChangeResp.status()).toBe(204)
    await expect(page.getByRole('heading', { name: 'Tổng quan rủi ro doanh nghiệp' })).toBeVisible()
    await page.goto('/#/login')
    await expect(page.getByText('Đã đổi mật khẩu thành công. Vui lòng đăng nhập lại bằng mật khẩu mới.')).toBeVisible()

    const reloginSession = await signIn(page, analystEmail, analystPassword3, 200)
    expect(reloginSession?.user_info.full_name).toBe('Audit Analyst Updated')
    await expect(page.getByRole('heading', { name: 'Tổng quan doanh nghiệp' })).toBeVisible()
    await expect(page.getByRole('button', { name: 'Tài khoản và đổi mật khẩu', exact: true })).toContainText('Audit Analyst Updated')
    await page.waitForLoadState('networkidle')
  } finally {
    expect.soft(browserErrors, 'All console errors and uncaught page errors').toEqual([])
    expect.soft(serverErrors, 'All HTTP responses with status >= 500').toEqual([])
  }
})
