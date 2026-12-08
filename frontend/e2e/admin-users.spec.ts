import { openSignIn, isPreviewToolbarCspMessage } from './auth-navigation'
import { stagingAccountToken } from './staging-mail'
import { randomUUID } from 'node:crypto'
import { expect, test, type Page } from '@playwright/test'
import type { Schema } from '../src/lib/api'

const auth = '/api/v1/auth'

async function signIn(page: Page, email: string, password: string) {
  await openSignIn(page)
  await page.getByLabel('Email', { exact: true }).fill(email)
  await page.getByLabel('Mật khẩu', { exact: true }).fill(password)
  const [response] = await Promise.all([
    page.waitForResponse(result => new URL(result.url()).pathname === `${auth}/login`),
    page.getByRole('button', { name: 'Đăng nhập', exact: true }).click(),
  ])
  expect(response.status()).toBe(200)
  return await response.json() as Schema<'TokenResponse'>
}

test('admin invites, deactivates, reactivates, reissues invite, and user activates account', async ({ page, request }) => {
  const adminEmail = process.env.PLAYWRIGHT_EMAIL!
  const adminPassword = process.env.PLAYWRIGHT_PASSWORD!
  expect(adminEmail, 'Set PLAYWRIGHT_EMAIL to a disposable real-stack admin').toBeTruthy()
  expect(adminPassword, 'Set PLAYWRIGHT_PASSWORD for that disposable account').toBeTruthy()
  const email = `e2e-admin-users-${randomUUID()}@example.test`
  const password = randomUUID()
  const browserErrors: string[] = []
  const serverErrors: string[] = []
  const unauthorizedResponses: string[] = []
  page.on('console', message => {
    if (message.type() === 'error' && !isPreviewToolbarCspMessage(message.text())) browserErrors.push(message.text())
  })
  page.on('pageerror', error => browserErrors.push(error.message))
  page.on('response', response => {
    if (response.status() === 401) {
      unauthorizedResponses.push(`${response.request().method()} ${new URL(response.url()).pathname}`)
    }
    if (response.status() >= 500) {
      serverErrors.push(`${response.status()} ${response.request().method()} ${new URL(response.url()).pathname}`)
    }
  })

  try {
    await page.goto('/#/admin')
    const admin = await signIn(page, adminEmail, adminPassword)
    expect(admin.user_info.role).toBe('admin')
    await page.getByRole('button', { name: 'Tài khoản', exact: true }).click()
    await page.getByRole('button', { name: 'Tạo tài khoản', exact: true }).click()
    const form = page.getByRole('dialog', { name: 'Tạo tài khoản' })
    await expect(form.getByLabel('Mật khẩu', { exact: true })).toHaveCount(0)
    await form.getByLabel('Email', { exact: true }).fill(email)
    await form.getByLabel('Họ tên', { exact: true }).fill('Browser lifecycle test')
    await form.getByRole('button', { name: 'Tạo tài khoản', exact: true }).click()

    const initialDialog = page.getByRole('dialog', { name: 'Liên kết kích hoạt tài khoản' })
    await expect(initialDialog).toBeVisible()
    const initialInviteUrl = process.env.RISKDESK_STAGING_SSH_KEY
      ? new URL(page.url()).origin + '/#/activate?token=' + stagingAccountToken(email, 'invite')
      : await initialDialog.getByLabel('Liên kết dùng một lần', { exact: true }).inputValue()
    expect(initialInviteUrl).toContain('#/activate?token=')
    await initialDialog.getByRole('button', { name: 'Đóng', exact: true }).first().click()

    const row = page.getByRole('row').filter({ has: page.getByText(email, { exact: true }) })
    await expect(row.getByText('Chờ kích hoạt', { exact: true })).toBeVisible()
    const deactivate = row.getByRole('button', { name: 'Vô hiệu hóa', exact: true })
    page.once('dialog', dialog => dialog.dismiss())
    await deactivate.click()
    await expect(row.getByText('Chờ kích hoạt', { exact: true })).toBeVisible()
    page.once('dialog', dialog => dialog.accept())
    await deactivate.click()
    await expect(row.getByText('Đã vô hiệu hóa', { exact: true })).toBeVisible()
    await expect(row.getByRole('button', { name: 'Sửa', exact: true })).toHaveCount(0)
    await expect(row.getByRole('button', { name: 'Cấp lại liên kết mời', exact: true })).toHaveCount(0)
    const deniedInvite = await request.post(`${auth}/activate-invite`, {
      data: { token: new URL(initialInviteUrl).hash.split('token=')[1], new_password: password },
    })
    expect(deniedInvite.status()).toBe(400)

    await row.getByRole('button', { name: 'Kích hoạt lại', exact: true }).click()
    await expect(row.getByText('Chờ kích hoạt', { exact: true })).toBeVisible()
    await expect(row.getByRole('button', { name: 'Sửa', exact: true })).toBeEnabled()

    await row.getByRole('button', { name: 'Cấp lại liên kết mời', exact: true }).click()
    const reissuedDialog = page.getByRole('dialog', { name: 'Liên kết kích hoạt tài khoản' })
    await expect(reissuedDialog).toBeVisible()
    const reissuedInviteUrl = process.env.RISKDESK_STAGING_SSH_KEY
      ? new URL(page.url()).origin + '/#/activate?token=' + stagingAccountToken(email, 'invite')
      : await reissuedDialog.getByLabel('Liên kết dùng một lần', { exact: true }).inputValue()
    expect(reissuedInviteUrl).toContain('#/activate?token=')
    expect(reissuedInviteUrl).not.toBe(initialInviteUrl)
    await reissuedDialog.getByRole('button', { name: 'Đóng', exact: true }).first().click()

    // Lifecycle test: finish authenticated reads before intentionally revoking the token.
    await page.waitForLoadState('networkidle')
    const [loggedOut] = await Promise.all([
      page.waitForResponse(result => new URL(result.url()).pathname === `${auth}/logout`),
      page.getByRole('button', { name: 'Đăng xuất', exact: true }).click(),
    ])
    expect(loggedOut.status()).toBe(204)
    await expect(page.getByRole('heading', { name: 'Tổng quan rủi ro doanh nghiệp' })).toBeVisible()
    const me = await request.get(`${auth}/me`, { headers: { Authorization: `Bearer ${admin.access_token}` } })
    expect(me.status()).toBe(401)

    await page.goto('/' + new URL(reissuedInviteUrl).hash)
    await expect(page.getByRole('heading', { name: 'Kích hoạt tài khoản RiskDesk' })).toBeVisible()
    await page.getByLabel('Mật khẩu mới', { exact: true }).fill(password)
    await page.getByLabel('Xác nhận mật khẩu', { exact: true }).fill(password)
    const [activateResp] = await Promise.all([
      page.waitForResponse(result => new URL(result.url()).pathname === `${auth}/activate-invite`),
      page.getByRole('button', { name: 'Kích hoạt tài khoản', exact: true }).click(),
    ])
    expect(activateResp.status()).toBe(200)
    await expect(page.getByRole('heading', { name: 'Tổng quan doanh nghiệp' })).toBeVisible()

    await page.waitForLoadState('networkidle')
    const [userLoggedOut] = await Promise.all([
      page.waitForResponse(result => new URL(result.url()).pathname === `${auth}/logout`),
      page.getByRole('button', { name: 'Đăng xuất', exact: true }).click(),
    ])
    expect(userLoggedOut.status()).toBe(204)
    const reactivated = await signIn(page, email, password)
    expect(reactivated.user_info).toMatchObject({ email, role: 'analyst', full_name: 'Browser lifecycle test' })
    await expect(page.getByRole('heading', { name: 'Tổng quan doanh nghiệp' })).toBeVisible()
    await page.waitForLoadState('networkidle')
  } finally {
    expect.soft(unauthorizedResponses, 'Unexpected page API 401 responses').toEqual([])
    expect.soft(browserErrors, 'All console errors and uncaught page errors').toEqual([])
    expect.soft(serverErrors, 'All HTTP responses with status >= 500').toEqual([])
  }
})
