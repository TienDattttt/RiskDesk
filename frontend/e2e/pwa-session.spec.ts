import { expect, test } from '@playwright/test'

// Browser lifecycle contracts; HTTP is intercepted here. Physical iOS and live
// backend acceptance remain separate release gates.
// Service workers can bypass Playwright's HTTP interception in WebKit. These
// tests exercise session storage, while worker/cache behavior has its own suite.
test.use({ serviceWorkers: 'block' })
for (const outcome of ['reopen', 'logout', 'revoked', 'expired'] as const) {
  test(`installed app session after closing its window: ${outcome}`, async ({ context, page }) => {
    const user = { id: 60, email: 'pwa-session@example.test', full_name: 'PWA session fixture', role: 'analyst', is_active: true }
    let revoked = false
    let releaseLogout = () => {}
    const logoutResponse = new Promise<void>(resolve => { releaseLogout = resolve })
    await context.addInitScript(() => Object.defineProperty(navigator, 'standalone', { value: true }))
    await context.route('**/api/v1/**', async route => {
      const path = new URL(route.request().url()).pathname
      if (path.endsWith('/auth/login')) return route.fulfill({ json: { access_token: 'synthetic-pwa-token', expires_in: 300, token_type: 'bearer', user_info: user } })
      if (path.endsWith('/auth/me')) return route.fulfill(revoked ? { status: 401, json: { detail: 'Invalid token' } } : { json: user })
      if (path.endsWith('/auth/logout')) {
        // Keep the response pending until the old window is gone. A logout
        // must not depend on its async finally handler getting time to run.
        await logoutResponse
        return route.fulfill({ status: 204 }).catch(() => { /* Window already closed. */ })
      }
      if (path.endsWith('/watchlists')) return route.fulfill({ json: [{ id: 1, name: 'Saved fixture watchlist', item_count: 1 }] })
      if (path.endsWith('/assigned')) return route.fulfill({ json: [] })
      return route.fulfill({ json: { items: [], total: 0 } })
    })
    await page.goto('/#/login?next=%2Fwatchlists')
    await page.getByLabel('Email', { exact: true }).fill(user.email)
    await page.getByLabel('Mật khẩu', { exact: true }).fill('SyntheticPassword1!')
    await page.getByRole('button', { name: 'Đăng nhập', exact: true }).click()
    await expect(page.getByRole('link', { name: 'Saved fixture watchlist', exact: true })).toBeVisible()
    const expiry = await page.evaluate(() => JSON.parse(localStorage.getItem('riskdesk-pwa-session')!).expiresAt)
    if (outcome === 'logout') await page.getByRole('button', { name: 'Đăng xuất', exact: true }).click()
    if (outcome === 'revoked') revoked = true
    if (outcome === 'expired') await page.evaluate(() => {
      const saved = JSON.parse(localStorage.getItem('riskdesk-pwa-session')!)
      localStorage.setItem('riskdesk-pwa-session', JSON.stringify({ ...saved, expiresAt: Date.now() - 1 }))
    })
    await page.close()
    releaseLogout()
    const reopened = await context.newPage()
    await reopened.goto('/#/watchlists')
    if (outcome === 'reopen') {
      await expect(reopened.getByRole('link', { name: 'Saved fixture watchlist', exact: true })).toBeVisible()
      expect(await reopened.evaluate(() => JSON.parse(localStorage.getItem('riskdesk-pwa-session')!).expiresAt)).toBe(expiry)
    } else {
      await expect(reopened.getByRole('button', { name: 'Tài khoản và đổi mật khẩu', exact: true })).toHaveCount(0)
      await expect.poll(() => reopened.evaluate(() => localStorage.getItem('riskdesk-pwa-session'))).toBeNull()
    }
  })
}
