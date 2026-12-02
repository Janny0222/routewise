import { screen, waitFor, within } from '@testing-library/react'
import { http, HttpResponse } from 'msw'
import { describe, expect, it, vi } from 'vitest'
import { WorkspaceLayout } from '@/features/workspaces/WorkspaceLayout'
import type { Role } from '@/lib/api/types'
import { apiUrl, server } from '@/test/msw'
import { fixtures, meWith, renderRoutes } from '@/test/render'
import { fleetRoutes } from './routes'

// MapLibre needs WebGL, which jsdom lacks; the map itself is covered by E2E.
vi.mock('@/components/map/MapCanvas', () => ({ MapCanvas: () => <div data-testid="map" /> }))

const ws = fixtures.workspace
const base = `/workspaces/${ws.id}`
const driver = { id: 'd-1', name: 'Ramon Cruz', phone: '0917 123 4567', status: 'available', shift_start: null, shift_end: null, notes: null, created_at: '2026-12-01T00:00:00Z' }
const van = {
  id: 'v-1', name: 'Van 1', code: 'VAN-01', plate_number: 'NAB 1234', type: 'van', capacity_kg: '600.00',
  capacity_m3: null, fuel_type: 'gasoline', km_per_liter: '9.50', status: 'available', max_stops: null,
  max_route_minutes: null, shift_start: null, shift_end: null, driver_id: 'd-1', created_at: '2026-12-01T00:00:00Z',
}
const depot = { id: 'w-1', name: 'MetroSwift Hub', address: 'Pasig City', lat: null, lng: null, geocode_source: null, opens_at: null, closes_at: null, is_default: true, created_at: '2026-12-01T00:00:00Z' }

function setup(path: string, { role = 'owner' as Role, vehicles = [van] as unknown[], drivers = [driver] as unknown[], warehouses = [depot] as unknown[] } = {}) {
  server.use(
    http.get(apiUrl(base), () => HttpResponse.json({ ...ws, role })),
    http.get(apiUrl(`${base}/vehicles`), () => HttpResponse.json(vehicles)),
    http.get(apiUrl(`${base}/drivers`), () => HttpResponse.json(drivers)),
    http.get(apiUrl(`${base}/warehouses`), () => HttpResponse.json(warehouses)),
  )
  return renderRoutes(
    [{ path: '/w/:workspaceId', element: <WorkspaceLayout />, children: [fleetRoutes] }],
    { initialEntries: [`/w/${ws.id}/fleet/${path}`], me: meWith([{ workspace_id: ws.id, workspace_name: ws.name, role }]) },
  )
}

describe('Vehicles', () => {
  it('shows each vehicle with capacity and its driver', async () => {
    setup('vehicles')

    const card = await screen.findByRole('article', { name: 'Van 1' })
    expect(within(card).getByText('VAN-01')).toBeInTheDocument()
    expect(within(card).getByText('600 kg')).toBeInTheDocument()
    expect(within(card).getByText('Ramon Cruz')).toBeInTheDocument()
  })

  it('invites the first vehicle when there are none', async () => {
    setup('vehicles', { vehicles: [] })

    expect(await screen.findByText('No vehicles yet')).toBeInTheDocument()
  })

  it('creates a vehicle with a driver', async () => {
    let body: unknown
    server.use(
      http.post(apiUrl(`${base}/vehicles`), async ({ request }) => {
        body = await request.json()
        return HttpResponse.json({ ...van, id: 'v-2' }, { status: 201 })
      }),
    )
    const { user } = setup('vehicles', { vehicles: [] })

    await user.click(await screen.findByRole('button', { name: 'Add vehicle' }))
    const sheet = await screen.findByRole('dialog')
    await user.type(within(sheet).getByLabelText('Name'), 'Van 2')
    await user.type(within(sheet).getByLabelText('Code'), 'van-02')
    await user.selectOptions(within(sheet).getByLabelText('Type'), 'truck')
    await user.type(within(sheet).getByLabelText('Capacity (kg)'), '1500')
    await user.type(within(sheet).getByLabelText('Fuel efficiency (km/L)'), '6')
    await user.selectOptions(within(sheet).getByLabelText('Driver'), 'd-1')
    await user.click(within(sheet).getByRole('button', { name: 'Save vehicle' }))

    await waitFor(() =>
      expect(body).toEqual({
        name: 'Van 2', code: 'van-02', type: 'truck', capacity_kg: '1500', km_per_liter: '6',
        fuel_type: 'gasoline', status: 'available', driver_id: 'd-1',
      }),
    )
  })

  it('validates required numbers before saving', async () => {
    const { user } = setup('vehicles', { vehicles: [] })

    await user.click(await screen.findByRole('button', { name: 'Add vehicle' }))
    const sheet = await screen.findByRole('dialog')
    await user.click(within(sheet).getByRole('button', { name: 'Save vehicle' }))

    expect(await within(sheet).findByText('Enter the capacity in kilograms.')).toBeInTheDocument()
  })

  it('deletes a vehicle after confirming', async () => {
    let deleted = false
    server.use(http.delete(apiUrl(`${base}/vehicles/v-1`), () => {
      deleted = true
      return new HttpResponse(null, { status: 204 })
    }))
    const { user } = setup('vehicles')

    const card = await screen.findByRole('article', { name: 'Van 1' })
    await user.click(within(card).getByRole('button', { name: 'Delete Van 1' }))
    await user.click(await screen.findByRole('button', { name: 'Delete vehicle' }))

    await waitFor(() => expect(deleted).toBe(true))
  })

  it('is read-only for viewers', async () => {
    setup('vehicles', { role: 'viewer' })

    await screen.findByRole('article', { name: 'Van 1' })
    expect(screen.queryByRole('button', { name: 'Add vehicle' })).not.toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Delete Van 1' })).not.toBeInTheDocument()
  })
})

