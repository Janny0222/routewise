import { screen, waitFor, within } from '@testing-library/react'
import { http, HttpResponse } from 'msw'
import { describe, expect, it, vi } from 'vitest'
import { WorkspaceLayout } from '@/features/workspaces/WorkspaceLayout'
import type { Delivery, OptimizationJob, PlanResults, RoutePlan } from '@/lib/api/types'
import { apiUrl, server } from '@/test/msw'
import { fixtures, meWith, renderRoutes } from '@/test/render'
import { todayIn } from '@/lib/labels'
import { usePlannerStore } from './store'
import { PlannerPage } from './PlannerPage'

vi.mock('@/components/map/PlannerMap', () => ({ PlannerMap: () => <div data-testid="planner-map" /> }))

const ws = fixtures.workspace
const base = `/workspaces/${ws.id}`
const depot = { id: 'w-1', name: 'Hub', address: 'Pasig', lat: 14.5794, lng: 121.0819, geocode_source: 'manual', opens_at: null, closes_at: null, is_default: true, created_at: '2026-12-01T00:00:00Z' }
const van = { id: 'v-1', name: 'Van 1', code: 'VAN-01', plate_number: null, type: 'van', capacity_kg: '600.00', capacity_m3: null, fuel_type: 'gasoline', km_per_liter: '9.50', status: 'available', max_stops: null, max_route_minutes: null, shift_start: null, shift_end: null, driver_id: null, created_at: '2026-12-01T00:00:00Z' }

function delivery(id: string, reference: string): Delivery {
  return {
    id, reference, customer_name: `${reference} customer`, address: 'Somewhere', lat: 14.6, lng: 121.05,
    location_status: 'verified', geocode_source: 'csv', geocode_label: null, contact_phone: null, weight_kg: '10.00',
    volume_m3: null, priority: 'normal', window_start: null, window_end: null, service_minutes: 5, notes: null,
    status: 'pending', created_at: '2026-12-01T00:00:00Z', updated_at: '2026-12-01T00:00:00Z',
  }
}
const a = delivery('d-a', 'MS-A')
const b = delivery('d-b', 'MS-B')

function job(status: OptimizationJob['status'], extra: Partial<OptimizationJob> = {}): OptimizationJob {
  return {
    id: 'j-1', route_plan_id: 'p-1', status, stage: null, error_code: null, error_message: null, time_limit_s: 10,
    created_at: '2026-12-02T00:00:00Z', started_at: null, finished_at: null, ...extra,
  }
}

function plan(extra: Partial<RoutePlan> = {}): RoutePlan {
  return {
    id: 'p-1', name: 'Route plan', warehouse_id: 'w-1', allow_drops: false, status: 'draft',
    delivery_ids: ['d-a', 'd-b'], vehicle_ids: ['v-1'], active_job: null, last_job: null, plan_date: null, published_at: null, objective: 'distance',
    created_at: '2026-12-02T00:00:00Z', updated_at: '2026-12-02T00:00:00Z', ...extra,
  }
}

const line = { type: 'LineString', coordinates: [[121.08, 14.58], [121.05, 14.6], [121.08, 14.58]] }

function results(extra: Partial<PlanResults> = {}): PlanResults {
  const route = (distance: number, source: 'road' | 'straight_line_estimate') => ({
    vehicle_id: 'v-1', vehicle_name: 'Van 1', capacity_kg: 600, distance_m: distance, drive_s: 1800, service_s: 600,
    load_kg: 10, fuel_l: 1.2, cost_centavos: 45_000, geometry: line, geometry_source: source,
    route_id: 'r-1', driver_id: null, driver_name: null, status: 'not_started' as const, started_at: null, completed_at: null,
    planned_start: null as string | null, planned_end: null as string | null,
    stops: [{ delivery_id: 'd-a', reference: 'MS-A', seq: 0, leg_distance_m: 4000, leg_duration_s: 600, load_after_kg: 10, lat: 14.6, lng: 121.05, planned_arrival: null as string | null, window_start: null, window_end: null, stop_id: 's-1', status: 'pending' as const, failure_reason: null, note: null, completed_at: null }],
  })
  return {
    job_id: 'j-1', stale: false, solver_status: 'SOLVED', time_limit_s: 10, wall_ms: 10_012,
    finished_at: '2026-12-02T00:00:12Z',
    optimized: { distance_m: 12_000, duration_s: 2400, cost_centavos: 45_000, served: 1, routes: [route(12_000, 'road')] },
    baseline: { distance_m: 15_000, duration_s: 3000, cost_centavos: 52_000, served: 1, routes: [route(15_000, 'straight_line_estimate')] },
    comparison: {
      distance_m: { baseline: 15_000, optimized: 12_000, delta: -3000 },
      duration_s: { baseline: 3000, optimized: 2400, delta: -600 },
      cost_centavos: { baseline: 52_000, optimized: 45_000, delta: -7000 },
      served: { baseline: 1, optimized: 1, delta: 0 },
      like_for_like: true,
    },
    unassigned: [{ delivery_id: 'd-b', reference: 'MS-B', reason_code: 'DROPPED_CAPACITY', detail: null }],
    baseline_unassigned: [],
    ...extra,
  }
}

