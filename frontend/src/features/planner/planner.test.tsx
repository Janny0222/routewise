import { screen, waitFor, within } from '@testing-library/react'
import { http, HttpResponse } from 'msw'
import { describe, expect, it, vi } from 'vitest'
import { WorkspaceLayout } from '@/features/workspaces/WorkspaceLayout'
import type { Delivery, Role } from '@/lib/api/types'
import { apiUrl, server } from '@/test/msw'
import { fixtures, meWith, renderRoutes } from '@/test/render'
import { usePlannerStore } from './store'
import { PlannerPage } from './PlannerPage'

vi.mock('@/components/map/PlannerMap', () => ({ PlannerMap: () => <div data-testid="planner-map" /> }))

const ws = fixtures.workspace
const base = `/workspaces/${ws.id}`
const depot = { id: 'w-1', name: 'MetroSwift Hub', address: 'Pasig', lat: 14.5794, lng: 121.0819, geocode_source: 'manual', opens_at: null, closes_at: null, is_default: true, created_at: '2026-12-01T00:00:00Z' }
const van = { id: 'v-1', name: 'Van 1', code: 'VAN-01', plate_number: null, type: 'van', capacity_kg: '600.00', capacity_m3: null, fuel_type: 'gasoline', km_per_liter: '9.50', status: 'available', max_stops: null, max_route_minutes: null, shift_start: null, shift_end: null, driver_id: null, created_at: '2026-12-01T00:00:00Z' }

function delivery(id: string, reference: string, weight: string): Delivery {
  return {
    id, reference, customer_name: `${reference} customer`, address: 'Somewhere', lat: 14.6, lng: 121.05,
    location_status: 'verified', geocode_source: 'csv', geocode_label: null, contact_phone: null, weight_kg: weight,
    volume_m3: null, priority: 'normal', window_start: null, window_end: null, service_minutes: 5, notes: null,
    status: 'pending', created_at: '2026-12-01T00:00:00Z', updated_at: '2026-12-01T00:00:00Z',
  }
}
const a = delivery('d-a', 'MS-A', '8.00')
const b = delivery('d-b', 'MS-B', '12.50')

function setup({ role = 'owner' as Role, depots = [depot] as unknown[] } = {}) {
  usePlannerStore.getState().reset(ws.id)
  const listCalls: URL[] = []
  server.use(
    http.get(apiUrl(base), () => HttpResponse.json({ ...ws, role })),
    http.get(apiUrl(`${base}/warehouses`), () => HttpResponse.json(depots)),
    http.get(apiUrl(`${base}/vehicles`), () => HttpResponse.json([van])),
    http.get(apiUrl(`${base}/deliveries`), ({ request }) => {
      listCalls.push(new URL(request.url))
      return HttpResponse.json({ items: [a, b], page: 1, page_size: 100, total: 2 })
    }),
    http.get(apiUrl(`${base}/deliveries/summary`), () =>
      HttpResponse.json({ total: 3, by_status: { pending: 3 }, by_location_status: { verified: 2, pending: 1 } }),
    ),
  )
  const utils = renderRoutes(
    [{ path: '/w/:workspaceId', element: <WorkspaceLayout />, children: [{ path: 'planner', element: <PlannerPage /> }] }],
    { initialEntries: [`/w/${ws.id}/planner`], me: meWith([{ workspace_id: ws.id, workspace_name: ws.name, role }]) },
  )
  return { ...utils, listCalls }
}

