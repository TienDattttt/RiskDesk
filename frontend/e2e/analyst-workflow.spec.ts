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

async function fillStatementPeriod(root: Page | ReturnType<Page['locator']>, year: string, values: Record<string, string>) {
  const labels: [string, string][] = [
    ['Tổng tài sản', values.total_assets],
    ['Tổng nợ phải trả', values.liabilities],
    ['Vốn chủ sở hữu', values.equity],
    ['Tài sản ngắn hạn', values.current_assets],
    ['Nợ ngắn hạn', values.current_liabilities],
    ['Hàng tồn kho ròng', values.inventories],
    ['Tiền và tương đương tiền', values.cash],
    ['Doanh thu thuần', values.revenue],
    ['Lợi nhuận sau thuế', values.net_income],
    ['EBIT', values.ebit],
    ['Chi phí lãi vay', values.interest_expense],
    ['Lưu chuyển tiền thuần từ hoạt động kinh doanh', values.cfo],
  ]
  for (const [label, amount] of labels) {
    await root.getByLabel(`${label} · ${year}`, { exact: true }).fill(amount)
  }
}

test('analyst scoring rejects ambiguous dots, keeps watchlist GET read-only until ack-view, and verifies reports', async ({ page }) => {
  const email = process.env.PLAYWRIGHT_EMAIL!
  const password = process.env.PLAYWRIGHT_PASSWORD!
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
    await page.goto('/#/scoring')
    await signIn(page, email, password)
    await expect(page.getByRole('heading', { name: 'Dự báo cho doanh nghiệp của bạn' })).toBeVisible()

    // 1. Custom Statement Scoring: ambiguous dot format rejected; strict vi-VN numbers score cleanly.
    const workspace = page.locator('div:not([hidden]) > .scoring-workspace')
    const currentYear = await workspace.getByLabel('Năm tài chính gần nhất', { exact: true }).inputValue()
    const previousYear = String(Number(currentYear) - 1)
    await fillStatementPeriod(workspace, currentYear, {
      total_assets: '0.500', liabilities: '600', equity: '400', current_assets: '300',
      current_liabilities: '200', inventories: '50', cash: '50', revenue: '800',
      net_income: '-20', ebit: '10', interest_expense: '30', cfo: '-40',
    })
    await fillStatementPeriod(workspace, previousYear, {
      total_assets: '900', liabilities: '450', equity: '450', current_assets: '350',
      current_liabilities: '150', inventories: '80', cash: '40', revenue: '700',
      net_income: '25', ebit: '50', interest_expense: '20', cfo: '60',
    })
    await workspace.getByRole('button', { name: 'Xem dự báo', exact: true }).click()
    await expect(page.getByRole('alert')).toContainText(/tổng tài sản/i)
    await expect(page.locator('.scoring-outcome .risk-readout')).toHaveCount(0)

    await workspace.getByLabel(`Tổng tài sản · ${currentYear}`, { exact: true }).fill('1.000')
    const [scoreResp] = await Promise.all([
      page.waitForResponse(res => res.request().method() === 'POST' && new URL(res.url()).pathname === '/api/v1/inference/predict/statements'),
      workspace.getByRole('button', { name: 'Xem dự báo', exact: true }).click(),
    ])
    expect(scoreResp.status()).toBe(200)
    const gauge = workspace.locator('.scoring-outcome .score-gauge-head > strong')
    await expect(gauge).toBeVisible()
    const formattedScore = (await gauge.innerText()).replace(/\s*\/\s*1$/, '').trim()
    expect(formattedScore).toMatch(/^(?:[01],\d{3}|<0,001|>0,999)$/)
    expect(formattedScore).not.toContain('%')
    await expect(workspace.locator('.scoring-outcome .risk-badge').first()).toBeVisible()
    await expect(workspace.locator('.scoring-outcome .risk-readout')).toContainText('thấp hơn chi phí lãi vay')
    await expect(workspace.locator('.scoring-outcome .factor-diverging-plot svg')).toBeVisible()
    expect(await workspace.locator('.scoring-outcome').innerText()).not.toContain('missingindicator')

    // 2. Watchlists: GET detail does not advance checkpoint; ?year= link preserved; POST /ack-view updates checkpoint.
    await page.goto('/#/watchlists')
    await page.getByRole('button', { name: 'Tạo danh sách', exact: true }).click()
    const listName = `E2E Analyst ${randomUUID().slice(0, 8)}`
    const dialog = page.getByRole('dialog', { name: 'Tạo danh sách theo dõi' })
    await dialog.getByLabel('Tên danh sách', { exact: true }).fill(listName)
    await dialog.getByRole('button', { name: 'Tạo danh sách', exact: true }).click()
    await expect(page).toHaveURL(/#\/watchlists\/\d+$/)

    await page.getByRole('button', { name: 'Thêm doanh nghiệp', exact: true }).click()
    const itemDialog = page.getByRole('dialog', { name: 'Thêm doanh nghiệp' })
    await itemDialog.getByLabel('Mã chứng khoán', { exact: true }).fill('FPT')
    await itemDialog.getByRole('button', { name: 'Thêm doanh nghiệp', exact: true }).click()
    await expect(page.getByRole('link').filter({ has: page.getByText('FPT', { exact: true }) })).toBeVisible()

    await page.reload()
    await expect(page.getByText(/So sánh từ lần đánh dấu trước/)).toHaveCount(0)
    await Promise.all([
      page.waitForURL(/#\/companies\/FPT\?.*year=\d{4}/),
      page.getByRole('link').filter({ has: page.getByText('FPT', { exact: true }) }).click(),
    ])
    await page.goBack()
    await expect(page).toHaveURL(/#\/watchlists\/\d+$/)
    await expect(page.getByText(/So sánh từ lần đánh dấu trước/)).toHaveCount(0)

    const [ackResp] = await Promise.all([
      page.waitForResponse(res => res.request().method() === 'POST' && /\/api\/v1\/watchlists\/\d+\/ack-view$/.test(new URL(res.url()).pathname)),
      page.getByRole('button', { name: 'Đánh dấu đã xem', exact: true }).click(),
    ])
    expect(ackResp.status()).toBe(200)
    await expect(page.getByText(/So sánh từ lần đánh dấu trước/)).toBeVisible()

    page.once('dialog', d => d.accept())
    await page.getByRole('button', { name: 'Xóa danh sách', exact: true }).click()
    await expect(page).toHaveURL(/#\/watchlists$/)

    // 3. Company PDF & Reports metadata/download verification.
    await page.goto('/#/companies/FPT?tab=risk')
    const [pdfCreateResp] = await Promise.all([
      page.waitForResponse(res => res.request().method() === 'POST' && /\/api\/v1\/reports\/company\/FPT/.test(new URL(res.url()).pathname)),
      page.getByRole('button', { name: 'Tải PDF', exact: true }).click(),
    ])
    expect(pdfCreateResp.status()).toBe(201)
    const createdReport = await pdfCreateResp.json() as Schema<'ReportCreated'>
    await expect(page.getByText('Đã tải báo cáo dự báo PDF.')).toBeVisible()

    await page.goto('/#/reports')
    const reportRow = page.getByRole('row').filter({ has: page.getByText(`#${createdReport.report_id}`, { exact: true }) })
    await expect(reportRow).toBeVisible()
    await expect(reportRow).toContainText('FPT')
    const downloadButton = reportRow.getByRole('button', { name: 'Tải tệp', exact: true })
    await expect(downloadButton).toBeEnabled()
    const [dlResp] = await Promise.all([
      page.waitForResponse(res => new URL(res.url()).pathname === `/api/v1/reports/${createdReport.report_id}/download`),
      downloadButton.click(),
    ])
    expect(dlResp.status()).toBe(200)
    await page.waitForLoadState('networkidle')
  } finally {
    expect.soft(browserErrors, 'All console errors and uncaught page errors').toEqual([])
    expect.soft(serverErrors, 'All HTTP responses with status >= 500').toEqual([])
  }
})
