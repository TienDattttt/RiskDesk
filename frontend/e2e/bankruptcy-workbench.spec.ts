import { openSignIn, isPreviewToolbarCspMessage } from './auth-navigation'
import { expect, test, type Page } from '@playwright/test'
import type { Schema, Session } from '../src/lib/api'

const auth = '/api/v1/auth'
let acceptedSession: Session | null = null

async function signIn(page: Page, email: string, password: string) {
  const startedAt = Date.now()
  await openSignIn(page)
  await page.getByLabel('Email', { exact: true }).fill(email)
  await page.getByLabel('Mật khẩu', { exact: true }).fill(password)
  const [response] = await Promise.all([
    page.waitForResponse(result => new URL(result.url()).pathname === `${auth}/login`),
    page.getByRole('button', { name: 'Đăng nhập', exact: true }).click(),
  ])
  expect(response.status()).toBe(200)
  const result = await response.json() as Schema<'TokenResponse'>
  acceptedSession = { token: result.access_token, user: result.user_info, expiresAt: startedAt + result.expires_in * 1000 }
  return result
}

function buildSampleBatchCsv() {
  const header = ['display_name', 'report_year', ...Array.from({ length: 18 }, (_, i) => `X${i + 1}`)].join(';')
  const baseValues = [
    '511,267', '833,107', '18,373', '89,031', '336,018', '35,163',
    '128,348', '372,7519', '1024,333', '740,998', '180,447', '70,658',
    '191,226', '163,816', '201,026', '1024,333', '401,483', '935,302',
  ]
  const negValues = [...baseValues]
  negValues[9] = '-500' // X10 negative -> rejected per row
  return [
    header,
    ['Batch US Valid 1', '1999', ...baseValues].join(';'),
    ['Batch US Neg X10', '1999', ...negValues].join(';'),
    ['Batch US Valid 2', '2004', ...baseValues].join(';'),
  ].join('\r\n')
}

test('US bankruptcy workbench enforces US bounds, runs single & CSV batch with Altman Z 1968, and exports PDF', async ({ page }) => {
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
    await page.goto('/#/bankruptcy')
    await signIn(page, email, password)
    await expect(page.getByRole('heading', { name: 'Dự báo rủi ro phá sản (Hoa Kỳ)' })).toBeVisible()

    // Sidebar separates VN vs US workbenches cleanly.
    await expect(page.getByText('Kiệt quệ tài chính (VN)', { exact: true })).toBeVisible()
    await expect(page.getByText('Dự báo phá sản (US)', { exact: true })).toBeVisible()

    // Market locked to US GAAP with redirect link to #/scoring; no Vietnam experimental option.
    await expect(page.getByText(/Việt Nam · thử nghiệm/)).toHaveCount(0)
    await expect(page.locator('.page-heading')).toContainText('US GAAP')
    await expect(page.locator('.bk-research-banner')).toContainText('chưa hiệu chuẩn xác suất phá sản')
    await expect(page.locator('.bk-research-banner a[href="#/scoring"]')).toBeVisible()

    // Honest evaluation disclosure shows unseen_companies side by side with full test.
    await expect(page.getByRole('heading', { name: /toàn bộ mẫu và doanh nghiệp chưa xuất hiện khi huấn luyện/ })).toBeVisible()

    // 1. Negative X10 is blocked by client validation before submitting.
    await page.getByRole('button', { name: 'Điền mẫu', exact: true }).click()
    await page.locator('#bk-X10').fill('-500')
    await page.getByRole('button', { name: /Phân tích rủi ro/ }).click()
    await expect(page.locator('#bk-help-X10')).toContainText(/X10|âm/i)

    // 2. Valid single prediction computes ML score (0-1 scale), Altman Z (1968), and exports PDF.
    await page.getByRole('button', { name: 'Điền mẫu', exact: true }).click()
    await page.getByLabel(/Tên hồ sơ/).fill('E2E Playwright US Co')
    const [predictResp] = await Promise.all([
      page.waitForResponse(res => res.request().method() === 'POST' && new URL(res.url()).pathname === '/api/v1/bankruptcy/predict'),
      page.getByRole('button', { name: /Phân tích rủi ro/ }).click(),
    ])
    expect(predictResp.status()).toBe(200)
    const formattedScore = (await page.locator('.bk-score-chart .score-gauge-head > strong').innerText()).replace(/\s*\/\s*1$/, '').trim()
    expect(formattedScore).not.toContain('%')
    await expect(page.locator('.bk-altman-box')).toContainText('Altman Z (1968)')

    const [pdfResp] = await Promise.all([
      page.waitForResponse(res => res.request().method() === 'POST' && /^\/api\/v1\/reports\/bankruptcy\/\d+$/.test(new URL(res.url()).pathname)),
      page.getByRole('button', { name: 'Xuất báo cáo PDF', exact: true }).click(),
    ])
    expect(pdfResp.status()).toBe(201)
    await expect(page.getByText('Đã tải báo cáo PDF phá sản US.')).toBeVisible()

    // 3. CSV batch (2 valid + 1 invalid row preview & submission).
    await page.getByRole('tab', { name: /Nhập CSV/ }).click()
    await page.locator('input[type="file"][aria-label="Tệp CSV hồ sơ phá sản Hoa Kỳ"]').setInputFiles({
      name: 'us-batch.csv',
      mimeType: 'text/csv',
      buffer: Buffer.from(buildSampleBatchCsv(), 'utf8'),
    })
    await expect(page.getByText('Đã đọc 3 hồ sơ từ CSV')).toBeVisible()
    await expect(page.getByText('Tổng tài sản không được âm.')).toBeVisible()
    const [batchResp] = await Promise.all([
      page.waitForResponse(res => res.request().method() === 'POST' && new URL(res.url()).pathname === '/api/v1/bankruptcy/predict/batch'),
      page.getByRole('button', { name: /Chạy chấm điểm lô/ }).click(),
    ])
    expect(batchResp.status()).toBe(200)
    await expect(page.getByRole('heading', { name: '2/3 hồ sơ thành công · 1 lỗi' })).toBeVisible()

    // 4. History tab shows persisted assessments.
    await page.getByRole('tab', { name: /Lịch sử phân tích/ }).click()
    await expect(page.getByText('E2E Playwright US Co').first()).toBeVisible()
    await expect(page.getByText('Batch US Valid 1').first()).toBeVisible()

    // 5. Reports page lists Phá sản US report and downloads cleanly.
    await page.goto('/#/reports')
    const reportRow = page.getByRole('row').filter({ has: page.getByText('Phá sản US', { exact: true }) }).filter({ hasText: 'E2E Playwright US Co' }).first()
    await expect(reportRow).toBeVisible()
    const [dlResp] = await Promise.all([
      page.waitForResponse(res => /^\/api\/v1\/reports\/\d+\/download$/.test(new URL(res.url()).pathname)),
      reportRow.getByRole('button', { name: 'Tải tệp', exact: true }).click(),
    ])
    expect(dlResp.status()).toBe(200)
    await page.waitForLoadState('networkidle')
  } finally {
    expect.soft(browserErrors, 'All console errors and uncaught page errors').toEqual([])
    expect.soft(serverErrors, 'All HTTP responses with status >= 500').toEqual([])
  }
})

