import { screen, waitFor, within } from '@testing-library/react'
import { http, HttpResponse } from 'msw'
import { describe, expect, it } from 'vitest'
import { WorkspaceLayout } from '@/features/workspaces/WorkspaceLayout'
import type { DeliveriesReport, FleetReport, OptimizationReport } from '@/lib/api/types'
import { todayIn } from '@/lib/labels'
import { apiUrl, server } from '@/test/msw'
import { fixtures, meWith, renderRoutes } from '@/test/render'
import { ReportsPage } from './ReportsPage'

const ws = fixtures.workspace

function shift(iso: string, days: number): string {
  const d = new Date(`${iso}T00:00:00Z`)
  d.setUTCDate(d.getUTCDate() + days)
  return d.toISOString().slice(0, 10)
}

const today = todayIn(ws.timezone)

const deliveries: DeliveriesReport = {
  from: shift(today, -6),
  to: today,
  totals: { stops: 10, delivered: 7, failed: 2, pending: 1 },
  completion_rate: 0.7,
  on_time: { with_window: 4, on_time: 3 },
  by_day: Array.from({ length: 7 }, (_, i) => ({
    day: shift(today, i - 6),
    delivered: i === 6 ? 7 : 0,
    failed: i === 6 ? 2 : 0,
    pending: i === 6 ? 1 : 0,
  })),
  failure_reasons: [
    { key: 'customer_absent', count: 1 },
    { key: 'refused', count: 1 },
  ],
}

const fleet: FleetReport = {
  from: shift(today, -6),
  to: today,
  vehicles: [
    {
      vehicle_id: 'v1',
      name: 'Van 1',
      routes: 2,
      completed_routes: 1,
      stops: 10,
      planned_distance_m: 42_300,
      planned_duration_s: 3 * 3600 + 15 * 60,
      avg_load_pct: 66.7,
      estimated_cost_centavos: 123_450,
    },
  ],
  totals: {
    vehicle_id: null,
    name: 'All vehicles',
    routes: 2,
    completed_routes: 1,
    stops: 10,
    planned_distance_m: 42_300,
    planned_duration_s: 3 * 3600 + 15 * 60,
    avg_load_pct: 66.7,
    estimated_cost_centavos: 123_450,
  },
}

function optimization(savings: Partial<OptimizationReport['savings']> = {}): OptimizationReport {
  return {
    from: shift(today, -6),
    to: today,
    runs: { total: 4, completed: 3, failed: 1, cancelled: 0 },
    avg_solve_ms: 2400,
    failure_codes: [{ key: 'INFEASIBLE', count: 1 }],
    savings: { compared_runs: 3, skipped_runs: 0, distance_m: 12_500, duration_s: 1800, cost_centavos: 45_000, ...savings },
    unassigned_reasons: [{ key: 'DROPPED_CAPACITY', count: 2 }],
    objectives: [
      { key: 'distance', count: 3 },
      { key: 'not_recorded', count: 1 },
    ],
  }
}

const empty = {
  deliveries: {
    ...deliveries,
    totals: { stops: 0, delivered: 0, failed: 0, pending: 0 },
    completion_rate: null,
    on_time: { with_window: 0, on_time: 0 },
    by_day: deliveries.by_day.map((d) => ({ ...d, delivered: 0, failed: 0, pending: 0 })),
    failure_reasons: [],
  },
  fleet: { ...fleet, vehicles: [], totals: { ...fleet.totals, routes: 0, stops: 0, planned_distance_m: 0, planned_duration_s: 0, avg_load_pct: null, estimated_cost_centavos: 0, completed_routes: 0 } },
  optimization: {
    ...optimization(),
    runs: { total: 0, completed: 0, failed: 0, cancelled: 0 },
    avg_solve_ms: null,
    failure_codes: [],
    savings: { compared_runs: 0, skipped_runs: 0, distance_m: 0, duration_s: 0, cost_centavos: 0 },
    unassigned_reasons: [],
    objectives: [],
  },
}

function serve(data: { deliveries: DeliveriesReport; fleet: FleetReport; optimization: OptimizationReport }) {
  const seen: string[] = []
  server.use(
    http.get(apiUrl(`/workspaces/${ws.id}`), () => HttpResponse.json(ws)),
    ...(['deliveries', 'fleet', 'optimization'] as const).map((name) =>
      http.get(apiUrl(`/workspaces/${ws.id}/reports/${name}`), ({ request }) => {
        const url = new URL(request.url)
        seen.push(`${name} ${url.searchParams.get('from')}..${url.searchParams.get('to')}`)
        return HttpResponse.json(data[name])
      }),
    ),
  )
  return seen
}

function open() {
  return renderRoutes(
    [{ path: '/w/:workspaceId', element: <WorkspaceLayout />, children: [{ path: 'reports', element: <ReportsPage /> }] }],
    {
      initialEntries: [`/w/${ws.id}/reports`],
      me: meWith([{ workspace_id: ws.id, workspace_name: ws.name, role: 'owner' }]),
    },
  )
}

