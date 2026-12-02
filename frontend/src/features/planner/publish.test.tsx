import { screen, waitFor, within } from '@testing-library/react'
import { http, HttpResponse } from 'msw'
import { describe, expect, it, vi } from 'vitest'
import { WorkspaceLayout } from '@/features/workspaces/WorkspaceLayout'
import type { Delivery, OptimizationJob, PlanResults, RoutePlan } from '@/lib/api/types'
import { todayIn } from '@/lib/labels'
import { apiUrl, server } from '@/test/msw'
import { fixtures, meWith, renderRoutes } from '@/test/render'
import { usePlannerStore } from './store'
import { PlannerPage } from './PlannerPage'

vi.mock('@/components/map/PlannerMap', () => ({ PlannerMap: () => <div data-testid="planner-map" /> }))

const ws = fixtures.workspace
const base = `/workspaces/${ws.id}`
const depot = { id: 'w-1', name: 'Hub', address: 'Pasig', lat: 14.5794, lng: 121.0819, geocode_source: 'manual', opens_at: null, closes_at: null, is_default: true, created_at: '2026-12-01T00:00:00Z' }
const van = { id: 'v-1', name: 'Van 1', code: 'VAN-01', plate_number: null, type: 'van', capacity_kg: '600.00', capacity_m3: null, fuel_type: 'gasoline', km_per_liter: '9.50', status: 'available', max_stops: null, max_route_minutes: null, shift_start: null, shift_end: null, driver_id: 'd-1', created_at: '2026-12-01T00:00:00Z' }
const drivers = [
  { id: 'd-1', name: 'Ramon Cruz', phone: null, status: 'available', shift_start: null, shift_end: null, notes: null, user_id: null, created_at: '2026-12-01T00:00:00Z' },
  { id: 'd-2', name: 'Liza Uy', phone: null, status: 'available', shift_start: null, shift_end: null, notes: null, user_id: null, created_at: '2026-12-01T00:00:00Z' },
]
const a: Delivery = {
  id: 'd-a', reference: 'MS-A', customer_name: 'A customer', address: 'Somewhere', lat: 14.6, lng: 121.05,
  location_status: 'verified', geocode_source: 'csv', geocode_label: null, contact_phone: null, weight_kg: '10.00',
  volume_m3: null, priority: 'normal', window_start: null, window_end: null, service_minutes: 5, notes: null,
  status: 'pending', created_at: '2026-12-01T00:00:00Z', updated_at: '2026-12-01T00:00:00Z',
}
const doneJob: OptimizationJob = {
  id: 'j-1', route_plan_id: 'p-1', status: 'completed', stage: null, error_code: null, error_message: null,
  time_limit_s: 10, created_at: '2026-12-02T00:00:00Z', started_at: null, finished_at: '2026-12-02T00:00:10Z',
}

function plan(extra: Partial<RoutePlan> = {}): RoutePlan {
  return {
    id: 'p-1', name: 'Route plan', warehouse_id: 'w-1', allow_drops: false, status: 'ready',
    delivery_ids: ['d-a'], vehicle_ids: ['v-1'], active_job: null, last_job: doneJob,
    plan_date: todayIn('Asia/Manila'), published_at: null, objective: 'distance',
    created_at: '2026-12-02T00:00:00Z', updated_at: '2026-12-02T00:00:00Z', ...extra,
  }
}

type RouteState = { status: 'not_started' | 'in_progress' | 'completed'; driver: string | null; stop: 'pending' | 'delivered' | 'failed' }

