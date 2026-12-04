import { expect, test, type Page } from '@playwright/test'

/**
 * README screenshots from a fresh demo sandbox, light and dark:
 *   SCREENSHOTS=1 npx playwright test screenshots
 * Written to docs/screenshots/. Skipped in the normal suite.
 */
test.skip(process.env.SCREENSHOTS !== '1', 'Set SCREENSHOTS=1 to capture the README screenshots.')

const OUT = '../docs/screenshots'

async function shoot(page: Page, name: string) {
  for (const scheme of ['light', 'dark'] as const) {
    await page.emulateMedia({ colorScheme: scheme })
    // Let the theme and map tiles settle.
    await page.waitForTimeout(1500)
    await page.screenshot({ path: `${OUT}/${name}-${scheme}.png` })
  }
}

test('capture README screenshots', async ({ browser }) => {
  test.setTimeout(300_000)
  const context = await browser.newContext({ viewport: { width: 1440, height: 900 } })
  const page = await context.newPage()

  await page.goto('/demo')
  await expect(page).toHaveURL(/\/w\/[0-9a-f-]{36}\/overview$/, { timeout: 200_000 })
  const ws = page.url().match(/\/w\/([^/]+)\//)?.[1]
  await expect(page.getByText('Includes sample history')).toBeVisible()
  await shoot(page, 'overview')

  await page.goto(`/w/${ws}/planner`)
  await page.getByRole('button', { name: 'Select all' }).click()
  await page.getByRole('checkbox', { name: 'Van 2' }).click()
  await page.getByRole('checkbox', { name: 'Truck 1' }).click()
  await page.getByRole('checkbox', { name: /Allow leaving deliveries out/ }).click()
  await page.getByRole('button', { name: 'Optimize', exact: true }).click()
  const result = page.getByRole('region', { name: 'Optimization result' })
  await expect(result).toBeVisible({ timeout: 90_000 })
  await result.scrollIntoViewIfNeeded()
  await shoot(page, 'planner')

  await page.goto(`/w/${ws}/reports`)
  await expect(page.getByRole('region', { name: 'Deliveries' }).getByText('Includes sample history')).toBeVisible()
  await shoot(page, 'reports')

  // The driver's phone, in the same sandbox (the session cookies carry over).
  await page.getByRole('region', { name: 'Demo', exact: true }).getByRole('button', { name: 'Switch to driver' }).click()
  await expect(page.getByText('Morning run')).toBeVisible()
  const cookies = await context.cookies()
  const phone = await browser.newContext({ viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true })
  await phone.addCookies(cookies)
  const phonePage = await phone.newPage()
  await phonePage.goto(`/w/${ws}/my-route`)
  await expect(phonePage.getByText('Morning run')).toBeVisible()
  await shoot(phonePage, 'driver-phone')

  await phone.close()
  await context.close()
})
