import { screen, waitFor, within } from '@testing-library/react'
import { http, HttpResponse } from 'msw'
import { afterEach, beforeEach, describe, expect, it } from 'vitest'
import { RequireAuth } from '@/features/auth/RequireAuth'
import { LoginPage } from '@/features/auth/pages/LoginPage'
import { LastWeek } from '@/features/dashboard/LastWeek'
import { DeliveriesSection, FleetSection } from '@/features/reports/Sections'
import { MembersTab } from '@/features/settings/MembersTab'
import { WorkspaceLayout } from '@/features/workspaces/WorkspaceLayout'
import type { Me } from '@/lib/api/types'
import { useUiStore } from '@/stores/ui'
import { apiUrl, server } from '@/test/msw'
import { fixtures, renderRoutes } from '@/test/render'
import { demoTimings } from './api'
import { DemoStartPage } from './DemoStartPage'
import { SAMPLE_TOOLTIP } from './SampleBadge'

const ws = { ...fixtures.workspace, demo_expires_at: '2026-12-11T03:00:00Z' }
const guest = { ...fixtures.user, full_name: 'Demo visitor', email: 'guest-1@demo.routewise.invalid', is_guest: true }
const membership = (role: 'owner' | 'driver') => ({
  workspace_id: ws.id,
  workspace_name: ws.name,
  role,
  demo_expires_at: ws.demo_expires_at,
})
const asGuest = (role: 'owner' | 'driver' = 'owner'): Me => ({ user: guest, memberships: [membership(role)] })

const workspaceRoutes = [
  {
    path: '/w/:workspaceId',
    element: <WorkspaceLayout />,
    children: [
      { path: 'overview', element: <p>Overview page</p> },
      { path: 'my-route', element: <p>My route page</p> },
      { path: 'settings/members', element: <MembersTab /> },
    ],
  },
]
const startRoutes = [
  {
    path: '/demo',
    element: <DemoStartPage />,
  },
  ...workspaceRoutes,
]

const deliveriesReport = (includesSample: boolean) => ({
  from: '2026-11-26',
  to: '2026-12-02',
  totals: { stops: 12, delivered: 9, failed: 2, pending: 1 },
  completion_rate: 0.75,
  on_time: { with_window: 0, on_time: 0 },
  by_day: [],
  failure_reasons: [],
  includes_sample: includesSample,
})
const fleetReport = {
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
}

const saved = { ...demoTimings }
beforeEach(() => {
  Object.assign(demoTimings, { pollMs: 5, giveUpMs: 60, maxPreparingWaitMs: 5, preparingGiveUpMs: 10_000 })
  useUiStore.setState({ signedOut: false, demoExpired: false })
})
afterEach(() => {
  Object.assign(demoTimings, saved)
})

function workspaceHandlers(role: () => 'owner' | 'driver' = () => 'owner') {
  return [
    http.get(apiUrl(`/workspaces/${ws.id}`), () => HttpResponse.json({ ...ws, role: role() })),
    http.get(apiUrl(`/workspaces/${ws.id}/members`), () => HttpResponse.json([])),
  ]
}