describe('PlannerPage', () => {
  it('offers only located, plannable deliveries and totals what is selected', async () => {
    const { user, listCalls } = setup()

    const list = await screen.findByRole('group', { name: 'Deliveries to route' })
    await user.click(within(list).getByRole('checkbox', { name: /MS-A/ }))
    await user.click(within(list).getByRole('checkbox', { name: /MS-B/ }))

    expect(screen.getByText('2 stops, 20.5 kg')).toBeInTheDocument()
    expect(screen.getByText(/1 delivery has no location yet/)).toBeInTheDocument()
    const url = listCalls.at(-1)
    expect(url?.searchParams.get('location_status')).toBe('verified')
    expect(url?.searchParams.getAll('status')).toEqual(['pending', 'planned'])
  })

  it('checks road access in selection order and labels estimates honestly', async () => {
    let body: unknown
    server.use(
      http.post(apiUrl(`${base}/routing/check`), async ({ request }) => {
        body = await request.json()
        return HttpResponse.json({
          estimated: true,
          unreachable_count: 1,
          stops: [
            { delivery_id: 'd-b', from_depot_m: 5200, from_depot_s: 640, to_depot_m: 5400, to_depot_s: 660, reachable: true, issue: null },
            { delivery_id: 'd-a', from_depot_m: null, from_depot_s: null, to_depot_m: null, to_depot_s: null, reachable: false, issue: 'No road connects this stop with the depot. Check its pin.' },
          ],
        })
      }),
    )
    const { user } = setup()

    const list = await screen.findByRole('group', { name: 'Deliveries to route' })
    await user.click(within(list).getByRole('checkbox', { name: /MS-B/ }))
    await user.click(within(list).getByRole('checkbox', { name: /MS-A/ }))
    await user.click(screen.getByRole('button', { name: 'Check road access' }))

    expect(await screen.findByText('No road connects this stop with the depot. Check its pin.')).toBeInTheDocument()
    expect(body).toEqual({ warehouse_id: 'w-1', delivery_ids: ['d-b', 'd-a'] })
    expect(screen.getByText(/Straight-line estimate, not road data/)).toBeInTheDocument()
    expect(screen.getByText(/5.2 km from depot, 11 min/)).toBeInTheDocument()
  })

  it('previews the route in the chosen order', async () => {
    server.use(
      http.post(apiUrl(`${base}/routing/preview`), () =>
        HttpResponse.json({
          estimated: false,
          distance_m: 12_345,
          duration_s: 1_980,
          geometry: { type: 'LineString', coordinates: [[121.08, 14.58], [121.05, 14.6], [121.08, 14.58]] },
          legs: [{ distance_m: 6000, duration_s: 900 }, { distance_m: 6345, duration_s: 1080 }],
        }),
      ),
    )
    const { user } = setup()

    const list = await screen.findByRole('group', { name: 'Deliveries to route' })
    await user.click(within(list).getByRole('checkbox', { name: /MS-A/ }))
    await user.click(screen.getByRole('button', { name: 'Preview route' }))

    const card = await screen.findByRole('region', { name: 'Route preview' })
    expect(within(card).getByText('12.3 km')).toBeInTheDocument()
    expect(within(card).getByText('33 min')).toBeInTheDocument()
    expect(within(card).getByText(/in the order you picked/i)).toBeInTheDocument()
    expect(within(card).queryByText(/Straight-line estimate/)).not.toBeInTheDocument()
    // Real road data is credited, as openrouteservice's terms require.
    expect(within(card).getByText(/openrouteservice/)).toBeInTheDocument()
    expect(within(card).getByText(/OpenStreetMap contributors/)).toBeInTheDocument()
  })

  it('asks for a located depot before routing', async () => {
    setup({ depots: [{ ...depot, lat: null, lng: null }] })

    expect(await screen.findByText('Set your depot’s location to start planning.')).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'Go to depots' })).toBeInTheDocument()
  })

  it('lets viewers look but not run checks', async () => {
    const { user } = setup({ role: 'viewer' })

    const list = await screen.findByRole('group', { name: 'Deliveries to route' })
    await user.click(within(list).getByRole('checkbox', { name: /MS-A/ }))

    await waitFor(() => expect(screen.queryByRole('button', { name: 'Check road access' })).not.toBeInTheDocument())
  })
})

describe('PlannerPage review fixes', () => {
  const reachableA = {
    estimated: true,
    unreachable_count: 0,
    stops: [{ delivery_id: 'd-a', from_depot_m: 1000, from_depot_s: 100, to_depot_m: 1000, to_depot_s: 100, reachable: true, issue: null }],
  }
  const previewAB = {
    estimated: true, distance_m: 9000, duration_s: 900,
    geometry: { type: 'LineString', coordinates: [[121.08, 14.58], [121.05, 14.6], [121.08, 14.58]] },
    legs: [],
  }

  it('never shows a road check that was run for a different selection', async () => {
    server.use(
      http.post(apiUrl(`${base}/routing/check`), () => HttpResponse.json(reachableA)),
      http.post(apiUrl(`${base}/routing/preview`), () => HttpResponse.json(previewAB)),
    )
    const { user } = setup()

    const list = await screen.findByRole('group', { name: 'Deliveries to route' })
    await user.click(within(list).getByRole('checkbox', { name: /MS-A/ }))
    await user.click(screen.getByRole('button', { name: 'Check road access' }))
    await screen.findByText('Every stop is reachable from the depot.')
    await user.click(within(list).getByRole('checkbox', { name: /MS-B/ }))
    await user.click(screen.getByRole('button', { name: 'Preview route' }))
    await screen.findByRole('region', { name: 'Route preview' })

    expect(screen.queryByText('Every stop is reachable from the depot.')).not.toBeInTheDocument()
  })

  it('takes a hidden panel out of the keyboard and screen-reader order', async () => {
    const { user } = setup()

    await screen.findByRole('group', { name: 'Deliveries to route' })
    await user.click(screen.getByRole('button', { name: 'Hide plan panel' }))

    // Only the header (with the button to reopen it) stays reachable.
    expect(screen.getByRole('button', { name: 'Check road access', hidden: true }).closest('[inert]')).not.toBeNull()
    expect(screen.getByRole('button', { name: 'Show plan panel' }).closest('[inert]')).toBeNull()
  })
})
