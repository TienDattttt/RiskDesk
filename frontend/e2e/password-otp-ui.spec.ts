import { expect, test } from '@playwright/test'

// These UI contracts intercept HTTP. WebKit workers can bypass interception;
// real OTP delivery and worker behavior are covered by separate live tests.
test.use({ serviceWorkers: 'block' })

// UI contract tests with intercepted HTTP responses. Real OTP delivery/session
// invalidation are covered separately against the running authentication service.
for (const width of [320, 390, 768, 1440]) {
  test(`forgot password keyboard, autofill and scoped layout at ${width}px`, async ({ page }) => {
    const browserErrors: string[] = []
    page.on('pageerror', error => browserErrors.push(error.message))
    await page.setViewportSize({ width, height: 844 })
    const calls: { path: string; body: Record<string, unknown> }[] = []
    let verificationAttempts = 0
    await page.route('**/api/v1/**', async route => {
      const path = new URL(route.request().url()).pathname
      if (route.request().method() === 'POST') calls.push({ path, body: route.request().postDataJSON() })
      if (path.endsWith('/forgot-password')) return route.fulfill({ json: { message: 'Đã gửi yêu cầu.', challenge_id: 'challenge-test', expires_in: 300, resend_after: 60 } })
      if (path.endsWith('/password-reset/verify-otp')) {
        verificationAttempts++
        return verificationAttempts === 1
          ? route.fulfill({ status: 400, json: { detail: 'internal technical diagnostic' } })
          : route.fulfill({ json: { verification_token: 'grant-test', expires_in: 300 } })
      }
      if (path.endsWith('/reset-password')) return route.fulfill({ status: 204 })
      if (path.endsWith('/auth/register')) return route.fulfill({ json: { enabled: false } })
      return route.fulfill({ json: {} })
    })
    await page.goto('/#/forgot-password')
    await page.getByRole('textbox', { name: 'Email tài khoản' }).fill('member@example.test')
    await page.getByRole('button', { name: 'Gửi mã xác nhận', exact: true }).click()
    await expect(page.getByRole('heading', { name: 'Xác thực email', exact: true })).toBeVisible()
    await expect(page.getByText(/Bước [123]\/3/)).toHaveCount(0)
    const first = page.getByRole('textbox', { name: 'Chữ số 1 của mã xác nhận', exact: true })
    await expect(first).toBeFocused()
    await expect(first).toHaveAttribute('inputmode', 'numeric')
    await expect(first).toHaveAttribute('autocomplete', 'one-time-code')
    await expect(page.getByRole('button', { name: /Gửi lại mã sau/ })).toBeDisabled()
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true)
    if ([390, 1440].includes(width)) await page.screenshot({ path: `../artifacts/phase0/otp-ui-${width}.png`, fullPage: true })
    for (let index = 1; index <= 3; index++) {
      await page.keyboard.type(String(index))
      await expect(page.getByRole('textbox', { name: `Chữ số ${index + 1} của mã xác nhận`, exact: true })).toBeFocused()
    }
    await page.keyboard.press('Backspace')
    await expect(page.getByRole('textbox', { name: 'Chữ số 3 của mã xác nhận', exact: true })).toBeFocused()
    await first.fill('012345') // Browser autofill supplies the full code in one input.
    await expect(page.getByRole('textbox', { name: 'Chữ số 6 của mã xác nhận', exact: true })).toHaveValue('5')
    await page.getByRole('button', { name: 'Xác nhận mã', exact: true }).click()
    await expect(page.getByText('Mã xác nhận không đúng hoặc đã hết hạn.', { exact: false })).toBeVisible()
    await expect(page.getByText('internal technical diagnostic')).toHaveCount(0)
    await first.evaluate(element => {
      const clipboard = new DataTransfer()
      clipboard.setData('text/plain', '654321')
      element.dispatchEvent(new ClipboardEvent('paste', { clipboardData: clipboard, bubbles: true, cancelable: true }))
    })
    await expect(first).toHaveValue('6')
    await page.getByRole('button', { name: 'Xác nhận mã', exact: true }).click()
    await page.getByLabel('Mật khẩu mới', { exact: true }).fill('ChangedPassword2!')
    await expect(page.getByRole('heading', { name: 'Tạo mật khẩu mới', exact: true })).toBeVisible()
    await page.getByLabel('Xác nhận mật khẩu mới', { exact: true }).fill('ChangedPassword2!')
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true)
    const stored = await page.evaluate(() => JSON.stringify({ local: { ...localStorage }, session: { ...sessionStorage } }))
    expect(stored).not.toMatch(/ChangedPassword|grant-test|challenge-test|654321/)
    await page.getByRole('button', { name: 'Đặt lại mật khẩu', exact: true }).click()
    await expect(page.getByRole('heading', { name: 'Đăng nhập', exact: true })).toBeVisible()
    expect(calls.map(call => call.path)).toEqual(['/api/v1/auth/forgot-password', '/api/v1/auth/password-reset/verify-otp', '/api/v1/auth/password-reset/verify-otp', '/api/v1/auth/reset-password'])
    expect(calls[2].body).toEqual({ challenge_id: 'challenge-test', otp: '654321' })
    expect(calls[3].body).toEqual({ verification_token: 'grant-test', new_password: 'ChangedPassword2!' })
    expect(browserErrors).toEqual([])
  })
}

