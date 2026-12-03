import { expect, test, type Page } from '@playwright/test'

const run = Date.now().toString(36)

async function api(page: Page, method: 'post' | 'patch' | 'get', path: string, body?: unknown) {
  const csrf = (await page.context().cookies()).find((c) => c.name === 'csrf_token')?.value ?? ''
  const response = await page.request[method](`/api/v1${path}`, { data: body, headers: { 'X-CSRF-Token': csrf } })
  expect(response.ok(), `${method} ${path}: ${await response.text()}`).toBe(true)
  return response.json()
}

async function register(page: Page, email: string) {
  await page.goto('/register')
  await page.getByLabel('Full name').fill('Insight Tester')
  await page.getByLabel('Email').fill(email)
  await page.getByLabel('Password').fill(`e2e-local-only-${run}`)
  await page.getByRole('button', { name: 'Create account' }).click()
}

const STOPS: [string, number, number][] = [
  ['IN-1', 14.585, 121.0567],
  ['IN-2', 14.6531, 121.0336],
]

test('insights: notifications reach driver and dispatcher; reports and usage show real records', async ({ browser }) => {
  test.setTimeout(150_000)
  const errors: string[] = []
  const ownerContext = await browser.newContext()
  const owner = await ownerContext.newPage()
  owner.on('console', (m) => m.type() === 'error' && !m.text().startsWith('Failed to load resource') && errors.push(m.text()))
  await register(owner, `insights-${run}@example.com`)
  await owner.getByLabel('Workspace name').fill(`Insights Co ${run}`)
  await owner.getByRole('button', { name: 'Create workspace' }).click()
  await expect(owner).toHaveURL(/\/overview$/)
  const ws = owner.url().match(/\/w\/([^/]+)\//)?.[1] as string
  await api(owner, 'post', `/workspaces/${ws}/warehouses`, { name: 'Hub', address: 'Pasig', lat: 14.5794, lng: 121.0819 })
  await api(owner, 'patch', `/workspaces/${ws}/settings`, { solver_time_limit_s: 2 })
  for (const [ref, lat, lng] of STOPS) {
    await api(owner, 'post', `/workspaces/${ws}/deliveries`, {
      reference: `${ref}-${run}`, customer_name: `Customer ${ref}`, address: `${ref} street`, lat, lng, weight_kg: '10',
    })
  }
  await api(owner, 'post', `/workspaces/${ws}/vehicles`, { name: 'Van ONE', code: 'ONE', type: 'van', capacity_kg: '500', km_per_liter: '9' })

  // A linked driver account.
  const invite = await api(owner, 'post', `/workspaces/${ws}/invitations`, { email: `idriver-${run}@example.com`, role: 'driver' })
  const driverContext = await browser.newContext({ viewport: { width: 375, height: 812 }, isMobile: true, hasTouch: true })
  const driver = await driverContext.newPage()
  driver.on('console', (m) => m.type() === 'error' && !m.text().startsWith('Failed to load resource') && errors.push(m.text()))
  await register(driver, `idriver-${run}@example.com`)
  await expect(driver).toHaveURL(/onboarding/)
  await api(driver, 'post', `/invitations/${(invite.accept_url as string).split('/').pop()}/accept`)
  const members = await api(owner, 'get', `/workspaces/${ws}/members`)
  const userId = members.find((m: { email: string }) => m.email === `idriver-${run}@example.com`).user_id
  await api(owner, 'post', `/workspaces/${ws}/drivers`, { name: 'Ina Driver', user_id: userId })

  // Optimize and publish.
  await owner.goto(`/w/${ws}/planner`)
  await owner.getByRole('button', { name: 'Select all' }).click()
  await owner.getByRole('checkbox', { name: 'Van ONE' }).click()
  await owner.getByRole('button', { name: 'Optimize', exact: true }).click()
  await expect(owner.getByRole('region', { name: 'Optimization result' })).toBeVisible({ timeout: 60_000 })
  const publishPanel = owner.getByRole('region', { name: 'Publish to drivers' })
  await publishPanel.getByLabel('Driver for Van ONE').selectOption({ label: 'Ina Driver' })
  await publishPanel.getByRole('button', { name: 'Publish' }).click()
  await expect(owner.getByRole('region', { name: 'Route progress' })).toContainText('Published for')

  // The driver is told about the new route.
  await driver.goto(`/w/${ws}/my-route`)
  const driverBell = driver.getByRole('button', { name: 'Notifications, 1 unread' })
  await expect(driverBell).toBeVisible()
  await driverBell.click()
  await expect(driver.getByRole('menuitem', { name: /New route: Van ONE/ })).toBeVisible()
  await driver.screenshot({ path: 'e2e/artifacts/driver-notifications.png' })
  await driver.getByRole('menuitem', { name: /New route: Van ONE/ }).click()
  await expect(driver.getByRole('button', { name: 'Notifications, 0 unread' })).toBeVisible()

  // The driver delivers one stop and fails the other.
  const card = driver.getByRole('region', { name: 'Van ONE route' })
  await card.getByRole('button', { name: 'Start route' }).click()
  const stops = card.getByRole('article')
  await expect(stops).toHaveCount(2)
  await stops.nth(0).getByRole('button', { name: 'Delivered' }).click()
  await expect(stops.nth(0)).toContainText('Marked delivered')
  await stops.nth(1).getByRole('button', { name: 'Failed' }).click()
  const sheet = driver.getByRole('dialog', { name: 'Why couldn’t you deliver?' })
  await sheet.getByRole('radio', { name: 'Customer not available' }).check()
  await sheet.getByRole('button', { name: 'Mark failed' }).click()
  await expect(stops.nth(1)).toContainText('Marked failed')

  // The dispatcher who published hears about it.
  await owner.goto(`/w/${ws}/overview`)
  const ownerBell = owner.getByRole('button', { name: /^Notifications, [1-9]\d* unread$/ })
  await ownerBell.click()
  await expect(owner.getByRole('menuitem', { name: /Delivery failed: IN-\d/ })).toBeVisible()
  await expect(owner.getByRole('menuitem', { name: /Route completed: Van ONE/ })).toContainText('1 delivered, 1 failed')
  await expect(owner.getByRole('menuitem', { name: /Optimization finished/ })).toBeVisible()
  await owner.screenshot({ path: 'e2e/artifacts/owner-notifications.png' })
  await owner.keyboard.press('Escape')

  // The Overview strip and the Reports page count the recorded outcomes.
  const week = owner.getByRole('region', { name: 'Last 7 days' })
  await expect(week).toContainText('Delivered')
  await owner.goto(`/w/${ws}/reports`)
  const deliveries = owner.getByRole('region', { name: 'Deliveries' })
  const kpis = deliveries.getByRole('list', { name: 'Delivery figures' })
  await expect(kpis.getByRole('listitem').filter({ hasText: 'Delivered' })).toContainText('1')
  await expect(kpis.getByRole('listitem').filter({ hasText: 'Failed' })).toContainText('1')
  await expect(kpis.getByRole('listitem').filter({ hasText: 'Completion rate' })).toContainText('50%')
  await expect(deliveries.getByRole('table', { name: 'Failure reasons' })).toContainText('Customer not available')
  await expect(owner.getByRole('region', { name: 'Fleet' }).getByRole('table', { name: 'Planned use per vehicle' })).toContainText('Van ONE')
  await expect(owner.getByRole('region', { name: 'Optimization' })).toContainText(/baseline/)
  await expect(deliveries.locator('.recharts-surface')).toBeVisible()
  await owner.screenshot({ path: 'e2e/artifacts/reports.png', fullPage: true })

  // Usage: today's budgets.
  await owner.goto(`/w/${ws}/settings/usage`)
  await expect(owner.getByRole('list', { name: 'Today’s provider budgets' })).toContainText(/\d+ of \d+ today/)
  await owner.screenshot({ path: 'e2e/artifacts/usage.png', fullPage: true })

  expect(errors).toEqual([])
  await driverContext.close()
  await ownerContext.close()
})
