import { expect, test } from '@playwright/test'

// Real stack, no live geocoding: locations come from the CSV or from clicking the map,
// so the test never calls Nominatim.
const run = Date.now().toString(36)
const email = `fleet-${run}@example.com`
const password = `e2e-local-only-${run}`

const csv = [
  'reference,customer_name,address,latitude,longitude,contact_phone,weight_kg,volume_m3,priority,window_start,window_end,service_minutes,notes',
  `E2E-${run}-1,SM Megamall receiving,"EDSA, Mandaluyong",14.5850,121.0567,,8,,high,2026-12-02 09:00,2026-12-02 12:00,10,`,
  `E2E-${run}-2,TriNoma concierge,"North Ave, Quezon City",14.6531,121.0336,,12.5,,normal,,,,`,
  `E2E-${run}-3,Unit 4B tenant,"18 Unknown St, Quezon City",,,,3,,low,,,,`,
].join('\n')

test('set up a depot and vehicle, import deliveries and pin the one left over', async ({ page }) => {
  // Any console error is a bug (map worker failures, React key warnings...). Failed
  // HTTP responses are expected here (e.g. 401 before sign-in) and asserted elsewhere.
  const consoleErrors: string[] = []
  page.on('console', (msg) => {
    if (msg.type() === 'error' && !msg.text().startsWith('Failed to load resource')) {
      consoleErrors.push(msg.text())
    }
  })

  await page.goto('/register')
  await page.getByLabel('Full name').fill('Fleet Tester')
  await page.getByLabel('Email').fill(email)
  await page.getByLabel('Password').fill(password)
  await page.getByRole('button', { name: 'Create account' }).click()
  await page.getByLabel('Workspace name').fill(`Fleet Co ${run}`)
  await page.getByRole('button', { name: 'Create workspace' }).click()
  await expect(page).toHaveURL(/\/overview$/)

  // Depot, pinned on the live map.
  await page.getByRole('link', { name: 'Add your depot' }).click()
  await page.getByRole('button', { name: 'Add depot' }).click()
  const depotSheet = page.getByRole('dialog')
  await depotSheet.getByLabel('Name').fill('MetroSwift Hub')
  await depotSheet.getByLabel('Address').fill('Pasig City')
  await depotSheet.getByRole('application', { name: /Map/ }).click()
  await expect(depotSheet.getByText(/placed by hand/)).toBeVisible()
  await depotSheet.getByRole('button', { name: 'Save depot' }).click()
  const depot = page.getByRole('article', { name: 'MetroSwift Hub' })
  await expect(depot.getByText('Default')).toBeVisible()
  await expect(depot.getByText('Location not set')).toBeHidden()

  // Vehicle.
  await page.getByRole('link', { name: 'Vehicles' }).click()
  await page.getByRole('button', { name: 'Add vehicle' }).first().click()
  const vehicleSheet = page.getByRole('dialog')
  await vehicleSheet.getByLabel('Name').fill('Van 1')
  await vehicleSheet.getByLabel('Code').fill('VAN-01')
  await vehicleSheet.getByLabel('Capacity (kg)').fill('600')
  await vehicleSheet.getByLabel('Fuel efficiency (km/L)').fill('9.5')
  await vehicleSheet.getByRole('button', { name: 'Save vehicle' }).click()
  await expect(page.getByRole('article', { name: 'Van 1' })).toContainText('600 kg')

  // CSV import.
  await page.getByRole('navigation', { name: 'Main', exact: true }).getByRole('link', { name: 'Deliveries' }).click()
  await page.getByRole('button', { name: 'Import CSV' }).first().click()
  const dialog = page.getByRole('dialog')
  await dialog.getByLabel('CSV file').setInputFiles({ name: 'orders.csv', mimeType: 'text/csv', buffer: Buffer.from(csv) })
  await expect(dialog.getByText('3 rows are ready.')).toBeVisible()
  await dialog.getByRole('button', { name: 'Import 3 deliveries' }).click()
  await expect(dialog.getByText('Imported 3 deliveries.')).toBeVisible()
  await dialog.getByRole('button', { name: 'Done' }).click()

  const list = page.getByRole('list', { name: 'Deliveries' })
  await expect(list.getByRole('listitem')).toHaveCount(3)
  await expect(page.getByText('1 delivery needs a location')).toBeVisible()

  // Pin the one without coordinates.
  const leftover = list.getByRole('listitem', { name: new RegExp(`E2E-${run}-3`) })
  await expect(leftover).toContainText('Not located')
  await leftover.getByRole('button', { name: `Set location for E2E-${run}-3` }).click()
  const sheet = page.getByRole('dialog')
  await sheet.getByRole('application', { name: /Map/ }).click()
  await sheet.getByRole('button', { name: 'Use this location' }).click()
  await expect(leftover).toContainText('Located')
  await expect(page.getByText(/need a location/)).toBeHidden()
  expect(consoleErrors).toEqual([])
})