test('expired code can be resent and old links lead to email confirmation', async ({ page }) => {
  await page.route('**/api/v1/**', route => route.fulfill({ json: route.request().url().endsWith('/forgot-password')
    ? { message: 'Đã gửi yêu cầu.', challenge_id: 'expiry-test', expires_in: 300, resend_after: 60 }
    : { enabled: false } }))
  await page.clock.install()
  await page.goto('/#/reset-password?token=obsolete')
  await expect(page.getByText('Liên kết đặt lại mật khẩu trước đây', { exact: false })).toBeVisible()
  await page.getByRole('textbox', { name: 'Email tài khoản' }).fill('member@example.test')
  await page.getByRole('button', { name: 'Gửi mã xác nhận', exact: true }).click()
  await expect(page.getByRole('group', { name: 'Mã xác nhận gồm 6 chữ số' })).toBeVisible()
  await page.clock.fastForward(301000)
  await expect(page.getByText('Mã đã hết hạn. Hãy gửi mã mới.')).toBeVisible()
  await expect(page.getByRole('button', { name: 'Xác nhận mã', exact: true })).toBeDisabled()
  await page.getByRole('button', { name: 'Gửi lại mã', exact: true }).click()
  await expect(page.getByRole('button', { name: /Gửi lại mã sau/ })).toBeDisabled()
  await expect(page.getByRole('textbox', { name: 'Chữ số 1 của mã xác nhận', exact: true })).toBeEnabled()
})

test('authenticated password change verifies the current password and clears the session after saving', async ({ page }) => {
  const user = { id: 1, email: 'member@example.test', full_name: 'Thành viên', role: 'viewer', is_active: true }
  await page.addInitScript(user => sessionStorage.setItem('riskdesk-session', JSON.stringify({ token: 'session-test', expiresAt: Date.now() + 3600000, user })), user)
  const calls: { path: string; body: unknown; authorization: string | undefined }[] = []
  await page.route('**/api/v1/**', async route => {
    const path = new URL(route.request().url()).pathname
    if (path.includes('/auth/change-password') || path.endsWith('/logout')) {
      calls.push({ path, body: route.request().postDataJSON(), authorization: route.request().headers().authorization })
      if (path.endsWith('/request-otp')) return route.fulfill({ json: { message: 'Đã gửi mã.', challenge_id: 'change-test', expires_in: 300, resend_after: 60 } })
      if (path.endsWith('/verify-otp')) return route.fulfill({ json: { verification_token: 'change-grant', expires_in: 300 } })
      return route.fulfill({ status: 204 })
    }
    if (path.endsWith('/auth/me')) return route.fulfill({ json: user })
    if (path.endsWith('/watchlists')) return route.fulfill({ json: [] })
    return route.fulfill({ json: { items: [], total: 0 } })
  })
  await page.goto('/#/watchlists')
  await page.getByRole('button', { name: 'Tài khoản và đổi mật khẩu', exact: true }).click()
  await page.getByRole('group', { name: 'Thiết lập tài khoản' }).getByRole('button', { name: 'Đổi mật khẩu', exact: true }).click()
  await page.getByLabel('Mật khẩu hiện tại', { exact: true }).fill('CurrentPassword1!')
  await page.getByRole('button', { name: 'Gửi mã xác nhận', exact: true }).click()
  await page.getByRole('textbox', { name: 'Chữ số 1 của mã xác nhận', exact: true }).fill('123456')
  await page.getByRole('button', { name: 'Xác nhận mã', exact: true }).click()
  await page.getByLabel('Mật khẩu mới', { exact: true }).fill('ChangedPassword2!')
  await page.getByLabel('Xác nhận mật khẩu mới', { exact: true }).fill('ChangedPassword2!')
  await page.locator('form').getByRole('button', { name: 'Đổi mật khẩu', exact: true }).click()
  await expect(page.getByRole('button', { name: 'Tài khoản và đổi mật khẩu', exact: true })).toHaveCount(0)
  await expect.poll(() => page.evaluate(() => sessionStorage.getItem('riskdesk-session'))).toBeNull()
  expect(calls.slice(0, 3)).toEqual([
    { path: '/api/v1/auth/change-password/request-otp', body: { current_password: 'CurrentPassword1!' }, authorization: 'Bearer session-test' },
    { path: '/api/v1/auth/change-password/verify-otp', body: { challenge_id: 'change-test', otp: '123456' }, authorization: 'Bearer session-test' },
    { path: '/api/v1/auth/change-password', body: { verification_token: 'change-grant', new_password: 'ChangedPassword2!' }, authorization: 'Bearer session-test' },
  ])
})
