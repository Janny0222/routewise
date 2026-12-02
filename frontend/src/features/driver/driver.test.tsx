import { screen, waitFor, within } from '@testing-library/react'
import { http, HttpResponse } from 'msw'
import { Navigate } from 'react-router'
import { describe, expect, it, vi } from 'vitest'
import { WorkspaceIndex } from '@/features/workspaces/WorkspaceIndex'
import { WorkspaceLayout } from '@/features/workspaces/WorkspaceLayout'
import type { DriverRoute, Role } from '@/lib/api/types'
import { todayIn } from '@/lib/labels'
import { apiUrl, server } from '@/test/msw'
import { fixtures, meWith, renderRoutes } from '@/test/render'
import { MyRoutePage } from './MyRoutePage'
import { RoutePage } from './RoutePage'

vi.mock('@/components/map/PlannerMap', () => ({ PlannerMap: () => <div data-testid="route-map" /> }))

const ws = fixtures.workspace
const base = `/workspaces/${ws.id}`

function route(extra: Partial<DriverRoute> = {}): DriverRoute {
  return {
    route_id: 'r-1', plan_id: 'p-1', plan_name: 'Tuesday north', plan_date: '2026-12-02', vehicle_name: 'Van 1',
    driver_name: 'Ramon Cruz', status: 'not_started', started_at: null, completed_at: null, planned_start: null, planned_end: null,
    distance_m: 12_300, drive_s: 1800, service_s: 600,
    geometry: { type: 'LineString', coordinates: [[121.08, 14.58], [121.05, 14.6], [121.08, 14.58]] },
    geometry_source: 'road', depot: { name: 'Hub', lat: 14.58, lng: 121.08 },
    stops: [
      { stop_id: 's-1', seq: 0, delivery_id: 'd-a', reference: 'MS-A', customer_name: 'Ana Reyes', address: '12 Shaw Blvd', contact_phone: '0917 000 1111', weight_kg: 8, lat: 14.6, lng: 121.05, status: 'pending', failure_reason: null, note: null, completed_at: null, planned_arrival: '2026-12-02T01:12:00Z', window_start: '2026-12-02T01:00:00Z', window_end: '2026-12-02T03:00:00Z' },
      { stop_id: 's-2', seq: 1, delivery_id: 'd-b', reference: 'MS-B', customer_name: 'Ben Cruz', address: '3 Ortigas Ave', contact_phone: null, weight_kg: 4, lat: 14.59, lng: 121.06, status: 'pending', failure_reason: null, note: null, completed_at: null, planned_arrival: null, window_start: null, window_end: null },
    ],
    ...extra,
  }
}

type Calls = { started: number; statuses: unknown[]; dates: string[] }

function setup({ role = 'driver' as Role, routes = [route()] as DriverRoute[], path = 'my-route', conflict = false } = {}) {
  const calls: Calls = { started: 0, statuses: [], dates: [] }
  let current = routes
  server.use(
    http.get(apiUrl(base), () => HttpResponse.json({ ...ws, role })),
    http.get(apiUrl(`${base}/me/routes`), ({ request }) => {
      calls.dates.push(new URL(request.url).searchParams.get('date') ?? '')
      return HttpResponse.json(current)
    }),
    http.get(apiUrl(`${base}/routes/r-1`), () => HttpResponse.json(current[0])),
    http.post(apiUrl(`${base}/routes/r-1/start`), () => {
      calls.started += 1
      current = [{ ...current[0], status: 'in_progress', started_at: '2026-12-02T00:30:00Z' }]
      return HttpResponse.json(current[0])
    }),
    http.post(apiUrl(`${base}/route-stops/:stopId/status`), async ({ request, params }) => {
      const body = (await request.json()) as { status: 'delivered' | 'failed'; reason?: string; note?: string }
      calls.statuses.push(body)
      if (conflict) {
        current = [{ ...current[0], stops: current[0].stops.map((s) => (s.stop_id === params.stopId ? { ...s, status: 'delivered', completed_at: '2026-12-02T02:40:00Z' } : s)) }]
        return HttpResponse.json(
          { error: { code: 'INVALID_TRANSITION', message: 'This stop is already recorded.', details: { current: 'delivered' }, request_id: 'x' } },
          { status: 409 },
        )
      }
      current = [{
        ...current[0],
        stops: current[0].stops.map((s) =>
          s.stop_id === params.stopId
            ? { ...s, status: body.status, failure_reason: (body.reason ?? null) as never, note: body.note ?? null, completed_at: '2026-12-02T02:42:00Z' }
            : s,
        ),
      }]
      return HttpResponse.json(current[0])
    }),
  )
  const utils = renderRoutes(
    [{
      path: '/w/:workspaceId',
      element: <WorkspaceLayout />,
      children: [
        { index: true, element: <WorkspaceIndex /> },
        { path: 'my-route', element: <MyRoutePage /> },
        { path: 'routes/:routeId', element: <RoutePage /> },
        { path: 'overview', element: <p>Overview page</p> },
        { path: '*', element: <Navigate to="my-route" /> },
      ],
    }],
    { initialEntries: [`/w/${ws.id}/${path}`], me: meWith([{ workspace_id: ws.id, workspace_name: ws.name, role }]) },
  )
  return { ...utils, calls }
}