test('US mobile workspace keeps all fields, reveals invalid groups and supports contextual help by keyboard', async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 })
  // This case tests layout, not another login. Reuse the preceding real login
  // in memory, honoring its original expiry and the unchanged server budgets.
  if (acceptedSession && acceptedSession.expiresAt > Date.now()) {
    await page.addInitScript(session => sessionStorage.setItem('riskdesk-session', JSON.stringify(session)), acceptedSession)
    const verified = page.waitForResponse(response => new URL(response.url()).pathname === '/api/v1/auth/me')
    await page.goto('/#/bankruptcy')
    expect((await verified).status()).toBe(200)
  } else {
    await page.goto('/#/bankruptcy')
    await signIn(page, process.env.PLAYWRIGHT_EMAIL!, process.env.PLAYWRIGHT_PASSWORD!)
  }
  await expect(page.locator('.bk-field-group')).toHaveCount(5)
  await expect(page.locator('.bk-field-group[open]')).toHaveCount(1)
  await expect(page.locator('input[id^="bk-X"]')).toHaveCount(18)
  const tabs = await page.getByRole('tab').all()
  const bounds = await Promise.all(tabs.map(tab => tab.boundingBox()))
  expect(new Set(bounds.map(box => Math.round(box!.y))).size).toBe(1)
  await page.getByRole('button', { name: /Phân tích rủi ro/ }).click()
  await expect(page.locator('.bk-field-group[open]')).toHaveCount(5)
  await expect(page.locator('#bk-X1')).toBeFocused()
  await expect(page.locator('#bk-X1')).toHaveAttribute('inputmode', 'decimal')
  const help = page.locator('.bk-field-help > summary').first()
  await help.focus()
  await page.keyboard.press('Enter')
  const description = page.locator('.bk-field-help[open] > p').first()
  await expect(description).toBeVisible()
  const box = await description.boundingBox()
  expect(box!.x).toBeGreaterThanOrEqual(0)
  expect(box!.x + box!.width).toBeLessThanOrEqual(390)
  await page.keyboard.press('Escape')
  await expect(page.locator('.bk-field-help[open]')).toHaveCount(0)
  for (const width of [320, 390]) {
    await page.setViewportSize({ width, height: 420 })
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true)
    expect(await page.locator('#bk-X1').evaluate(element => parseFloat(getComputedStyle(element).fontSize))).toBeGreaterThanOrEqual(16)
  }
})