describe('/demo start', () => {
  it('wakes the server then starts the demo', async () => {
    demoTimings.giveUpMs = 10_000
    let health = 0
    server.use(
      http.get(apiUrl('/demo/health'), () => {
        health += 1
        return health <= 2
          ? HttpResponse.json({ error: { code: 'BACKEND_UNREACHABLE', message: 'down' } }, { status: 502 })
          : HttpResponse.json({ status: 'ok' })
      }),
      http.post(apiUrl('/demo'), () => HttpResponse.json({ ...asGuest(), workspace_id: ws.id }, { status: 201 })),
      ...workspaceHandlers(),
    )
    const { router } = renderRoutes(startRoutes, { initialEntries: ['/demo'], me: null })

    expect(await screen.findByText('Waking the demo server…')).toBeInTheDocument()
    expect(await screen.findByText('Overview page')).toBeInTheDocument()
    expect(router.state.location.pathname).toBe(`/w/${ws.id}/overview`)
    expect(health).toBe(3)
  })

  it('posts once under StrictMode', async () => {
    let posts = 0
    server.use(
      http.get(apiUrl('/demo/health'), () => HttpResponse.json({ status: 'ok' })),
      http.post(apiUrl('/demo'), () => {
        posts += 1
        return HttpResponse.json({ ...asGuest(), workspace_id: ws.id }, { status: 201 })
      }),
      ...workspaceHandlers(),
    )
    renderRoutes(startRoutes, { initialEntries: ['/demo'], me: null, strict: true })

    expect(await screen.findByText('Overview page')).toBeInTheDocument()
    expect(posts).toBe(1)
  })

  it.each([
    ['owner', 'overview', 'Overview page'],
    ['driver', 'my-route', 'My route page'],
  ] as const)('reopens a live sandbox as the %s without starting another', async (role, page, text) => {
    let posts = 0
    server.use(
      http.post(apiUrl('/demo'), () => {
        posts += 1
        return HttpResponse.json({ ...asGuest(), workspace_id: ws.id }, { status: 201 })
      }),
      ...workspaceHandlers(() => role),
    )
    const { router } = renderRoutes(startRoutes, { initialEntries: ['/demo'], me: asGuest(role) })

    expect(await screen.findByText(text)).toBeInTheDocument()
    expect(router.state.location.pathname).toBe(`/w/${ws.id}/${page}`)
    expect(posts).toBe(0)
  })

  it('shows preparing while the template builds', async () => {
    demoTimings.maxPreparingWaitMs = 300
    let posts = 0
    server.use(
      http.get(apiUrl('/demo/health'), () => HttpResponse.json({ status: 'ok' })),
      http.post(apiUrl('/demo'), () => {
        posts += 1
        return posts === 1
          ? HttpResponse.json(
              { error: { code: 'DEMO_PREPARING', message: 'Preparing', details: { retry_after_s: 10 } } },
              { status: 503 },
            )
          : HttpResponse.json({ ...asGuest(), workspace_id: ws.id }, { status: 201 })
      }),
      ...workspaceHandlers(),
    )
    renderRoutes(startRoutes, { initialEntries: ['/demo'], me: null })

    expect(await screen.findByText('Preparing the demo company…')).toBeInTheDocument()
    expect(await screen.findByText('Overview page')).toBeInTheDocument()
  })

  it('stops waiting when the demo company never becomes ready', async () => {
    Object.assign(demoTimings, { maxPreparingWaitMs: 5, preparingGiveUpMs: 60 })
    server.use(
      http.get(apiUrl('/demo/health'), () => HttpResponse.json({ status: 'ok' })),
      http.post(apiUrl('/demo'), () =>
        HttpResponse.json(
          { error: { code: 'DEMO_PREPARING', message: 'Preparing', details: { retry_after_s: 10 } } },
          { status: 503 },
        ),
      ),
    )
    renderRoutes(startRoutes, { initialEntries: ['/demo'], me: null })

    expect(await screen.findByText('The demo is temporarily unavailable.')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Retry' })).toBeInTheDocument()
  })

  it('says when the demo is busy, with a retry', async () => {
    server.use(
      http.get(apiUrl('/demo/health'), () => HttpResponse.json({ status: 'ok' })),
      http.post(apiUrl('/demo'), () =>
        HttpResponse.json({ error: { code: 'DEMO_BUSY', message: 'Busy' } }, { status: 503 }),
      ),
    )
    renderRoutes(startRoutes, { initialEntries: ['/demo'], me: null })

    expect(
      await screen.findByText('The demo is busy right now. Try again in a few minutes.'),
    ).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Retry' })).toBeInTheDocument()
  })

  it('gives up when the server does not wake', async () => {
    let posts = 0
    server.use(
      http.get(apiUrl('/demo/health'), () =>
        HttpResponse.json({ error: { code: 'BACKEND_UNREACHABLE', message: 'down' } }, { status: 502 }),
      ),
      http.post(apiUrl('/demo'), () => {
        posts += 1
        return HttpResponse.json({}, { status: 500 })
      }),
    )
    renderRoutes(startRoutes, { initialEntries: ['/demo'], me: null })

    expect(await screen.findByText("The demo server didn't wake up.")).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Retry' })).toBeInTheDocument()
    expect(posts).toBe(0)
  })
})

describe('demo banner', () => {
  it('shows the reset date and switches to the driver and back', async () => {
    let role: 'owner' | 'driver' = 'owner'
    let switches = 0
    server.use(
      ...workspaceHandlers(() => role),
      http.post(apiUrl('/demo/switch'), () => {
        switches += 1
        role = role === 'owner' ? 'driver' : 'owner'
        return HttpResponse.json(asGuest(role))
      }),
    )
    const { user, router } = renderRoutes(workspaceRoutes, {
      initialEntries: [`/w/${ws.id}/overview`],
      me: asGuest('owner'),
    })

    const banner = await screen.findByRole('region', { name: 'Demo' })
    expect(banner).toHaveTextContent('Demo workspace: MetroSwift is a sample company. Resets Dec 11.')

    await user.click(within(banner).getByRole('button', { name: 'Switch to driver' }))

    expect(await screen.findByText('My route page')).toBeInTheDocument()
    expect(router.state.location.pathname).toBe(`/w/${ws.id}/my-route`)
    const driverBanner = await screen.findByText(/Viewing as driver/)
    expect(driverBanner).toHaveTextContent('Viewing as driver · MetroSwift is a sample company. · Switch back')

    await user.click(screen.getByRole('button', { name: 'Switch back' }))

    expect(await screen.findByText('Overview page')).toBeInTheDocument()
    expect(switches).toBe(2)
  })

  it('is absent on a regular workspace', async () => {
    server.use(http.get(apiUrl(`/workspaces/${ws.id}`), () => HttpResponse.json({ ...fixtures.workspace })))
    renderRoutes(workspaceRoutes, {
      initialEntries: [`/w/${ws.id}/overview`],
      me: { user: fixtures.user, memberships: [{ workspace_id: ws.id, workspace_name: ws.name, role: 'owner' }] },
    })

    expect(await screen.findByText('Overview page')).toBeInTheDocument()
    expect(screen.queryByRole('region', { name: 'Demo' })).not.toBeInTheDocument()
  })
})

describe('sample labels', () => {
  const range = { from: '2026-11-26', to: '2026-12-02' }
  const labelled = [
    { path: '/deliveries', element: <DeliveriesSection workspaceId={ws.id} range={range} currency="PHP" /> },
    { path: '/week', element: <LastWeek workspace={{ ...ws, role: 'owner' }} /> },
  ]

  it.each([true, false])('badges sample history only when the report includes it (%s)', async (sample) => {
    server.use(
      http.get(apiUrl(`/workspaces/${ws.id}/reports/deliveries`), () => HttpResponse.json(deliveriesReport(sample))),
      http.get(apiUrl(`/workspaces/${ws.id}/reports/fleet`), () => HttpResponse.json(fleetReport)),
    )
    for (const path of ['/deliveries', '/week']) {
      const { unmount } = renderRoutes(labelled, { initialEntries: [path], me: asGuest() })
      expect((await screen.findAllByText('Delivered')).length).toBeGreaterThan(0)
      expect(screen.queryAllByText('Includes sample history')).toHaveLength(sample ? 1 : 0)
      unmount()
    }
  })

  it.each([true, false])('badges the fleet report only when it includes sample outcomes (%s)', async (sample) => {
    server.use(
      http.get(apiUrl(`/workspaces/${ws.id}/reports/fleet`), () =>
        HttpResponse.json({
          ...fleetReport,
          vehicles: [{ ...fleetReport.totals, vehicle_id: 'v1', name: 'Van 1' }],
          includes_sample: sample,
        }),
      ),
    )
    renderRoutes([{ path: '/fleet', element: <FleetSection workspaceId={ws.id} range={range} currency="PHP" /> }], {
      initialEntries: ['/fleet'],
      me: asGuest(),
    })

    expect(await screen.findByText('Van 1')).toBeInTheDocument()
    expect(screen.queryAllByText('Includes sample history')).toHaveLength(sample ? 1 : 0)
  })

  it("says today's first outcomes are generated too", () => {
    expect(SAMPLE_TOOLTIP).toBe(
      "Delivery outcomes in this demo were generated, including today's first stops; routes were optimized by OR-Tools.",
    )
  })
})

describe('guests', () => {
  it('hide account actions', async () => {
    server.use(...workspaceHandlers())
    const { user } = renderRoutes(workspaceRoutes, {
      initialEntries: [`/w/${ws.id}/settings/members`],
      me: asGuest('owner'),
    })

    expect(await screen.findByRole('heading', { name: 'Members' })).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: /Invite/ })).not.toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: /Switch workspace/ }))
    expect(await screen.findByRole('menuitem', { name: /Workspace settings/ })).toBeInTheDocument()
    expect(screen.queryByRole('menuitem', { name: /Create workspace/ })).not.toBeInTheDocument()
  })
})

describe('sign-in page', () => {
  const authRoutes = [
    { path: '/login', element: <LoginPage /> },
    { element: <RequireAuth />, children: [{ path: '/w/:id', element: <p>Inside</p> }] },
  ]

  it('offers the demo', async () => {
    renderRoutes(authRoutes, { initialEntries: ['/login'], me: null })

    expect(await screen.findByRole('link', { name: 'Try the demo' })).toHaveAttribute('href', '/demo')
  })

  it('says an expired demo expired', async () => {
    renderRoutes(authRoutes, { initialEntries: ['/login?expired=demo'], me: null })

    expect(await screen.findByText(/Your demo expired\./)).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'Start a new one.' })).toHaveAttribute('href', '/demo')
  })

  it('sends a guest whose session ended to the expired message', async () => {
    useUiStore.setState({ demoExpired: true })
    const { router } = renderRoutes(authRoutes, { initialEntries: [`/w/${ws.id}`], me: null })

    await waitFor(() => expect(router.state.location.search).toBe('?expired=demo'))
    expect(await screen.findByText(/Your demo expired\./)).toBeInTheDocument()
  })
})
