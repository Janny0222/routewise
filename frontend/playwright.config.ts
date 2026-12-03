import { defineConfig, devices } from '@playwright/test'

/**
 * End-to-end smoke tests against the real stack:
 *   docker compose up -d        (Postgres + API on :8000)
 *   npm run e2e                 (starts Vite on :5173 if it isn't running)
 *
 * E2E_BASE_URL / E2E_API_URL point the suite at another stack instead (e.g. the
 * production build behind `wrangler pages dev`); no Vite server is started then.
 */
const baseURL = process.env.E2E_BASE_URL ?? 'http://localhost:5173'

export default defineConfig({
  testDir: './e2e',
  globalSetup: './e2e/global-setup.ts',
  fullyParallel: false,
  workers: 1,
  retries: 0,
  timeout: 45_000,
  expect: { timeout: 10_000 },
  reporter: [['list']],
  use: {
    baseURL,
    trace: 'retain-on-failure',
    screenshot: 'only-on-failure',
  },
  projects: [{ name: 'chromium', use: { ...devices['Desktop Chrome'] } }],
  webServer: process.env.E2E_BASE_URL
    ? undefined
    : { command: 'npm run dev', url: baseURL, reuseExistingServer: true, timeout: 60_000 },
})
