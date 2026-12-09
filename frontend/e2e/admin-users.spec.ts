import { openSignIn, isPreviewToolbarCspMessage } from './auth-navigation'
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

test('admin restrictions and registered member lifecycle', async ({ page, request }) => {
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
    await expect(page.getByRole('button', { name: 'Tạo tài khoản', exact: true })).toHaveCount(0)
    const authHeaders = { Authorization: `Bearer ${admin.access_token}` }
    expect((await request.post('/api/v1/admin/users', {
      headers: authHeaders, data: { email, role: 'analyst' },
    })).status()).toBe(403)
    const registered = await request.post(`${auth}/register`, {
      data: { email, password, full_name: 'Browser lifecycle test' },
    })
    expect(registered.status()).toBe(201)
    const member = (await registered.json() as Schema<'TokenResponse'>).user_info
    expect((await request.patch(`/api/v1/admin/users/${admin.user_info.id}`, {
      headers: authHeaders, data: { role: 'analyst' },
    })).status()).toBe(403)
    expect((await request.patch(`/api/v1/admin/users/${member.id}`, {
      headers: authHeaders, data: { full_name: 'Changed' },
    })).status()).toBe(422)
    await page.reload()
    await page.getByRole('button', { name: 'Tài khoản', exact: true }).click()
    const ownRow = page.getByRole('row').filter({ has: page.getByText(adminEmail, { exact: true }) })
    await expect(ownRow.getByRole('button', { name: 'Sửa', exact: true })).toHaveCount(0)
    const row = page.getByRole('row').filter({ has: page.getByText(email, { exact: true }) })
    await expect(row.getByText('Đang hoạt động', { exact: true })).toBeVisible()
    const deactivate = row.getByRole('button', { name: 'Vô hiệu hóa', exact: true })
    page.once('dialog', dialog => dialog.dismiss())
    await deactivate.click()
    await expect(row.getByText('Đang hoạt động', { exact: true })).toBeVisible()
    page.once('dialog', dialog => dialog.accept())
    await deactivate.click()
    await expect(row.getByText('Đã vô hiệu hóa', { exact: true })).toBeVisible()
    await expect(row.getByRole('button', { name: 'Sửa', exact: true })).toHaveCount(0)
    await expect(row.getByRole('button', { name: 'Cấp lại liên kết mời', exact: true })).toHaveCount(0)
    await row.getByRole('button', { name: 'Kích hoạt lại', exact: true }).click()
    await expect(row.getByText('Đang hoạt động', { exact: true })).toBeVisible()
    await expect(row.getByRole('button', { name: 'Sửa', exact: true })).toBeEnabled()

    await row.getByRole('button', { name: 'Sửa', exact: true }).click()
    const form = page.getByRole('dialog', { name: 'Sửa tài khoản' })
    await expect(form.getByLabel('Họ tên', { exact: true })).toHaveAttribute('readonly', '')
    await form.getByRole('button', { name: 'Đóng', exact: true }).first().click()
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