type Calls = { optimizeKeys: string[]; created: unknown[]; cancelled: number }

function setup({
  path = `/w/${ws.id}/planner`,
  jobs = [job('queued'), job('processing', { stage: 'solving' }), job('completed')] as OptimizationJob[],
  planState = plan(),
  result = results() as PlanResults | null,
} = {}) {
  usePlannerStore.getState().reset(ws.id)
  const calls: Calls = { optimizeKeys: [], created: [], cancelled: 0 }
  let poll = 0
  let current = planState
  server.use(
    http.get(apiUrl(base), () => HttpResponse.json({ ...ws, role: 'owner' })),
    http.get(apiUrl(`${base}/warehouses`), () => HttpResponse.json([depot])),
    http.get(apiUrl(`${base}/vehicles`), () => HttpResponse.json([van])),
    http.get(apiUrl(`${base}/deliveries`), () => HttpResponse.json({ items: [a, b], page: 1, page_size: 100, total: 2 })),
    http.get(apiUrl(`${base}/deliveries/summary`), () =>
      HttpResponse.json({ total: 2, by_status: { pending: 2 }, by_location_status: { verified: 2 } }),
    ),
    http.post(apiUrl(`${base}/route-plans`), async ({ request }) => {
      calls.created.push(await request.json())
      return HttpResponse.json(current, { status: 201 })
    }),
    http.patch(apiUrl(`${base}/route-plans/p-1`), async ({ request }) => {
      current = { ...current, ...((await request.json()) as Partial<RoutePlan>) }
      return HttpResponse.json(current)
    }),
    http.get(apiUrl(`${base}/route-plans/p-1`), () => HttpResponse.json(current)),
    http.post(apiUrl(`${base}/route-plans/p-1/optimize`), ({ request }) => {
      calls.optimizeKeys.push(request.headers.get('Idempotency-Key') ?? '')
      poll = 0
      return HttpResponse.json(jobs[0], { status: 202 })
    }),
    http.get(apiUrl(`${base}/optimization-jobs/j-1`), () => {
      const next = jobs[Math.min(poll, jobs.length - 1)]
      poll += 1
      // Like the API: a finished job leaves the plan with no active job.
      if (!['queued', 'processing'].includes(next.status)) {
        current = { ...current, status: next.status === 'completed' ? 'ready' : 'draft', active_job: null, last_job: next }
      }
      return HttpResponse.json(next)
    }),
    http.post(apiUrl(`${base}/optimization-jobs/j-1/cancel`), () => {
      calls.cancelled += 1
      jobs = [job('cancelled')]
      return HttpResponse.json(job('cancelled'), { status: 202 })
    }),
    http.get(apiUrl(`${base}/route-plans/p-1/results`), () =>
      result && current.status === 'ready'
        ? HttpResponse.json(result)
        : HttpResponse.json({ error: { code: 'NO_RESULTS', message: 'No results', details: {}, request_id: 'x' } }, { status: 404 }),
    ),
  )
  const utils = renderRoutes(
    [{ path: '/w/:workspaceId', element: <WorkspaceLayout />, children: [{ path: 'planner/:planId?', element: <PlannerPage /> }] }],
    { initialEntries: [path], me: meWith([{ workspace_id: ws.id, workspace_name: ws.name, role: 'owner' }]) },
  )
  return { ...utils, calls }
}

async function pickAndOptimize(user: ReturnType<typeof setup>['user']) {
  const list = await screen.findByRole('group', { name: 'Deliveries to route' })
  await user.click(within(list).getByRole('checkbox', { name: /MS-A/ }))
  await user.click(within(list).getByRole('checkbox', { name: /MS-B/ }))
  await user.click(screen.getByRole('checkbox', { name: 'Van 1' }))
  await user.click(screen.getByRole('button', { name: 'Optimize' }))
}

