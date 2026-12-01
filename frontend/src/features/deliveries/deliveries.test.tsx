import { screen, waitFor, within } from '@testing-library/react'
import { http, HttpResponse } from 'msw'
import { describe, expect, it, vi } from 'vitest'
import { WorkspaceLayout } from '@/features/workspaces/WorkspaceLayout'
import type { Delivery, Role } from '@/lib/api/types'
import { apiUrl, server } from '@/test/msw'
import { fixtures, meWith, renderRoutes } from '@/test/render'
import { DeliveriesPage } from './DeliveriesPage'

vi.mock('@/components/map/MapCanvas', () => ({ MapCanvas: () => <div data-testid="map" /> }))

const ws = fixtures.workspace
const base = `/workspaces/${ws.id}/deliveries`

function delivery(overrides: Partial<Delivery>): Delivery {
  return {
    id: 'del-1', reference: 'MS-1001', customer_name: 'SM Megamall receiving', address: 'EDSA, Mandaluyong',
    lat: null, lng: null, location_status: 'pending', geocode_source: null, geocode_label: null,
    contact_phone: null, weight_kg: '8.00', volume_m3: null, priority: 'normal', window_start: null,
    window_end: null, service_minutes: 5, notes: null, status: 'pending',
    created_at: '2026-12-01T00:00:00Z', updated_at: '2026-12-01T00:00:00Z', ...overrides,
  }
}

const pending = delivery({})
const review = delivery({ id: 'del-2', reference: 'MS-1002', customer_name: 'Unit 4B', address: '18 Unknown St, Quezon City', location_status: 'needs_review' })
const located = delivery({ id: 'del-3', reference: 'MS-1003', customer_name: 'Trinoma', location_status: 'verified', lat: 14.65, lng: 121.03, priority: 'urgent' })

function setup({ items = [pending, review, located], role = 'owner' as Role } = {}) {
  const requests: URL[] = []
  server.use(
    http.get(apiUrl(`/workspaces/${ws.id}`), () => HttpResponse.json({ ...ws, role })),
    http.get(apiUrl(base), ({ request }) => {
      requests.push(new URL(request.url))
      return HttpResponse.json({ items, page: 1, page_size: 25, total: items.length })
    }),
    http.get(apiUrl(`${base}/summary`), () =>
      HttpResponse.json({ total: 3, by_status: { pending: 3 }, by_location_status: { pending: 1, needs_review: 1, verified: 1 } }),
    ),
  )
  const utils = renderRoutes(
    [{ path: '/w/:workspaceId', element: <WorkspaceLayout />, children: [{ path: 'deliveries', element: <DeliveriesPage /> }] }],
    { initialEntries: [`/w/${ws.id}/deliveries`], me: meWith([{ workspace_id: ws.id, workspace_name: ws.name, role }]) },
  )
  return { ...utils, requests }
}

