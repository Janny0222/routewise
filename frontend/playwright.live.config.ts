import { defineConfig, devices } from '@playwright/test'

/**
 * Smoke test against the deployed app (no local servers, no API reachability check):
 *   SMOKE_BASE_URL=https://routewise-6ot.pages.dev npm run smoke:live
 * The free backend may be asleep and the demo company may be building, hence the
 * long timeout. Each run creates one demo sandbox (it expires on its own).
 */
const baseURL = process.env.SMOKE_BASE_URL
if (!baseURL) throw new Error('Set SMOKE_BASE_URL to the deployed frontend, e.g. https://routewise-6ot.pages.dev')

export default defineConfig({
  testDir: './e2e',
  workers: 1,
  retries: 0,
  timeout: 240_000,
  expect: { timeout: 15_000 },
  reporter: [['list']],
  use: { baseURL, trace: 'retain-on-failure', screenshot: 'only-on-failure' },
  projects: [{ name: 'chromium', use: { ...devices['Desktop Chrome'] } }],
})
