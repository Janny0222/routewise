import { expect, test, type Page } from '@playwright/test'

const run = Date.now().toString(36)

async function apiPost(page: Page, path: string, body: unknown) {
  const cookies = await page.context().cookies()
  const csrf = cookies.find((c) => c.name === 'csrf_token')?.value ?? ''
  const response = await page.request.post(`/api/v1${path}`, { data: body, headers: { 'X-CSRF-Token': csrf } })
  expect(response.ok(), await response.text()).toBe(true)
  return response.json()
}

const STOPS: [string, number, number][] = [
  ['O-1', 14.585, 121.0567],
  ['O-2', 14.6531, 121.0336],
  ['O-3', 14.5509, 121.0509],
  ['O-4', 14.6091, 121.0223],
  ['O-5', 14.5547, 121.0244],
  ['O-6', 14.676, 121.0437],
]

async function seed(page: Page, who: string) {
  await page.goto('/register')
  await page.getByLabel('Full name').fill('Optimize Tester')
  await page.getByLabel('Email').fill(`${who}-${run}@example.com`)
  await page.getByLabel('Password').fill(`e2e-local-only-${run}`)
  await page.getByRole('button', { name: 'Create account' }).click()
  await page.getByLabel('Workspace name').fill(`${who} Co ${run}`)
  await page.getByRole('button', { name: 'Create workspace' }).click()
  await expect(page).toHaveURL(/\/overview$/)
  const ws = page.url().match(/\/w\/([^/]+)\//)?.[1]
  await apiPost(page, `/workspaces/${ws}/warehouses`, { name: 'Hub', address: 'Pasig', lat: 14.5794, lng: 121.0819 })
  const csrf = (await page.context().cookies()).find((c) => c.name === 'csrf_token')?.value ?? ''
  const settings = await page.request.patch(`/api/v1/workspaces/${ws}/settings`, {
    data: { solver_time_limit_s: 2 },
    headers: { 'X-CSRF-Token': csrf },
  })
  expect(settings.ok(), await settings.text()).toBe(true)
  for (const [ref, lat, lng] of STOPS) {
    await apiPost(page, `/workspaces/${ws}/deliveries`, {
      reference: `${ref}-${run}`, customer_name: ref, address: ref, lat, lng, weight_kg: '120',
    })
  }
  for (const [code, capacity] of [['BIG', '500'], ['SMALL', '200']]) {
    await apiPost(page, `/workspaces/${ws}/vehicles`, {
      name: `Van ${code}`, code, type: 'van', capacity_kg: capacity, km_per_liter: '9',
    })
  }
  return ws as string
}

test('optimize a plan and compare it with the pick order', async ({ page }) => {
  test.setTimeout(90_000)
  const consoleErrors: string[] = []
  page.on('console', (msg) => {
    if (msg.type() === 'error' && !msg.text().startsWith('Failed to load resource')) consoleErrors.push(msg.text())
  })
  const ws = await seed(page, 'optimize')

  await page.goto(`/w/${ws}/planner`)
  await expect(page.getByRole('group', { name: 'Deliveries to route' }).getByRole('checkbox')).toHaveCount(6)
  await page.getByRole('button', { name: 'Select all' }).click()
  await page.getByRole('checkbox', { name: 'Van BIG' }).click()
  await page.getByRole('checkbox', { name: 'Van SMALL' }).click()
  // 720 kg of deliveries, 700 kg of vans: allow the optimizer to leave one out.
  await page.getByRole('checkbox', { name: /Allow leaving deliveries out/ }).click()
  await page.getByRole('button', { name: 'Optimize', exact: true }).click()

  await expect(page.locator('output')).toContainText(/optimizer|distances|routes|Saving|Starting/)
  const result = page.getByRole('region', { name: 'Optimization result' })
  await expect(result).toBeVisible({ timeout: 60_000 })
  await expect(page).toHaveURL(new RegExp(`/w/${ws}/planner/[0-9a-f-]{36}$`))
  await expect(result).toContainText(/Optimized \(best found in \d+ s\)/)

  // Every delivery is on exactly one route or listed as unassigned with a reason.
  const text = (await result.textContent()) ?? ''
  for (const [ref] of STOPS) {
    const count = text.split(`${ref}-${run}`).length - 1
    expect(count, `${ref} appears exactly once`).toBe(1)
  }
  await expect(result.getByRole('list', { name: 'Unassigned deliveries' })).toContainText('Not enough vehicle capacity')
  await expect(result.getByRole('table', { name: 'Baseline vs optimized' })).toBeVisible()
  // Honest geometry label, whichever router the backend runs.
  await expect(result).toContainText(/Road data © openrouteservice|Straight-line estimate, not road data/)

  const map = page.getByRole('application', { name: /Route planner map/ })
  await expect.poll(async () => Number(await map.getAttribute('data-routes'))).toBeGreaterThanOrEqual(1)
  await expect(map).toHaveAttribute('data-view', 'optimized')
  await result.getByRole('button', { name: 'Before' }).click()
  await expect(map).toHaveAttribute('data-view', 'baseline')
  await result.getByRole('button', { name: 'After' }).click()
  await page.screenshot({ path: 'e2e/artifacts/optimize.png' })

  // A reload resumes the saved plan and its result.
  await page.reload()
  await expect(page.getByRole('region', { name: 'Optimization result' })).toBeVisible({ timeout: 20_000 })
  expect(consoleErrors).toEqual([])
})

test('phone: the result is reachable and nothing overflows', async ({ browser }) => {
  test.setTimeout(90_000)
  const context = await browser.newContext({ viewport: { width: 375, height: 812 }, isMobile: true, hasTouch: true })
  const page = await context.newPage()
  const ws = await seed(page, 'optimize-phone')

  await page.goto(`/w/${ws}/planner`)
  await page.getByRole('button', { name: 'Select all' }).click()
  await page.getByRole('checkbox', { name: 'Van BIG' }).click()
  await page.getByRole('checkbox', { name: 'Van SMALL' }).click()
  await page.getByRole('checkbox', { name: /Allow leaving deliveries out/ }).click()
  await page.getByRole('button', { name: 'Optimize', exact: true }).click()

  const result = page.getByRole('region', { name: 'Optimization result' })
  await expect(result).toBeVisible({ timeout: 60_000 })
  await result.getByRole('table', { name: 'Baseline vs optimized' }).scrollIntoViewIfNeeded()
  await expect(result.getByRole('table', { name: 'Baseline vs optimized' })).toBeInViewport()
  const overflow = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth)
  expect(overflow).toBeLessThanOrEqual(0)
  await page.screenshot({ path: 'e2e/artifacts/optimize-mobile.png' })
  await context.close()
})