function results({ status, driver, stop }: RouteState): PlanResults {
  const route = {
    route_id: 'r-1', vehicle_id: 'v-1', vehicle_name: 'Van 1', capacity_kg: 600, distance_m: 8000, drive_s: 1200,
    service_s: 300, load_kg: 10, fuel_l: 0.8, cost_centavos: 30_000,
    geometry: { type: 'LineString', coordinates: [[121.08, 14.58], [121.05, 14.6], [121.08, 14.58]] },
    geometry_source: 'road' as const, driver_id: driver ? 'd-1' : null, driver_name: driver, status,
    started_at: null, completed_at: null, planned_start: null, planned_end: null,
    stops: [{ stop_id: 's-1', delivery_id: 'd-a', reference: 'MS-A', seq: 0, leg_distance_m: 4000, leg_duration_s: 600, load_after_kg: 10, lat: 14.6, lng: 121.05, planned_arrival: null, window_start: null, window_end: null, status: stop, failure_reason: null, note: null, completed_at: null }],
  }
  const set = { distance_m: 8000, duration_s: 1500, cost_centavos: 30_000, served: 1, routes: [route] }
  return {
    job_id: 'j-1', stale: false, solver_status: 'SOLVED', time_limit_s: 10, wall_ms: 10_000, finished_at: '2026-12-02T00:00:10Z',
    optimized: set, baseline: set,
    comparison: {
      distance_m: { baseline: 8000, optimized: 8000, delta: 0 },
      duration_s: { baseline: 1500, optimized: 1500, delta: 0 },
      cost_centavos: { baseline: 30_000, optimized: 30_000, delta: 0 },
      served: { baseline: 1, optimized: 1, delta: 0 },
      like_for_like: true,
    },
    unassigned: [], baseline_unassigned: [],
  }
}

function setup(planState: RoutePlan, route: RouteState) {
  usePlannerStore.getState().reset(ws.id)
  const calls: { publish: unknown[]; unpublish: number } = { publish: [], unpublish: 0 }
  let current = planState
  server.use(
    http.get(apiUrl(base), () => HttpResponse.json({ ...ws, role: 'owner' })),
    http.get(apiUrl(`${base}/warehouses`), () => HttpResponse.json([depot])),
    http.get(apiUrl(`${base}/vehicles`), () => HttpResponse.json([van])),
    http.get(apiUrl(`${base}/drivers`), () => HttpResponse.json(drivers)),
    http.get(apiUrl(`${base}/deliveries`), () => HttpResponse.json({ items: [a], page: 1, page_size: 100, total: 1 })),
    http.get(apiUrl(`${base}/deliveries/summary`), () =>
      HttpResponse.json({ total: 1, by_status: { pending: 1 }, by_location_status: { verified: 1 } }),
    ),
    http.get(apiUrl(`${base}/route-plans/p-1`), () => HttpResponse.json(current)),
    http.get(apiUrl(`${base}/optimization-jobs/j-1`), () => HttpResponse.json(doneJob)),
    http.get(apiUrl(`${base}/route-plans/p-1/results`), () => HttpResponse.json(results(route))),
    http.post(apiUrl(`${base}/route-plans/p-1/publish`), async ({ request }) => {
      const body = (await request.json()) as { plan_date: string }
      calls.publish.push(body)
      current = { ...current, status: 'published', plan_date: body.plan_date, published_at: '2026-12-02T01:00:00Z' }
      return HttpResponse.json(current)
    }),
    http.post(apiUrl(`${base}/route-plans/p-1/unpublish`), () => {
      calls.unpublish += 1
      current = { ...current, status: 'ready', published_at: null }
      return HttpResponse.json(current)
    }),
  )
  const utils = renderRoutes(
    [{ path: '/w/:workspaceId', element: <WorkspaceLayout />, children: [{ path: 'planner/:planId?', element: <PlannerPage /> }] }],
    { initialEntries: [`/w/${ws.id}/planner/p-1`], me: meWith([{ workspace_id: ws.id, workspace_name: ws.name, role: 'owner' }]) },
  )
  return { ...utils, calls }
}

