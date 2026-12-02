import { expect, test, type APIRequestContext, type BrowserContext, type Page } from '@playwright/test'

const run = Date.now().toString(36)

async function csrf(context: BrowserContext) {
  return (await context.cookies()).find((c) => c.name === 'csrf_token')?.value ?? ''
}

async function api(page: Page, method: 'post' | 'patch' | 'get', path: string, body?: unknown) {
  const request: APIRequestContext = page.request
  const response = await request[method](`/api/v1${path}`, {
    data: body,
    headers: { 'X-CSRF-Token': await csrf(page.context()) },
  })
  expect(response.ok(), `${method} ${path}: ${await response.text()}`).toBe(true)
  return response.json()
}

async function register(page: Page, name: string, email: string) {
  await page.goto('/register')
  await page.getByLabel('Full name').fill(name)
  await page.getByLabel('Email').fill(email)
  await page.getByLabel('Password').fill(`e2e-local-only-${run}`)
  await page.getByRole('button', { name: 'Create account' }).click()
}

const STOPS: [string, number, number][] = [
  ['X-1', 14.585, 121.0567],
  ['X-2', 14.6531, 121.0336],
  ['X-3', 14.5509, 121.0509],
]

test('publish a plan; the driver runs it on a phone; the dispatcher sees the outcome', async ({ browser }) => {
  test.setTimeout(120_000)
  const errors: string[] = []

  // --- Dispatcher (desktop) sets up a workspace
  const ownerContext = await browser.newContext()
  const owner = await ownerContext.newPage()
  owner.on('console', (m) => m.type() === 'error' && !m.text().startsWith('Failed to load resource') && errors.push(m.text()))
  await register(owner, 'Dispatch Owner', `dispatch-${run}@example.com`)
  await owner.getByLabel('Workspace name').fill(`Dispatch Co ${run}`)
  await owner.getByRole('button', { name: 'Create workspace' }).click()
  await expect(owner).toHaveURL(/\/overview$/)
  const ws = owner.url().match(/\/w\/([^/]+)\//)?.[1] as string
  await api(owner, 'post', `/workspaces/${ws}/warehouses`, { name: 'Hub', address: 'Pasig', lat: 14.5794, lng: 121.0819 })
  await api(owner, 'patch', `/workspaces/${ws}/settings`, { solver_time_limit_s: 2 })
  for (const [ref, lat, lng] of STOPS) {
    await api(owner, 'post', `/workspaces/${ws}/deliveries`, { reference: `${ref}-${run}`, customer_name: `Customer ${ref}`, address: `${ref} street`, lat, lng, weight_kg: '10' })
  }
  await api(owner, 'post', `/workspaces/${ws}/vehicles`, { name: 'Van ONE', code: 'ONE', type: 'van', capacity_kg: '500', km_per_liter: '9' })
  const invite = await api(owner, 'post', `/workspaces/${ws}/invitations`, { email: `driver-${run}@example.com`, role: 'driver' })
  const token = (invite.accept_url as string).split('/').pop()

  // --- Driver (phone) joins
  const driverContext = await browser.newContext({ viewport: { width: 375, height: 812 }, isMobile: true, hasTouch: true })
  const driver = await driverContext.newPage()
  driver.on('console', (m) => m.type() === 'error' && !m.text().startsWith('Failed to load resource') && errors.push(m.text()))
  await register(driver, 'Ramon Driver', `driver-${run}@example.com`)
  await expect(driver).toHaveURL(/onboarding/)
  await api(driver, 'post', `/invitations/${token}/accept`)

  // --- Dispatcher links the account, optimizes and publishes
  const members = await api(owner, 'get', `/workspaces/${ws}/members`)
  const driverUser = members.find((m: { email: string }) => m.email === `driver-${run}@example.com`).user_id
  await api(owner, 'post', `/workspaces/${ws}/drivers`, { name: 'Ramon Driver', user_id: driverUser })
  await owner.goto(`/w/${ws}/planner`)
  await owner.getByRole('button', { name: 'Select all' }).click()
  await owner.getByRole('checkbox', { name: 'Van ONE' }).click()
  await owner.getByRole('button', { name: 'Optimize', exact: true }).click()
  const publishPanel = owner.getByRole('region', { name: 'Publish to drivers' })
  await expect(publishPanel).toBeVisible({ timeout: 60_000 })
  await publishPanel.getByLabel('Driver for Van ONE').selectOption({ label: 'Ramon Driver' })
  await publishPanel.getByRole('button', { name: 'Publish' }).click()
  const progress = owner.getByRole('region', { name: 'Route progress' })
  await expect(progress).toContainText('Published for')
  await expect(owner.getByRole('button', { name: 'Optimize', exact: true })).toBeDisabled()

  // --- Driver runs the route
  await driver.goto(`/w/${ws}`)
  await expect(driver).toHaveURL(/\/my-route$/)
  await expect(driver.getByRole('navigation', { name: 'Main (mobile)' }).getByRole('link')).toHaveText(['My route'])
  const card = driver.getByRole('region', { name: 'Van ONE route' })
  await card.getByRole('button', { name: 'Start route' }).click()
  const stops = card.getByRole('article')
  await expect(stops).toHaveCount(3)
  await expect(stops.first().getByRole('link', { name: 'Navigate' })).toHaveAttribute('href', /google\.com\/maps\/dir/)
  await stops.nth(0).getByRole('button', { name: 'Delivered' }).click()
  await expect(stops.nth(0)).toContainText('Marked delivered')
  await stops.nth(1).getByRole('button', { name: 'Delivered' }).click()
  await expect(stops.nth(1)).toContainText('Marked delivered')
  await stops.nth(2).getByRole('button', { name: 'Failed' }).click()
  const sheet = driver.getByRole('dialog', { name: 'Why couldn’t you deliver?' })
  await sheet.getByRole('radio', { name: 'Customer not available' }).check()
  await sheet.getByRole('button', { name: 'Mark failed' }).click()
  await expect(stops.nth(2)).toContainText('Marked failed')
  await expect(card).toContainText('Done')
  const overflow = await driver.evaluate(() => document.documentElement.scrollWidth - window.innerWidth)
  expect(overflow).toBeLessThanOrEqual(0)
  await driver.screenshot({ path: 'e2e/artifacts/driver.png', fullPage: true })

  // A driver can't reach another route.
  const stranger = await driver.request.get(`/api/v1/workspaces/${ws}/routes/00000000-0000-7000-8000-000000000000`)
  expect(stranger.status()).toBe(404)

  // --- Dispatcher sees the outcome
  await owner.reload()
  await expect(owner.getByRole('region', { name: 'Route progress' })).toContainText('Completed', { timeout: 20_000 })
  await expect(owner.getByRole('region', { name: 'Route progress' })).toContainText('3 of 3 stops')
  // Its stops leave the "plannable" list once delivered; the map still draws them, numbered.
  const map = owner.getByRole('application', { name: /Route planner map/ })
  await expect(map).toHaveAttribute('data-numbered-stops', '3')
  await expect(owner.getByText(/Selections changed since this result/)).toHaveCount(0)
  await owner.waitForTimeout(1500)
  await owner.screenshot({ path: 'e2e/artifacts/dispatch.png' })

  expect(errors).toEqual([])
  await driverContext.close()
  await ownerContext.close()
})
