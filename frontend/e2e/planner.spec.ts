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
  // The dev stack runs without an openrouteservice key: results must say so.
  await expect(card).toContainText('Straight-line estimate, not road data')

  // What the map actually drew (the canvas itself can't be inspected).
  const map = page.getByRole('application', { name: /Route planner map/ })
  await expect(map).toHaveAttribute('data-route-points', '5')
  await expect(map).toHaveAttribute('data-numbered-stops', '3')

  await page.getByRole('button', { name: '3D' }).click()
  await page.getByRole('button', { name: 'Fit' }).click()
  await expect(map).toHaveAttribute('data-pitch', '55')
  await page.screenshot({ path: 'e2e/artifacts/planner.png' })
  expect(consoleErrors).toEqual([])
})