describe('Driver view', () => {
  it('asks for today in the workspace time zone and shows an empty state', async () => {
    const { calls } = setup({ routes: [] })

    expect(await screen.findByText('No route assigned for today')).toBeInTheDocument()
    expect(calls.dates).toEqual([todayIn('Asia/Manila')])
  })

  it('starts the route, then offers each stop’s actions', async () => {
    const { user, calls } = setup()

    const card = await screen.findByRole('region', { name: 'Van 1 route' })
    expect(within(card).getByText('2 stops · 12.3 km · 40 min planned')).toBeInTheDocument()
    expect(within(card).queryByRole('button', { name: 'Delivered' })).not.toBeInTheDocument()
    await user.click(within(card).getByRole('button', { name: 'Start route' }))

    await waitFor(() => expect(calls.started).toBe(1))
    const first = await within(card).findByRole('article', { name: /1\. Ana Reyes/ })
    expect(within(first).getByRole('link', { name: 'Navigate' })).toHaveAttribute(
      'href',
      'https://www.google.com/maps/dir/?api=1&destination=14.6,121.05',
    )
    expect(within(first).getByRole('link', { name: 'Call' })).toHaveAttribute('href', 'tel:09170001111')
    const second = within(card).getByRole('article', { name: /2\. Ben Cruz/ })
    expect(within(second).queryByRole('link', { name: 'Call' })).not.toBeInTheDocument()
    expect(within(first).getByRole('button', { name: 'Delivered' })).toHaveClass('min-h-11')
  })

  it('shows each stop’s planned arrival and its delivery window', async () => {
    setup()

    const first = await screen.findByRole('article', { name: /1\. Ana Reyes/ })
    expect(within(first).getByText('Planned 09:12')).toBeInTheDocument()
    expect(within(first).getByText('Window 09:00–11:00')).toBeInTheDocument()
    const second = screen.getByRole('article', { name: /2\. Ben Cruz/ })
    expect(within(second).queryByText(/^Window/)).not.toBeInTheDocument()
  })

  it('marks a stop delivered and shows the tap time', async () => {
    const { user, calls } = setup({ routes: [route({ status: 'in_progress' })] })

    const first = await screen.findByRole('article', { name: /1\. Ana Reyes/ })
    await user.click(within(first).getByRole('button', { name: 'Delivered' }))

    await waitFor(() => expect(calls.statuses).toEqual([{ status: 'delivered' }]))
    expect(await within(first).findByText('Marked delivered 10:42')).toBeInTheDocument()
  })

  it('needs a reason to fail a stop, and a note for Other', async () => {
    const { user, calls } = setup({ routes: [route({ status: 'in_progress' })] })

    const first = await screen.findByRole('article', { name: /1\. Ana Reyes/ })
    await user.click(within(first).getByRole('button', { name: 'Failed' }))
    const dialog = await screen.findByRole('dialog', { name: 'Why couldn’t you deliver?' })
    const submit = within(dialog).getByRole('button', { name: 'Mark failed' })
    expect(submit).toBeDisabled()
    await user.click(within(dialog).getByRole('radio', { name: 'Other' }))
    expect(submit).toBeDisabled()
    await user.type(within(dialog).getByLabelText('Note'), 'Gate locked')
    await user.click(submit)

    await waitFor(() => expect(calls.statuses).toEqual([{ status: 'failed', reason: 'other', note: 'Gate locked' }]))
    expect(await within(first).findByText('Marked failed 10:42 · Other')).toBeInTheDocument()
  })

  it('explains a refused change and shows the latest state', async () => {
    const { user } = setup({ routes: [route({ status: 'in_progress' })], conflict: true })

    const first = await screen.findByRole('article', { name: /1\. Ana Reyes/ })
    await user.click(within(first).getByRole('button', { name: 'Delivered' }))

    expect(await screen.findByText('This stop is already recorded.')).toBeInTheDocument()
    expect(await within(first).findByText('Marked delivered 10:40')).toBeInTheDocument()
  })

  it('driver lands on My route and sees only it in the nav', async () => {
    setup({ path: '' })

    expect(await screen.findByRole('region', { name: 'Van 1 route' })).toBeInTheDocument()
    const nav = screen.getByRole('navigation', { name: 'Main' })
    expect(within(nav).getAllByRole('link').map((l) => l.textContent)).toEqual(['My route'])
  })

  it('staff land on Overview and can open any route', async () => {
    setup({ role: 'dispatcher', path: '' })
    expect(await screen.findByText('Overview page')).toBeInTheDocument()
  })

  it('opens a single route by link', async () => {
    setup({ role: 'dispatcher', path: 'routes/r-1' })
    expect(await screen.findByRole('region', { name: 'Van 1 route' })).toBeInTheDocument()
    expect(screen.getByText('Ramon Cruz')).toBeInTheDocument()
  })
})
