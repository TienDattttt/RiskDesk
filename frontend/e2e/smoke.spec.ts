import { expect, test } from '@playwright/test'
import { isPreviewToolbarCspMessage } from './auth-navigation'
import type { Schema } from '../src/lib/api'

// Detect broken authentication, an empty dashboard, a missing FPT profile,
// and browser/server errors while exercising the real deployed application.
test('real login opens the populated Dashboard and FPT Company Profile', async ({ page }) => {
  const email = process.env.PLAYWRIGHT_EMAIL
  const password = process.env.PLAYWRIGHT_PASSWORD
  expect(email, 'Set PLAYWRIGHT_EMAIL to a disposable real-stack account').toBeTruthy()
  expect(password, 'Set PLAYWRIGHT_PASSWORD for that disposable account').toBeTruthy()

  const browserErrors: string[] = []
  const serverErrors: string[] = []
  page.on('console', message => {
    if (message.type() === 'error' && !isPreviewToolbarCspMessage(message.text())) browserErrors.push(message.text())
  })
  page.on('pageerror', error => browserErrors.push(error.message))
  page.on('response', response => {
    if (response.status() >= 500) {
      serverErrors.push(`${response.status()} ${response.request().method()} ${new URL(response.url()).pathname}`)
    }
  })

  try {
    await page.goto('/#/login')
    await expect(page.getByRole('heading', { name: 'Đăng nhập RiskDesk' })).toBeVisible()
    await page.getByLabel('Email', { exact: true }).fill(email!)
    await page.getByLabel('Mật khẩu', { exact: true }).fill(password!)
    const summaryResponse = page.waitForResponse(response =>
      new URL(response.url()).pathname === '/api/v1/portfolio/summary')
    await page.getByRole('button', { name: 'Đăng nhập', exact: true }).click()
    await expect(page.getByRole('heading', { name: 'Tổng quan doanh nghiệp' })).toBeVisible()
    const summaryHttp = await summaryResponse
    expect(summaryHttp.ok(), 'Dashboard summary request succeeds').toBe(true)
    const summary = await summaryHttp.json() as Schema<'Summary'>
    expect(summary.total_companies, 'The real scored universe is populated').toBeGreaterThan(0)
    await expect(page.getByText('Doanh nghiệp có dự báo', { exact: true })).toBeVisible()
    await expect(page.locator('.coverage strong')).toHaveText(new Intl.NumberFormat('vi-VN').format(summary.total_companies))
    await expect(page.getByRole('button', { name: 'Xuất CSV', exact: true })).toBeEnabled()

    await page.getByRole('button', { name: 'Tìm doanh nghiệp', exact: true }).click()
    await page.getByRole('textbox', { name: 'Mã hoặc tên doanh nghiệp' }).fill('FPT')
    const fptResponse = page.waitForResponse(response =>
      new URL(response.url()).pathname === '/api/v1/analytics/companies/FPT')
    await page.getByRole('dialog').getByRole('link').filter({ has: page.getByText('FPT', { exact: true }) }).click()
    await expect(page).toHaveURL(/#\/companies\/FPT(?:\?|$)/)
    const fptHttp = await fptResponse
    expect(fptHttp.ok(), 'FPT analytics request succeeds').toBe(true)
    const fpt = await fptHttp.json() as Schema<'CompanyAnalytics'>
    expect(fpt.company.ticker).toBe('FPT')
    expect(fpt.years.length, 'FPT contains actual fiscal observations').toBeGreaterThan(0)
    await expect(page.getByRole('heading', { name: fpt.company.name, exact: true })).toBeVisible()
    await expect(page.getByRole('navigation', { name: 'Nội dung hồ sơ' })).toBeVisible()
    await expect(page.getByRole('heading', { name: 'Tình hình tài chính', exact: true })).toBeVisible()
    await expect(page.locator('.company-overview .company-figures').first().locator('dd').first()).toHaveText(/\d/)
    await expect(page.getByRole('heading', { name: /^Tổng quan tín hiệu rủi ro · \d{4}$/ })).toBeVisible()
    await expect(page.getByRole('alert')).toHaveCount(0)
    // Finish outstanding requests before evaluating the collected error events.
    await page.waitForLoadState('networkidle')
  } finally {
    expect.soft(browserErrors, 'All console errors and uncaught page errors').toEqual([])
    expect.soft(serverErrors, 'All HTTP responses with status >= 500').toEqual([])
  }
})