describe('DeliveriesPage', () => {
  it('lists deliveries with their location state and a count of what needs attention', async () => {
    setup()

    const list = await screen.findByRole('list', { name: 'Deliveries' })
    expect(within(list).getAllByRole('listitem')).toHaveLength(3)
    expect(within(list).getByText('Needs review')).toBeInTheDocument()
    expect(screen.getByText('2 deliveries need a location')).toBeInTheDocument()
  })

  it('searches by reference, customer or address', async () => {
    const { user, requests } = setup()

    await user.type(await screen.findByRole('searchbox', { name: 'Search deliveries' }), 'trinoma')

    await waitFor(() => expect(requests.at(-1)?.searchParams.get('q')).toBe('trinoma'))
  })

  it('creates a delivery with a window in the workspace time zone', async () => {
    let body: Record<string, unknown> = {}
    server.use(http.post(apiUrl(base), async ({ request }) => {
      body = (await request.json()) as Record<string, unknown>
      return HttpResponse.json(delivery({ id: 'new' }), { status: 201 })
    }))
    const { user } = setup()

    await user.click(await screen.findByRole('button', { name: 'New delivery' }))
    const sheet = await screen.findByRole('dialog')
    await user.type(within(sheet).getByLabelText('Reference'), 'MS-2000')
    await user.type(within(sheet).getByLabelText('Customer'), 'Greenhills Shopping Center')
    await user.type(within(sheet).getByLabelText('Address'), 'Ortigas Ave, San Juan')
    await user.type(within(sheet).getByLabelText('Weight (kg)'), '12.5')
    await user.type(within(sheet).getByLabelText('Earliest arrival'), '2026-12-02T09:00')
    await user.type(within(sheet).getByLabelText('Latest arrival'), '2026-12-02T12:00')
    await user.click(within(sheet).getByRole('button', { name: 'Save delivery' }))

    await waitFor(() => expect(body.reference).toBe('MS-2000'))
    expect(body).toMatchObject({
      customer_name: 'Greenhills Shopping Center',
      weight_kg: '12.5',
      priority: 'normal',
      window_start: '2026-12-02T09:00:00+08:00',
      window_end: '2026-12-02T12:00:00+08:00',
    })
  })

  it('locates addresses one at a time and stops cleanly when the daily limit is reached', async () => {
    const second = delivery({ id: 'del-9', reference: 'MS-1009' })
    let calls = 0
    let listUrl = null as URL | null
    server.use(
      http.post(apiUrl(`${base}/:id/locate`), ({ params }) => {
        calls += 1
        if (params.id === 'del-1') {
          return HttpResponse.json({ delivery: { ...pending, location_status: 'verified', lat: 14.58, lng: 121.05 }, candidates: [] })
        }
        return HttpResponse.json(
          { error: { code: 'GEOCODING_BUDGET_EXHAUSTED', message: "Today's address lookup limit is used up.", details: {}, request_id: 'r' } },
          { status: 503 },
        )
      }),
    )
    const { user } = setup({ items: [pending, second, second] })
    server.use(
      http.get(apiUrl(base), ({ request }) => {
        const u = new URL(request.url)
        if (u.searchParams.get('location_status') === 'pending') listUrl = u
        return HttpResponse.json({ items: [pending, second, second], page: 1, page_size: 100, total: 3 })
      }),
    )

    await user.click(await screen.findByRole('button', { name: /Locate addresses/ }))

    expect(await screen.findByText("Today's address lookup limit is used up.")).toBeInTheDocument()
    expect(screen.getByText('Located 1 of 3')).toBeInTheDocument()
    expect(calls).toBe(2)
    // Cancelled or delivered orders are never sent for lookup.
    expect(listUrl?.searchParams.getAll('status')).toEqual(['pending', 'planned'])
  })

  it('lets a person choose among candidates for a delivery that needs review', async () => {
    let body: unknown
    server.use(
      http.post(apiUrl(`/workspaces/${ws.id}/geocode`), () =>
        HttpResponse.json({
          cached: false,
          candidates: [
            { label: 'Quezon City, Metro Manila', lat: 14.676, lng: 121.0437, confidence: 0.25, precision: 'city', provider: 'nominatim' },
            { label: '18 Unknown St, Brgy. Pinyahan, Quezon City', lat: 14.64, lng: 121.05, confidence: 0.8, precision: 'street', provider: 'nominatim' },
          ],
        }),
      ),
      http.put(apiUrl(`${base}/del-2/location`), async ({ request }) => {
        body = await request.json()
        return HttpResponse.json({ ...review, location_status: 'verified' })
      }),
    )
    const { user } = setup()

    const row = await screen.findByRole('listitem', { name: /MS-1002/ })
    await user.click(within(row).getByRole('button', { name: 'Set location for MS-1002' }))
    const sheet = await screen.findByRole('dialog')
    await user.click(within(sheet).getByRole('button', { name: 'Search' }))
    await user.click(await within(sheet).findByRole('button', { name: /Brgy. Pinyahan/ }))
    await user.click(within(sheet).getByRole('button', { name: 'Use this location' }))

    await waitFor(() =>
      expect(body).toEqual({ lat: 14.64, lng: 121.05, label: '18 Unknown St, Brgy. Pinyahan, Quezon City', source: 'nominatim' }),
    )
  })

  it('cancels a delivery with a reason', async () => {
    let body: unknown
    server.use(http.post(apiUrl(`${base}/del-1/cancel`), async ({ request }) => {
      body = await request.json()
      return HttpResponse.json({ ...pending, status: 'cancelled' })
    }))
    const { user } = setup()

    const row = await screen.findByRole('listitem', { name: /MS-1001/ })
    await user.click(within(row).getByRole('button', { name: 'Cancel MS-1001' }))
    const dialog = await screen.findByRole('dialog')
    await user.type(within(dialog).getByLabelText('Reason (optional)'), 'Customer closed')
    await user.click(within(dialog).getByRole('button', { name: 'Cancel delivery' }))

    await waitFor(() => expect(body).toEqual({ reason: 'Customer closed' }))
  })

  it('hides editing from viewers', async () => {
    setup({ role: 'viewer' })

    await screen.findByRole('list', { name: 'Deliveries' })
    expect(screen.queryByRole('button', { name: 'New delivery' })).not.toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Import CSV' })).not.toBeInTheDocument()
    expect(screen.queryByRole('button', { name: /Locate addresses/ })).not.toBeInTheDocument()
  })
})

describe('CSV import', () => {
  it('previews problems, imports the valid rows and reports the result', async () => {
    server.use(
      http.post(apiUrl(`${base}/import/preview`), () =>
        HttpResponse.json({
          valid: 1, invalid: 1,
          rows: [
            { row: 2, values: { reference: 'MS-1', customer_name: 'A', address: 'X' }, errors: {} },
            { row: 3, values: { reference: 'MS-1', customer_name: '', address: 'Y' }, errors: { reference: 'This reference appears more than once in the file.', customer_name: 'Field required' } },
          ],
        }),
      ),
      http.post(apiUrl(`${base}/import`), () =>
        HttpResponse.json({ created: 1, skipped: 1, rows: [] }),
      ),
    )
    const { user } = setup()

    await user.click(await screen.findByRole('button', { name: 'Import CSV' }))
    const dialog = await screen.findByRole('dialog')
    const file = new File(['reference,customer_name,address\n'], 'orders.csv', { type: 'text/csv' })
    await user.upload(within(dialog).getByLabelText('CSV file'), file)

    expect(await within(dialog).findByText('1 row has problems and will be skipped.')).toBeInTheDocument()
    expect(within(dialog).getByText(/appears more than once/)).toBeInTheDocument()
    await user.click(within(dialog).getByRole('button', { name: 'Import 1 delivery' }))

    expect(await within(dialog).findByText('Imported 1 delivery. 1 row was skipped.')).toBeInTheDocument()
  })
})