describe('Optimize', () => {
  it('saves the plan, runs a job with an idempotency key and shows the result honestly', async () => {
    const { user, calls, router } = setup()
    await pickAndOptimize(user)

    expect(await screen.findByText(/Searching for better routes \(up to 10 s\)/)).toBeInTheDocument()
    const result = await screen.findByRole('region', { name: 'Optimization result' })

    expect(calls.created).toEqual([
      {
        name: 'Route plan', warehouse_id: 'w-1', delivery_ids: ['d-a', 'd-b'], vehicle_ids: ['v-1'], allow_drops: false,
        plan_date: todayIn('Asia/Manila'), objective: 'distance',
      },
    ])
    expect(calls.optimizeKeys).toHaveLength(1)
    expect(calls.optimizeKeys[0]).toMatch(/^[0-9a-f-]{36}$/)
    expect(router.state.location.pathname).toBe(`/w/${ws.id}/planner/p-1`)
    expect(within(result).getByText('Optimized (best found in 10 s)')).toBeInTheDocument()
    expect(within(result).queryByText(/optimal route/i)).not.toBeInTheDocument()
    const vehicle = within(result).getByRole('article', { name: 'Van 1' })
    expect(within(vehicle).getByText('10 / 600 kg')).toBeInTheDocument()
    expect(within(vehicle).getByText('12.0 km')).toBeInTheDocument()
    const unassigned = within(result).getByRole('list', { name: 'Unassigned deliveries' })
    expect(within(unassigned).getByText('MS-B')).toBeInTheDocument()
    expect(within(unassigned).getByText('Not enough vehicle capacity for every delivery.')).toBeInTheDocument()
    const table = within(result).getByRole('table', { name: 'Baseline vs optimized' })
    expect(within(table).getByRole('row', { name: /Distance 15\.0 km 12\.0 km −3\.0 km/ })).toBeInTheDocument()
    expect(within(result).getByText(/Baseline = your pick order/)).toBeInTheDocument()
    expect(within(result).getByText(/openrouteservice/)).toBeInTheDocument()
  })

  it('shows a worse result as worse, without spin', async () => {
    const worse = results({
      comparison: {
        distance_m: { baseline: 10_000, optimized: 11_000, delta: 1000 },
        duration_s: { baseline: 3000, optimized: 3000, delta: 0 },
        cost_centavos: { baseline: 40_000, optimized: 41_000, delta: 1000 },
        served: { baseline: 1, optimized: 1, delta: 0 },
        like_for_like: true,
      },
    })
    const { user } = setup({ result: worse })
    await pickAndOptimize(user)

    const table = await screen.findByRole('table', { name: 'Baseline vs optimized' })
    const row = within(table).getByRole('row', { name: /Distance/ })
    expect(row).toHaveTextContent('+1.0 km')
    expect(within(row).getByText('+1.0 km')).not.toHaveClass('text-success')
  })

  it('says when the comparison is not like-for-like', async () => {
    const uneven = results()
    uneven.comparison = { ...uneven.comparison, served: { baseline: 1, optimized: 2, delta: 1 }, like_for_like: false }
    const { user } = setup({ result: uneven })
    await pickAndOptimize(user)

    expect(await screen.findByText('Not like-for-like: baseline serves 1, optimized serves 2.')).toBeInTheDocument()
  })

  it('cancels a running job', async () => {
    const { user, calls } = setup({ jobs: [job('queued'), job('processing', { stage: 'matrix' })] })
    await pickAndOptimize(user)

    await user.click(await screen.findByRole('button', { name: 'Cancel' }))

    await waitFor(() => expect(calls.cancelled).toBe(1))
    expect(await screen.findByText('Optimization cancelled.')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Optimize' })).toBeEnabled()
  })

  it('explains an infeasible plan and offers to allow drops', async () => {
    const failed = job('failed', { error_code: 'INFEASIBLE', error_message: "These deliveries don't fit the selected vehicles. Allow dropping deliveries or add a vehicle." })
    const { user } = setup({ jobs: [job('queued'), failed], result: null })
    await pickAndOptimize(user)

    expect(await screen.findByText(/don't fit the selected vehicles/)).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: 'Allow dropping deliveries' }))
    expect(screen.getByRole('checkbox', { name: /Allow leaving deliveries out/ })).toBeChecked()
  })

  it('marks a result whose selection changed as stale', async () => {
    const { user } = setup()
    await pickAndOptimize(user)
    await screen.findByRole('region', { name: 'Optimization result' })

    const list = screen.getByRole('group', { name: 'Deliveries to route' })
    await user.click(within(list).getByRole('checkbox', { name: /MS-B/ }))

    expect(screen.getByText('Selections changed since this result. Optimize again to update it.')).toBeInTheDocument()
  })

  it('resumes an active job after reload', async () => {
    setup({
      path: `/w/${ws.id}/planner/p-1`,
      planState: plan({ status: 'optimizing', active_job: job('processing', { stage: 'geometry' }) }),
      jobs: [job('processing', { stage: 'geometry' }), job('completed')],
    })

    expect(await screen.findByText('Drawing routes on roads…')).toBeInTheDocument()
    expect(await screen.findByRole('region', { name: 'Optimization result' })).toBeInTheDocument()
    expect(screen.getByRole('checkbox', { name: /MS-A/ })).toBeChecked()
  })

  it('still explains a failure that finished after a reload', async () => {
    const failed = job('failed', { error_code: 'INFEASIBLE', error_message: "These deliveries don't fit the selected vehicles. Allow dropping deliveries or add a vehicle." })
    setup({
      path: `/w/${ws.id}/planner/p-1`,
      planState: plan({ status: 'optimizing', active_job: job('processing', { stage: 'solving' }) }),
      jobs: [job('processing', { stage: 'solving' }), failed],
      result: null,
    })

    expect(await screen.findByText(/don't fit the selected vehicles/)).toBeInTheDocument()
    // The plan refetches after the job ends (no active job any more): the message must stay.
    await new Promise((resolve) => setTimeout(resolve, 400))
    expect(screen.getByText(/don't fit the selected vehicles/)).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Allow dropping deliveries' })).toBeInTheDocument()
  })

  it('labels the Before view as straight lines between stops', async () => {
    const { user } = setup()
    await pickAndOptimize(user)
    const result = await screen.findByRole('region', { name: 'Optimization result' })

    await user.click(within(result).getByRole('button', { name: 'Before' }))

    expect(within(result).getByText(/Before: straight lines between stops in your pick order/)).toBeInTheDocument()
  })

  it('optimizes for the chosen objective', async () => {
    const { user, calls } = setup()
    const list = await screen.findByRole('group', { name: 'Deliveries to route' })
    await user.click(within(list).getByRole('checkbox', { name: /MS-A/ }))
    await user.click(screen.getByRole('checkbox', { name: 'Van 1' }))
    await user.selectOptions(screen.getByLabelText('Optimize for'), 'time')
    await user.click(screen.getByRole('button', { name: 'Optimize' }))

    await waitFor(() => expect(calls.created).toHaveLength(1))
    expect(calls.created[0]).toMatchObject({ objective: 'time', plan_date: todayIn('Asia/Manila') })
  })

  it('marks a result stale when the objective changes', async () => {
    const { user } = setup()
    await pickAndOptimize(user)
    await screen.findByRole('region', { name: 'Optimization result' })

    await user.selectOptions(screen.getByLabelText('Optimize for'), 'vehicles')

    expect(screen.getByText('Selections changed since this result. Optimize again to update it.')).toBeInTheDocument()
  })

  it('shows planned times with an honest footnote', async () => {
    const timed = results()
    timed.optimized.routes = timed.optimized.routes.map((r) => ({
      ...r,
      planned_start: '2026-12-02T00:00:00Z',
      planned_end: '2026-12-02T03:42:00Z',
      stops: r.stops.map((st) => ({ ...st, planned_arrival: '2026-12-02T01:12:00Z' })),
    }))
    timed.unassigned = [{ delivery_id: 'd-b', reference: 'MS-B', reason_code: 'WINDOW_UNREACHABLE', detail: null }]
    const { user } = setup({ result: timed })
    await pickAndOptimize(user)

    const result = await screen.findByRole('region', { name: 'Optimization result' })
    const vehicle = within(result).getByRole('article', { name: 'Van 1' })
    expect(within(vehicle).getByText('08:00 – 11:42 planned')).toBeInTheDocument()
    expect(within(vehicle).getByText(/1\. MS-A · 09:12/)).toBeInTheDocument()
    expect(within(result).getByText('Times are planned from road travel times — no live traffic.')).toBeInTheDocument()
    expect(within(result).getByText('Can’t reach it within its delivery window.')).toBeInTheDocument()
  })

  it('hides planned times when a result has none', async () => {
    const { user } = setup()
    await pickAndOptimize(user)

    const result = await screen.findByRole('region', { name: 'Optimization result' })
    expect(within(result).queryByText(/planned$/)).not.toBeInTheDocument()
    expect(within(result).queryByText(/no live traffic/)).not.toBeInTheDocument()
  })

  it('labels straight-line result geometry as an estimate', async () => {
    const estimated = results()
    estimated.optimized.routes = estimated.optimized.routes.map((r) => ({ ...r, geometry_source: 'straight_line_estimate' }))
    const { user } = setup({ result: estimated })
    await pickAndOptimize(user)

    const result = await screen.findByRole('region', { name: 'Optimization result' })
    expect(within(result).getByText(/Straight-line estimate, not road data/)).toBeInTheDocument()
  })
})
