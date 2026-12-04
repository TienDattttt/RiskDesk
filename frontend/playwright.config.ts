import { defineConfig, devices } from '@playwright/test'

export default defineConfig({
  testDir: './e2e',
  fullyParallel: false,
  forbidOnly: true,
  retries: 0,
  workers: 1,
  timeout: 60_000,
  expect: { timeout: 15_000 },
  outputDir: '../artifacts/phase0/playwright-results',
  reporter: [
    ['list'],
    ['json', { outputFile: '../artifacts/phase0/playwright-report.json' }],
    ['junit', { outputFile: '../artifacts/phase0/playwright-junit.xml' }],
  ],
  use: {
    baseURL: process.env.PLAYWRIGHT_BASE_URL || 'http://127.0.0.1:8080',
    ...devices['Desktop Chrome'],
    // Network traces can contain login credentials and bearer tokens.
    trace: 'off',
    screenshot: 'off',
    video: 'off',
  },
  projects: [{ name: 'chromium', use: { browserName: 'chromium' } }],
})
