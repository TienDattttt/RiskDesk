import { expect, type Page } from '@playwright/test'

export function isPreviewToolbarCspMessage(message: string): boolean {
  return process.env.PLAYWRIGHT_BASE_URL === 'https://riskdesk-6fcpagwz7-pth-aimy04s-projects.vercel.app'
    && message.includes("Loading the script 'https://vercel.live/_next-live/feedback/feedback.js'")
    && message.includes('violates the following Content Security Policy directive')
}

// Protected routes now show a guest gate. Open the real account form explicitly
// and preserve the destination that the scenario is exercising.
export async function openSignIn(page: Page) {
  const route = new URL(page.url()).hash.slice(1) || '/'
  if (!route.startsWith('/login')) {
    const next = /^\/(activate|reset-password|forgot-password|register)(?:\?|$)/.test(route) ? '/' : route
    await page.goto('/#/login?next=' + encodeURIComponent(next))
  }
  await expect(page.getByRole('heading', { name: 'Đăng nhập RiskDesk', exact: true })).toBeVisible()
}