describe('Drivers', () => {
  it('adds a driver', async () => {
    let body: unknown
    server.use(http.post(apiUrl(`${base}/drivers`), async ({ request }) => {
      body = await request.json()
      return HttpResponse.json({ ...driver, id: 'd-2', name: 'Liza Uy' }, { status: 201 })
    }))
    const { user } = setup('drivers')

    await user.click(await screen.findByRole('button', { name: 'Add driver' }))
    const sheet = await screen.findByRole('dialog')
    await user.type(within(sheet).getByLabelText('Name'), 'Liza Uy')
    await user.type(within(sheet).getByLabelText('Phone'), '0918 555 0101')
    await user.click(within(sheet).getByRole('button', { name: 'Save driver' }))

    await waitFor(() => expect(body).toEqual({ name: 'Liza Uy', phone: '0918 555 0101', status: 'available' }))
  })

  it('links a driver to a member account with the Driver role', async () => {
    let body: unknown
    server.use(
      http.get(apiUrl(`${base}/members`), () =>
        HttpResponse.json([
          { user_id: 'u-1', email: 'boss@example.com', full_name: 'Boss', role: 'owner', joined_at: '2026-12-01T00:00:00Z' },
          { user_id: 'u-2', email: 'ramon@example.com', full_name: 'Ramon', role: 'driver', joined_at: '2026-12-01T00:00:00Z' },
        ]),
      ),
      http.patch(apiUrl(`${base}/drivers/d-1`), async ({ request }) => {
        body = await request.json()
        return HttpResponse.json({ ...driver, user_id: 'u-2' })
      }),
    )
    const { user } = setup('drivers', { drivers: [{ ...driver, user_id: null }] })

    await user.click(await screen.findByRole('button', { name: 'Edit Ramon Cruz' }))
    const sheet = await screen.findByRole('dialog')
    const account = within(sheet).getByLabelText('Linked account')
    expect(within(account).queryByRole('option', { name: /boss@example.com/ })).not.toBeInTheDocument()
    await user.selectOptions(account, 'u-2')
    await user.click(within(sheet).getByRole('button', { name: 'Save driver' }))

    await waitFor(() => expect(body).toMatchObject({ user_id: 'u-2' }))
  })

  it('shows which account a driver signs in with', async () => {
    server.use(
      http.get(apiUrl(`${base}/members`), () =>
        HttpResponse.json([{ user_id: 'u-2', email: 'ramon@example.com', full_name: 'Ramon', role: 'driver', joined_at: '2026-12-01T00:00:00Z' }]),
      ),
    )
    setup('drivers', { drivers: [{ ...driver, user_id: 'u-2' }] })

    const row = await screen.findByRole('article', { name: 'Ramon Cruz' })
    expect(await within(row).findByText(/Signs in as ramon@example.com/)).toBeInTheDocument()
  })
})

describe('Depots', () => {
  it('flags the default depot and one without a location', async () => {
    setup('depots')

    const row = await screen.findByRole('article', { name: 'MetroSwift Hub' })
    expect(within(row).getByText('Default')).toBeInTheDocument()
    expect(within(row).getByText('Location not set')).toBeInTheDocument()
  })

  it('makes another depot the default', async () => {
    let called = false
    server.use(http.post(apiUrl(`${base}/warehouses/w-2/set-default`), () => {
      called = true
      return HttpResponse.json({})
    }))
    const north = { ...depot, id: 'w-2', name: 'North Hub', is_default: false, lat: 14.65, lng: 121.03 }
    const { user } = setup('depots', { warehouses: [depot, north] })

    const row = await screen.findByRole('article', { name: 'North Hub' })
    await user.click(within(row).getByRole('button', { name: 'Make default' }))

    await waitFor(() => expect(called).toBe(true))
  })
})
