import { expect, test, type Page } from '@playwright/test'

const run = Date.now().toString(36)

async function apiPost(page: Page, path: string, body: unknown) {
  const cookies = await page.context().cookies()
  const csrf = cookies.find((c) => c.name === 'csrf_token')?.value ?? ''
  const response = await page.request.post(`/api/v1${path}`, { data: body, headers: { 'X-CSRF-Token': csrf } })
  expect(response.ok(), await response.text()).toBe(true)
  return response.json()
}

test('check road access and preview a route on the planner map', async ({ page }) => {
  const consoleErrors: string[] = []
  page.on('console', (msg) => {
    if (msg.type() === 'error' && !msg.text().startsWith('Failed to load resource')) consoleErrors.push(msg.text())
  })

  await page.goto('/register')
  await page.getByLabel('Full name').fill('Planner Tester')
  await page.getByLabel('Email').fill(`planner-${run}@example.com`)
  await page.getByLabel('Password').fill(`e2e-local-only-${run}`)
  await page.getByRole('button', { name: 'Create account' }).click()
  await page.getByLabel('Workspace name').fill(`Planner Co ${run}`)
  await page.getByRole('button', { name: 'Create workspace' }).click()
  await expect(page).toHaveURL(/\/overview$/)
  const ws = page.url().match(/\/w\/([^/]+)\//)?.[1]

  // Seed through the API: a located depot and three located deliveries.
  await apiPost(page, `/workspaces/${ws}/warehouses`, { name: 'Hub', address: 'Pasig', lat: 14.5794, lng: 121.0819 })
  for (const [ref, lat, lng] of [['P-1', 14.585, 121.0567], ['P-2', 14.6531, 121.0336], ['P-3', 14.5509, 121.0509]] as const) {
    await apiPost(page, `/workspaces/${ws}/deliveries`, { reference: `${ref}-${run}`, customer_name: ref, address: ref, lat, lng })
  }

  await page.goto(`/w/${ws}/planner`)
  const list = page.getByRole('group', { name: 'Deliveries to route' })
  await expect(list.getByRole('checkbox')).toHaveCount(3)
  await page.getByRole('button', { name: 'Select all' }).click()
  await expect(page.getByText('3 stops, 0 kg')).toBeVisible()

  await page.getByRole('button', { name: 'Check road access' }).click()
  await expect(page.getByText('Every stop is reachable from the depot.')).toBeVisible()
  await expect(page.getByText(/from depot/).first()).toBeVisible()

  await page.getByRole('button', { name: 'Preview route' }).click()
  const card = page.getByRole('region', { name: 'Route preview' })
  await expect(card).toContainText('km')
  // Runs against whichever router the backend has. Either way the result must say
  // honestly what it is: a labeled straight-line estimate, or credited road data.
  const estimated = (await card.textContent())!.includes('Straight-line estimate')
  if (!estimated) await expect(card).toContainText('Road data © openrouteservice')

  // What the map actually drew (the canvas itself can't be inspected). An estimate is
  // 5 straight points (depot, 3 stops, depot); a road route follows the streets.
  const map = page.getByRole('application', { name: /Route planner map/ })
  if (estimated) await expect(map).toHaveAttribute('data-route-points', '5')
  else await expect.poll(async () => Number(await map.getAttribute('data-route-points'))).toBeGreaterThan(50)
  const drawnPoints = await map.getAttribute('data-route-points')
  await expect(map).toHaveAttribute('data-numbered-stops', '3')

  await page.getByRole('button', { name: '3D' }).click()
  await page.getByRole('button', { name: 'Fit' }).click()
  await expect(map).toHaveAttribute('data-pitch', '55')

  // Switching theme redraws our layers in the new theme's colours.
  const toDark = page.getByRole('button', { name: 'Switch to dark mode' })
  const toLight = page.getByRole('button', { name: 'Switch to light mode' })
  const target = (await toDark.isVisible()) ? 'dark' : 'light'
  await (target === 'dark' ? toDark : toLight).click()
  await expect(map).toHaveAttribute('data-drawn-theme', target)
  await expect(map).toHaveAttribute('data-route-points', drawnPoints!)
  await page.screenshot({ path: 'e2e/artifacts/planner.png' })
  expect(consoleErrors).toEqual([])
})

test('phone layout keeps the map controls usable', async ({ browser }) => {
  const context = await browser.newContext({ viewport: { width: 375, height: 812 }, isMobile: true, hasTouch: true })
  const page = await context.newPage()
  await page.goto('/register')
  await page.getByLabel('Full name').fill('Phone Planner')
  await page.getByLabel('Email').fill(`phone-planner-${run}@example.com`)
  await page.getByLabel('Password').fill(`e2e-local-only-${run}`)
  await page.getByRole('button', { name: 'Create account' }).click()
  await page.getByLabel('Workspace name').fill(`Phone Co ${run}`)
  await page.getByRole('button', { name: 'Create workspace' }).click()
  await expect(page).toHaveURL(/\/overview$/)
  const ws = page.url().match(/\/w\/([^/]+)\//)?.[1]
  await apiPost(page, `/workspaces/${ws}/warehouses`, { name: 'Hub', address: 'Pasig', lat: 14.5794, lng: 121.0819 })

  await page.goto(`/w/${ws}/planner`)
  const map = page.getByRole('application', { name: /Route planner map/ })
  // Required map attribution stays on screen, above the bottom sheet, and covers no control.
  const attribution = page.locator('.maplibregl-ctrl-attrib')
  await expect(attribution).toBeVisible()
  const box = (await attribution.boundingBox())!
  expect(box.y).toBeLessThan(200)
  const threeD = page.getByRole('button', { name: '3D' })
  const covered = await threeD.evaluate((el) => {
    const r = el.getBoundingClientRect()
    const top = document.elementFromPoint(r.x + r.width / 2, r.y + r.height / 2)
    return !(top && el.contains(top))
  })
  expect(covered).toBe(false)
  await threeD.click({ timeout: 5000, trial: false })
  await expect(map).toHaveAttribute('data-pitch', '55')
  const overflow = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth)
  expect(overflow).toBeLessThanOrEqual(0)
  await page.screenshot({ path: 'e2e/artifacts/planner-mobile.png' })
  await context.close()
})