describe('ReportsPage', () => {
  it('loads the last 7 days in the workspace time zone', async () => {
    const seen = serve({ deliveries, fleet, optimization: optimization() })
    open()

    await screen.findByRole('region', { name: 'Deliveries' })
    const range = `${shift(today, -6)}..${today}`
    expect(seen).toEqual(expect.arrayContaining([`deliveries ${range}`, `fleet ${range}`, `optimization ${range}`]))
  })

  it('shows recorded delivery outcomes with honest captions', async () => {
    serve({ deliveries, fleet, optimization: optimization() })
    open()

    const section = await screen.findByRole('region', { name: 'Deliveries' })
    expect(within(section).getByText('Delivery outcomes as recorded by drivers.')).toBeInTheDocument()
    const kpis = await within(section).findByRole('list', { name: 'Delivery figures' })
    expect(within(kpis).getByText('7')).toBeInTheDocument()
    expect(within(kpis).getByText('70%')).toBeInTheDocument()
    expect(within(section).getByText('3 of 4 on time by the driver’s tap')).toBeInTheDocument()
    const reasons = within(section).getByRole('table', { name: 'Failure reasons' })
    expect(within(reasons).getByText('Customer not available')).toBeInTheDocument()
  })

  it('shows planned fleet figures', async () => {
    serve({ deliveries, fleet, optimization: optimization() })
    open()

    const section = await screen.findByRole('region', { name: 'Fleet' })
    expect(within(section).getByText('Planned figures from published routes — not measured driving.')).toBeInTheDocument()
    const table = await within(section).findByRole('table', { name: 'Planned use per vehicle' })
    const row = within(table).getByRole('row', { name: /Van 1/ })
    expect(within(row).getByText('42.3 km')).toBeInTheDocument()
    expect(within(row).getByText('3 h 15 min')).toBeInTheDocument()
    expect(within(row).getByText('67%')).toBeInTheDocument()
    expect(within(row).getByText('₱1,234.50')).toBeInTheDocument()
  })

  it('states savings against the baseline, both ways', async () => {
    serve({ deliveries, fleet, optimization: optimization() })
    const { unmount } = open()

    const section = await screen.findByRole('region', { name: 'Optimization' })
    expect(within(section).getByText('Optimization runs started in this period.')).toBeInTheDocument()
    expect(
      await within(section).findByText('Planned routes vs. the simple baseline across 3 comparable runs: 12.5 km shorter · ₱450.00 cheaper.'),
    ).toBeInTheDocument()
    expect(within(section).getByText('2.4 s')).toBeInTheDocument()
    expect(within(section).getByRole('table', { name: 'Unassigned reasons' })).toHaveTextContent(
      'Not enough vehicle capacity for every delivery.',
    )
    unmount()

    serve({ deliveries, fleet, optimization: optimization({ distance_m: -1500, cost_centavos: -2000, compared_runs: 1, skipped_runs: 2 }) })
    open()
    const worse = await screen.findByRole('region', { name: 'Optimization' })
    expect(
      await within(worse).findByText('Planned routes vs. the simple baseline across 1 comparable run: 1.5 km longer · ₱20.00 more expensive.'),
    ).toBeInTheDocument()
    expect(within(worse).getByText('2 runs not comparable (different stops served).')).toBeInTheDocument()
  })

  it('shows empty states with no data', async () => {
    serve(empty)
    open()

    const deliveriesSection = await screen.findByRole('region', { name: 'Deliveries' })
    expect(await within(deliveriesSection).findByText('No published routes in this period.')).toBeInTheDocument()
    expect(await within(screen.getByRole('region', { name: 'Fleet' })).findByText('No published routes in this period.')).toBeInTheDocument()
    expect(await within(screen.getByRole('region', { name: 'Optimization' })).findByText('No optimization runs in this period.')).toBeInTheDocument()
  })

  it('refetches when the range changes, and caps a custom range at 92 days', async () => {
    const seen = serve({ deliveries, fleet, optimization: optimization() })
    const { user } = open()
    await screen.findByRole('region', { name: 'Deliveries' })

    await user.selectOptions(screen.getByLabelText('Period'), 'Last 30 days')
    await waitFor(() => expect(seen).toContain(`deliveries ${shift(today, -29)}..${today}`))

    await user.selectOptions(screen.getByLabelText('Period'), 'Custom')
    const from = screen.getByLabelText('From')
    await user.clear(from)
    await user.type(from, shift(today, -92))
    expect(await screen.findByText('Pick up to 92 days.')).toBeInTheDocument()
    expect(seen).not.toContain(`deliveries ${shift(today, -92)}..${today}`)
  })
})

describe('savings copy', () => {
  it('words each figure by its own sign (shorter but more expensive)', async () => {
    serve({ deliveries, fleet, optimization: optimization({ distance_m: 5000, cost_centavos: -20_000, compared_runs: 1 }) })
    open()

    const section = await screen.findByRole('region', { name: 'Optimization' })
    expect(
      await within(section).findByText('Planned routes vs. the simple baseline across 1 comparable run: 5.0 km shorter · ₱200.00 more expensive.'),
    ).toBeInTheDocument()
    expect(within(section).queryByText(/Saved/)).not.toBeInTheDocument()
  })

  it('says "same as the baseline" instead of "saved 0 m"', async () => {
    serve({ deliveries, fleet, optimization: optimization({ distance_m: 0, duration_s: 0, cost_centavos: 0, compared_runs: 1 }) })
    open()

    const section = await screen.findByRole('region', { name: 'Optimization' })
    expect(
      await within(section).findByText('Planned routes vs. the simple baseline across 1 comparable run: same distance · same cost.'),
    ).toBeInTheDocument()
  })
})