describe('Publish', () => {
  it('publishes a ready plan for today with a driver per route', async () => {
    const { user, calls } = setup(plan(), { status: 'not_started', driver: null, stop: 'pending' })

    const section = await screen.findByRole('region', { name: 'Publish to drivers' })
    // The date belongs to the plan (chosen before optimizing); publish shows it.
    expect(within(section).getByText(/^For /)).toBeInTheDocument()
    const pick = within(section).getByLabelText('Driver for Van 1')
    expect(pick).toHaveValue('d-1')
    await user.selectOptions(pick, 'd-2')
    await user.click(within(section).getByRole('button', { name: 'Publish' }))

    await waitFor(() =>
      expect(calls.publish).toEqual([{ assignments: [{ vehicle_id: 'v-1', driver_id: 'd-2' }] }]),
    )
  })

  it('locks a published plan and shows progress with unpublish', async () => {
    const { user, calls } = setup(
      plan({ status: 'published', plan_date: '2026-12-02', published_at: '2026-12-02T01:00:00Z' }),
      { status: 'not_started', driver: 'Ramon Cruz', stop: 'pending' },
    )

    expect(await screen.findByText('Published for Wed, Dec 2')).toBeInTheDocument()
    const progress = screen.getByRole('region', { name: 'Route progress' })
    const route = within(progress).getByRole('article', { name: 'Van 1' })
    expect(within(route).getByText('Ramon Cruz')).toBeInTheDocument()
    expect(within(route).getByText('0 of 1 stops')).toBeInTheDocument()
    expect(within(route).getByRole('link', { name: 'Open route' })).toHaveAttribute('href', `/w/${ws.id}/routes/r-1`)
    expect(screen.getByRole('button', { name: 'Optimize' })).toBeDisabled()
    expect(screen.getByText('Published plans can’t be changed — unpublish first.')).toBeInTheDocument()
    expect(screen.queryByRole('region', { name: 'Publish to drivers' })).not.toBeInTheDocument()

    await user.click(within(progress).getByRole('button', { name: 'Unpublish' }))
    await waitFor(() => expect(calls.unpublish).toBe(1))
  })

  it('keeps a finished plan’s own stops and never calls it stale', async () => {
    // Delivered deliveries are no longer "plannable", so the planner list no longer has them.
    server.use(http.get(apiUrl(`${base}/deliveries`), () => HttpResponse.json({ items: [], page: 1, page_size: 100, total: 0 })))
    setup(
      plan({ status: 'completed', plan_date: '2026-12-02', published_at: '2026-12-02T01:00:00Z' }),
      { status: 'completed', driver: 'Ramon Cruz', stop: 'delivered' },
    )
    server.use(http.get(apiUrl(`${base}/deliveries`), () => HttpResponse.json({ items: [], page: 1, page_size: 100, total: 0 })))

    expect(await screen.findByText('Completed')).toBeInTheDocument()
    expect(screen.getByText('1 stop in this plan')).toBeInTheDocument()
    expect(screen.queryByText(/Selections changed since this result/)).not.toBeInTheDocument()
  })

  it('reassigns an unfinished route to another driver', async () => {
    let body: unknown
    server.use(http.post(apiUrl(`${base}/routes/r-1/assign`), async ({ request }) => {
      body = await request.json()
      return HttpResponse.json({ route_id: 'r-1', driver_id: 'd-2' })
    }))
    const { user } = setup(
      plan({ status: 'in_progress', plan_date: '2026-12-02', published_at: '2026-12-02T01:00:00Z' }),
      { status: 'in_progress', driver: 'Ramon Cruz', stop: 'pending' },
    )

    const progress = await screen.findByRole('region', { name: 'Route progress' })
    const pick = within(progress).getByLabelText('Driver for Van 1')
    expect(pick).toHaveValue('d-1')
    await user.selectOptions(pick, 'd-2')

    await waitFor(() => expect(body).toEqual({ driver_id: 'd-2' }))
  })

  it('returns a failed delivery to pending so it can be planned again', async () => {
    let body: unknown
    server.use(http.post(apiUrl(`${base}/deliveries/d-a/return-to-pending`), async ({ request }) => {
      body = await request.json()
      return HttpResponse.json({ ...a, status: 'pending' })
    }))
    const { user } = setup(
      plan({ status: 'completed', plan_date: '2026-12-02', published_at: '2026-12-02T01:00:00Z' }),
      { status: 'completed', driver: 'Ramon Cruz', stop: 'failed' },
    )

    const progress = await screen.findByRole('region', { name: 'Route progress' })
    expect(within(progress).queryByLabelText('Driver for Van 1')).not.toBeInTheDocument()
    await user.click(within(progress).getByRole('button', { name: 'Return MS-A to pending' }))

    await waitFor(() => expect(body).toEqual({ reason: 'Returned to pending to plan again' }))
  })

  it('hides unpublish once a route started and shows stop results', async () => {
    setup(
      plan({ status: 'in_progress', plan_date: '2026-12-02', published_at: '2026-12-02T01:00:00Z' }),
      { status: 'in_progress', driver: 'Ramon Cruz', stop: 'delivered' },
    )

    const progress = await screen.findByRole('region', { name: 'Route progress' })
    expect(within(progress).getByText('1 of 1 stops')).toBeInTheDocument()
    expect(within(progress).getByText('Delivered')).toBeInTheDocument()
    expect(within(progress).queryByRole('button', { name: 'Unpublish' })).not.toBeInTheDocument()
    expect(screen.getByText('In progress')).toBeInTheDocument()
  })
})
