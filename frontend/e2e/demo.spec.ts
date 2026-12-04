import { expect, test } from '@playwright/test'

/**
 * The recruiter path: one click from a portfolio link into a private MetroSwift sandbox,
 * then the real optimizer, the sample-labelled reports and the driver's side.
 *
 * Also the live smoke test (`npm run smoke:live`), so it relies only on what a visitor
 * sees: the backend may be asleep, and the demo company may still be building.
 */
test('one-click demo: plan, reports and the driver view', async ({ page }) => {
  test.setTimeout(240_000)
  const consoleErrors: string[] = []
  page.on('console', (msg) => {
    if (msg.type() === 'error' && !msg.text().startsWith('Failed to load resource')) consoleErrors.push(msg.text())
  })

  await page.goto('/demo')
  // Through waking the server and DEMO_PREPARING while the template builds.
  await expect(page).toHaveURL(/\/w\/[0-9a-f-]{36}\/overview$/, { timeout: 200_000 })
  const ws = page.url().match(/\/w\/([^/]+)\//)?.[1]
  const banner = page.getByRole('region', { name: 'Demo', exact: true })
  await expect(banner).toContainText('Demo workspace: MetroSwift is a sample company. Resets')
  await expect(page.getByText('Includes sample history')).toBeVisible()

  // Today's backlog through the real solver.
  await page.goto(`/w/${ws}/planner`)
  await expect(page.getByRole('group', { name: 'Deliveries to route' }).getByRole('checkbox')).not.toHaveCount(0)
  await page.getByRole('button', { name: 'Select all' }).click()
  await page.getByRole('checkbox', { name: 'Van 2' }).click()
  await page.getByRole('checkbox', { name: 'Truck 1' }).click()
  await page.getByRole('checkbox', { name: /Allow leaving deliveries out/ }).click()
  await page.getByRole('button', { name: 'Optimize', exact: true }).click()
  const result = page.getByRole('region', { name: 'Optimization result' })
  await expect(result).toBeVisible({ timeout: 90_000 })
  await expect(result).toContainText(/Road data © openrouteservice|Straight-line estimate, not road data/)

  await page.goto(`/w/${ws}/reports`)
  await expect(page.getByRole('region', { name: 'Deliveries' }).getByText('Includes sample history')).toBeVisible()

  // The driver's side: the morning run already under way.
  await banner.getByRole('button', { name: 'Switch to driver' }).click()
  await expect(page).toHaveURL(new RegExp(`/w/${ws}/my-route$`))
  await expect(page.getByText('Morning run')).toBeVisible()
  await expect(page.getByText('Sample history')).toBeVisible()
  await expect(page.getByText('2 of 6 done')).toBeVisible()

  await page.getByRole('button', { name: 'Switch back' }).click()
  await expect(page).toHaveURL(new RegExp(`/w/${ws}/overview$`))
  await expect(banner.getByRole('button', { name: 'Switch to driver' })).toBeVisible()
  expect(consoleErrors).toEqual([])
})
