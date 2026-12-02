import { expect, test, type Page } from '@playwright/test'

const run = Date.now().toString(36)
const today = new Intl.DateTimeFormat('en-CA', { timeZone: 'Asia/Manila' }).format(new Date())
const at = (hh: string) => `${today}T${hh}:00+08:00`

async function api(page: Page, method: 'post' | 'patch' | 'get', path: string, body?: unknown) {
  const csrf = (await page.context().cookies()).find((c) => c.name === 'csrf_token')?.value ?? ''
  const response = await page.request[method](`/api/v1${path}`, { data: body, headers: { 'X-CSRF-Token': csrf } })
  expect(response.ok(), `${method} ${path}: ${await response.text()}`).toBe(true)
  return response.json()
}

async function register(page: Page, email: string) {
  await page.goto('/register')
  await page.getByLabel('Full name').fill('Window Tester')
  await page.getByLabel('Email').fill(email)
  await page.getByLabel('Password').fill(`e2e-local-only-${run}`)
  await page.getByRole('button', { name: 'Create account' }).click()
}

const STOPS: [string, number, number, string, string][] = [
  ['W-1', 14.585, 121.0567, '09:00', '10:00'],
  ['W-2', 14.6531, 121.0336, '13:00', '15:00'],
  ['W-3', 14.5509, 121.0509, '05:00', '06:00'], // before the 08:00 working day: impossible
]

test('time windows: on-time planned arrivals, impossible windows listed, driver sees planned times', async ({ browser }) => {
  test.setTimeout(120_000)
  const errors: string[] = []
  const ownerContext = await browser.newContext()
  const owner = await ownerContext.newPage()
  owner.on('console', (m) => m.type() === 'error' && !m.text().startsWith('Failed to load resource') && errors.push(m.text()))
  await register(owner, `windows-${run}@example.com`)
  await owner.getByLabel('Workspace name').fill(`Windows Co ${run}`)
  await owner.getByRole('button', { name: 'Create workspace' }).click()
  await expect(owner).toHaveURL(/\/overview$/)
  const ws = owner.url().match(/\/w\/([^/]+)\//)?.[1] as string
  await api(owner, 'post', `/workspaces/${ws}/warehouses`, { name: 'Hub', address: 'Pasig', lat: 14.5794, lng: 121.0819 })
  await api(owner, 'patch', `/workspaces/${ws}/settings`, { solver_time_limit_s: 2 })
  for (const [ref, lat, lng, from, to] of STOPS) {
    await api(owner, 'post', `/workspaces/${ws}/deliveries`, {
      reference: `${ref}-${run}`, customer_name: `Customer ${ref}`, address: `${ref} street`, lat, lng, weight_kg: '10',
      window_start: at(from), window_end: at(to),
    })
  }
  await api(owner, 'post', `/workspaces/${ws}/vehicles`, { name: 'Van ONE', code: 'ONE', type: 'van', capacity_kg: '500', km_per_liter: '9' })

  await owner.goto(`/w/${ws}/planner`)
  await owner.getByRole('button', { name: 'Select all' }).click()
  await owner.getByRole('checkbox', { name: 'Van ONE' }).click()
  await expect(owner.getByLabel('Date')).toHaveValue(today)
  await owner.getByLabel('Optimize for').selectOption('time')
  await owner.getByRole('button', { name: 'Optimize', exact: true }).click()

  const result = owner.getByRole('region', { name: 'Optimization result' })
  await expect(result).toBeVisible({ timeout: 60_000 })
  await expect(result.getByRole('list', { name: 'Unassigned deliveries' })).toContainText(`W-3-${run}`)
  await expect(result.getByRole('list', { name: 'Unassigned deliveries' })).toContainText('Can’t reach it within its delivery window.')
  await expect(result).toContainText('Times are planned from road travel times — no live traffic.')
  await expect(result.getByRole('article', { name: 'Van ONE' })).toContainText(/\d\d:\d\d – \d\d:\d\d planned/)
  const chips = result.getByRole('list', { name: 'Van ONE stops in order' }).getByRole('listitem')
  const first = (await chips.filter({ hasText: `W-1-${run}` }).textContent()) ?? ''
  const second = (await chips.filter({ hasText: `W-2-${run}` }).textContent()) ?? ''
  const time = (text: string) => text.match(/(\d\d):(\d\d)$/)?.slice(1).join(':') ?? ''
  expect(time(first) >= '09:00' && time(first) <= '10:00', `W-1 planned ${time(first)}`).toBe(true)
  expect(time(second) >= '13:00' && time(second) <= '15:00', `W-2 planned ${time(second)}`).toBe(true)

  // Publish to a driver who sees the planned times.
  const invite = await api(owner, 'post', `/workspaces/${ws}/invitations`, { email: `wdriver-${run}@example.com`, role: 'driver' })
  const driverContext = await browser.newContext({ viewport: { width: 375, height: 812 }, isMobile: true, hasTouch: true })
  const driver = await driverContext.newPage()
  await register(driver, `wdriver-${run}@example.com`)
  await expect(driver).toHaveURL(/onboarding/)
  await api(driver, 'post', `/invitations/${(invite.accept_url as string).split('/').pop()}/accept`)
  const members = await api(owner, 'get', `/workspaces/${ws}/members`)
  const userId = members.find((m: { email: string }) => m.email === `wdriver-${run}@example.com`).user_id
  await api(owner, 'post', `/workspaces/${ws}/drivers`, { name: 'Win Driver', user_id: userId })
  await owner.reload()
  const publishPanel = owner.getByRole('region', { name: 'Publish to drivers' })
  await publishPanel.getByLabel('Driver for Van ONE').selectOption({ label: 'Win Driver' })
  await publishPanel.getByRole('button', { name: 'Publish' }).click()
  await expect(owner.getByRole('region', { name: 'Route progress' })).toContainText('Published for')

  await driver.goto(`/w/${ws}/my-route`)
  const stop = driver.getByRole('article', { name: /Customer W-1/ })
  await expect(stop).toContainText('Window 09:00–10:00')
  const planned = ((await stop.textContent()) ?? '').match(/Planned (\d\d:\d\d)/)?.[1] ?? ''
  expect(planned >= '09:00' && planned <= '10:00', `driver sees W-1 planned ${planned}`).toBe(true)
  await driver.screenshot({ path: 'e2e/artifacts/driver-windows.png', fullPage: true })

  expect(errors).toEqual([])
  await driverContext.close()
  await ownerContext.close()
})
