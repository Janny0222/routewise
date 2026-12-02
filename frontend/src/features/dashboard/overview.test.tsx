import { screen, within } from '@testing-library/react'
import { http, HttpResponse } from 'msw'
import { describe, expect, it } from 'vitest'
import { ComingSoonPage } from '@/features/placeholders/ComingSoonPage'
import { WorkspaceLayout } from '@/features/workspaces/WorkspaceLayout'
import { apiUrl, server } from '@/test/msw'
import { fixtures, meWith, renderRoutes } from '@/test/render'
import { OverviewPage } from './OverviewPage'

const ws = fixtures.workspace

const routes = [
  {
    path: '/w/:workspaceId',
    element: <WorkspaceLayout />,
    children: [
      { path: 'overview', element: <OverviewPage /> },
      {
        path: 'fleet',
        element: (
          <ComingSoonPage
            title="Fleet"
            description="Manage vehicles, capacities and drivers."
            phase="Fleet management"
          />
        ),
      },
    ],
  },
]

const week = {
  deliveries: {
    from: '2026-11-26',
    to: '2026-12-02',
    totals: { stops: 12, delivered: 9, failed: 2, pending: 1 },
    completion_rate: 0.75,
    on_time: { with_window: 0, on_time: 0 },
    by_day: [],
    failure_reasons: [],
  },
  fleet: {
    from: '2026-11-26',
    to: '2026-12-02',
    vehicles: [],
    totals: {
      vehicle_id: null,
      name: 'All vehicles',
      routes: 3,
      completed_routes: 2,
      stops: 12,
      planned_distance_m: 58_400,
      planned_duration_s: 18_000,
      avg_load_pct: 40,
      estimated_cost_centavos: 90_000,
    },
  },
}

function setup(path: string, role: 'owner' | 'viewer' | 'driver' = 'owner') {
  server.use(
    http.get(apiUrl(`/workspaces/${ws.id}`), () => HttpResponse.json({ ...ws, role })),
    http.get(apiUrl(`/workspaces/${ws.id}/reports/deliveries`), () => HttpResponse.json(week.deliveries)),
    http.get(apiUrl(`/workspaces/${ws.id}/reports/fleet`), () => HttpResponse.json(week.fleet)),
  )
  return renderRoutes(routes, {
    initialEntries: [path],
    me: meWith([{ workspace_id: ws.id, workspace_name: ws.name, role }]),
  })
}

describe('OverviewPage', () => {
  it('greets the user by first name', async () => {
    setup(`/w/${ws.id}/overview`)

    expect(await screen.findByRole('heading', { level: 1, name: /, Jan$/ })).toBeInTheDocument()
  })

  it('shows real workspace facts', async () => {
    setup(`/w/${ws.id}/overview`)

    const facts = await screen.findByRole('region', { name: 'Workspace' })
    expect(within(facts).getByText('Asia/Manila')).toBeInTheDocument()
    expect(within(facts).getByText('Owner')).toBeInTheDocument()
    expect(within(facts).getByText('PHP')).toBeInTheDocument()
  })

  it('lists setup steps honestly, with only working steps clickable', async () => {
    setup(`/w/${ws.id}/overview`)

    const steps = await screen.findByRole('list', { name: 'Setup steps' })
    const items = within(steps).getAllByRole('listitem')
    expect(items).toHaveLength(5)
    expect(within(items[0]).getByRole('link', { name: 'Invite your team' })).toHaveAttribute(
      'href',
      `/w/${ws.id}/settings/members`,
    )
    const links: [number, string, string][] = [
      [1, 'Add your depot', 'fleet/depots'],
      [2, 'Add vehicles', 'fleet/vehicles'],
      [3, 'Import deliveries', 'deliveries'],
      [4, 'Plan your first route', 'planner'],
    ]
    for (const [index, name, path] of links) {
      expect(within(items[index]).getByRole('link', { name })).toHaveAttribute('href', `/w/${ws.id}/${path}`)
    }
    expect(screen.queryByText('Coming soon')).not.toBeInTheDocument()
    expect(screen.queryByText(/arrives in the next update/)).not.toBeInTheDocument()
  })

  it('shows the last 7 days from real records', async () => {
    setup(`/w/${ws.id}/overview`, 'viewer')

    const strip = await screen.findByRole('region', { name: 'Last 7 days' })
    expect(await within(strip).findByText('9')).toBeInTheDocument()
    expect(within(strip).getByText('2')).toBeInTheDocument()
    expect(within(strip).getByText('75%')).toBeInTheDocument()
    expect(within(strip).getByText('58.4 km')).toBeInTheDocument()
    expect(within(strip).getByText('Planned km')).toBeInTheDocument()
    expect(within(strip).getByRole('link', { name: 'Open reports' })).toHaveAttribute('href', `/w/${ws.id}/reports`)
  })

  it('leaves the last 7 days out for drivers', async () => {
    setup(`/w/${ws.id}/overview`, 'driver')

    await screen.findByRole('list', { name: 'Setup steps' })
    expect(screen.queryByRole('region', { name: 'Last 7 days' })).not.toBeInTheDocument()
  })

  it('does not offer team invites to roles that cannot invite', async () => {
    setup(`/w/${ws.id}/overview`, 'viewer')

    const steps = await screen.findByRole('list', { name: 'Setup steps' })
    expect(within(steps).queryByRole('link', { name: 'Invite your team' })).not.toBeInTheDocument()
  })
})

describe('ComingSoonPage', () => {
  it('describes what the page will do instead of showing fake data', async () => {
    setup(`/w/${ws.id}/fleet`)

    expect(await screen.findByRole('heading', { level: 1, name: 'Fleet' })).toBeInTheDocument()
    expect(screen.getByText('Manage vehicles, capacities and drivers.')).toBeInTheDocument()
  })
})
