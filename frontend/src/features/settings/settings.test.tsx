import { screen, waitFor, within } from '@testing-library/react'
import { http, HttpResponse } from 'msw'
import { describe, expect, it, vi } from 'vitest'
import { AcceptInvitationPage } from '@/features/invitations/AcceptInvitationPage'
import { WorkspaceIndex } from '@/features/workspaces/WorkspaceIndex'
import { WorkspaceLayout } from '@/features/workspaces/WorkspaceLayout'
import type { Role } from '@/lib/api/types'
import { assignableRoles } from '@/lib/permissions'
import { apiUrl, server } from '@/test/msw'
import { fixtures, meWith, renderRoutes } from '@/test/render'
import { settingsRoutes } from './routes'

const ws = fixtures.workspace
const Probe = ({ label }: { label: string }) => <p>{label}</p>

const routes = [
  {
    path: '/w/:workspaceId',
    element: <WorkspaceLayout />,
    children: [
      { index: true, element: <WorkspaceIndex /> },
      { path: 'overview', element: <Probe label="Overview page" /> },
      { path: 'my-route', element: <Probe label="My route page" /> },
      settingsRoutes,
    ],
  },
  { path: '/invitations/:token', element: <AcceptInvitationPage /> },
  { path: '/login', element: <Probe label="Login page" /> },
]

const members = [
  { user_id: fixtures.user.id, email: 'jan@example.com', full_name: 'Jan Dela Cruz', role: 'owner', joined_at: '2026-12-01T00:00:00Z' },
  { user_id: 'u-admin', email: 'ana@example.com', full_name: 'Ana Reyes', role: 'admin', joined_at: '2026-12-01T01:00:00Z' },
  { user_id: 'u-disp', email: 'ben@example.com', full_name: 'Ben Cruz', role: 'dispatcher', joined_at: '2026-12-01T02:00:00Z' },
]

function serve(role: Role) {
  server.use(
    http.get(apiUrl(`/workspaces/${ws.id}`), () => HttpResponse.json({ ...ws, role })),
    http.get(apiUrl(`/workspaces/${ws.id}/members`), () => HttpResponse.json(members)),
    http.get(apiUrl(`/workspaces/${ws.id}/invitations`), () => HttpResponse.json([])),
    http.get(apiUrl(`/workspaces/${ws.id}/settings`), () =>
      HttpResponse.json({
        fuel_price_per_l: '62.50',
        driver_hourly_cost: '100.00',
        maint_cost_per_km: '0.00',
        solver_time_limit_s: 10,
        allow_drops_default: false,
      }),
    ),
  )
}

function open(path: string, role: Role) {
  serve(role)
  return renderRoutes(routes, {
    initialEntries: [`/w/${ws.id}/settings/${path}`],
    me: meWith([{ workspace_id: ws.id, workspace_name: ws.name, role }]),
  })
}

describe('assignableRoles', () => {
  it('mirrors the backend rules', () => {
    expect(assignableRoles('owner')).toEqual(['admin', 'dispatcher', 'driver', 'viewer'])
    expect(assignableRoles('admin')).toEqual(['dispatcher', 'driver', 'viewer'])
    expect(assignableRoles('dispatcher')).toEqual([])
  })
})

describe('Members tab', () => {
  it('lists members with their roles', async () => {
    open('members', 'owner')

    const table = await screen.findByRole('table', { name: 'Members' })
    expect(within(table).getByText('Ana Reyes')).toBeInTheDocument()
    expect(within(table).getByText('ben@example.com')).toBeInTheDocument()
  })

  it('shows a copyable accept link after inviting', async () => {
    let body: unknown
    server.use(
      http.post(apiUrl(`/workspaces/${ws.id}/invitations`), async ({ request }) => {
        body = await request.json()
        return HttpResponse.json(
          {
            id: 'inv-1',
            email: 'new@example.com',
            role: 'driver',
            expires_at: '2026-12-08T00:00:00Z',
            created_at: '2026-12-01T00:00:00Z',
            accept_url: 'http://localhost:5173/invitations/tok_abc',
          },
          { status: 201 },
        )
      }),
    )
    const { user } = open('members', 'owner')
    // user-event installs its own clipboard stub on setup; spy on that one.
    const writeText = vi.spyOn(navigator.clipboard, 'writeText')

    await user.click(await screen.findByRole('button', { name: 'Invite member' }))
    const dialog = await screen.findByRole('dialog')
    await user.type(within(dialog).getByLabelText('Email'), 'new@example.com')
    await user.selectOptions(within(dialog).getByLabelText('Role'), 'driver')
    await user.click(within(dialog).getByRole('button', { name: 'Create invitation' }))

    expect(await within(dialog).findByDisplayValue('http://localhost:5173/invitations/tok_abc')).toBeInTheDocument()
    expect(body).toEqual({ email: 'new@example.com', role: 'driver' })
    await user.click(within(dialog).getByRole('button', { name: 'Copy link' }))
    expect(writeText).toHaveBeenCalledWith('http://localhost:5173/invitations/tok_abc')
  })

  it('offers admins only the roles they can grant', async () => {
    const { user } = open('members', 'admin')

    await user.click(await screen.findByRole('button', { name: 'Invite member' }))
    const options = within(await screen.findByLabelText('Role')).getAllByRole('option')

    expect(options.map((o) => o.getAttribute('value'))).toEqual(['dispatcher', 'driver', 'viewer'])
  })

  it('hides invite and role controls from viewers', async () => {
    open('members', 'viewer')

    await screen.findByRole('table', { name: 'Members' })
    expect(screen.queryByRole('button', { name: 'Invite member' })).not.toBeInTheDocument()
    expect(screen.queryByRole('combobox')).not.toBeInTheDocument()
  })
})

describe('General tab', () => {
  it('is read-only for viewers', async () => {
    open('general', 'viewer')

    expect(await screen.findByLabelText('Workspace name')).toBeDisabled()
    expect(screen.queryByRole('button', { name: 'Save changes' })).not.toBeInTheDocument()
  })
})

describe('Costs tab', () => {
  it('saves cost settings', async () => {
    let body: unknown
    server.use(
      http.patch(apiUrl(`/workspaces/${ws.id}/settings`), async ({ request }) => {
        body = await request.json()
        return HttpResponse.json({
          fuel_price_per_l: '70.25',
          driver_hourly_cost: '100.00',
          maint_cost_per_km: '0.00',
          solver_time_limit_s: 10,
          allow_drops_default: false,
        })
      }),
    )
    const { user } = open('costs', 'owner')

    const fuel = await screen.findByLabelText('Fuel price per liter')
    await user.clear(fuel)
    await user.type(fuel, '70.25')
    await user.click(screen.getByRole('button', { name: 'Save changes' }))

    await waitFor(() => expect(body).toMatchObject({ fuel_price_per_l: '70.25' }))
    expect(await screen.findByText('Cost settings saved.')).toBeInTheDocument()
  })

  it('rejects a solver time limit above 60 seconds', async () => {
    const { user } = open('costs', 'owner')

    const limit = await screen.findByLabelText('Solver time limit')
    await user.clear(limit)
    await user.type(limit, '61')
    await user.click(screen.getByRole('button', { name: 'Save changes' }))

    expect(await screen.findByText('Use 1 to 60 seconds.')).toBeInTheDocument()
  })
})

describe('AcceptInvitationPage', () => {
  it('asks signed-out visitors to sign in and come back', async () => {
    renderRoutes(routes, { initialEntries: ['/invitations/tok_abc'], me: null })

    const signIn = await screen.findByRole('link', { name: 'Sign in to accept' })
    expect(signIn).toHaveAttribute('href', `/login?next=${encodeURIComponent('/invitations/tok_abc')}`)
    expect(screen.getByRole('link', { name: 'Create an account' })).toHaveAttribute(
      'href',
      `/register?next=${encodeURIComponent('/invitations/tok_abc')}`,
    )
  })

  it('joins the workspace and opens it', async () => {
    serve('dispatcher')
    server.use(
      http.post(apiUrl('/invitations/tok_abc/accept'), () => HttpResponse.json({ ...ws, role: 'dispatcher' })),
      http.get(apiUrl('/auth/me'), () =>
        HttpResponse.json(meWith([{ workspace_id: ws.id, workspace_name: ws.name, role: 'dispatcher' }])),
      ),
    )
    const { user, router } = renderRoutes(routes, { initialEntries: ['/invitations/tok_abc'], me: meWith([]) })

    await user.click(await screen.findByRole('button', { name: 'Accept invitation' }))

    await waitFor(() => expect(router.state.location.pathname).toBe(`/w/${ws.id}/overview`))
  })

  it('takes a driver who joins straight to My route', async () => {
    serve('driver')
    server.use(
      http.post(apiUrl('/invitations/tok_abc/accept'), () => HttpResponse.json({ ...ws, role: 'driver' })),
      http.get(apiUrl('/auth/me'), () =>
        HttpResponse.json(meWith([{ workspace_id: ws.id, workspace_name: ws.name, role: 'driver' }])),
      ),
    )
    const { user, router } = renderRoutes(routes, { initialEntries: ['/invitations/tok_abc'], me: meWith([]) })

    await user.click(await screen.findByRole('button', { name: 'Accept invitation' }))

    await waitFor(() => expect(router.state.location.pathname).toBe(`/w/${ws.id}/my-route`))
  })

  it('explains an email mismatch', async () => {
    server.use(
      http.post(apiUrl('/invitations/tok_abc/accept'), () =>
        HttpResponse.json(
          {
            error: {
              code: 'INVITATION_EMAIL_MISMATCH',
              message: 'This invitation was sent to a different email address.',
              details: {},
              request_id: 'r',
            },
          },
          { status: 403 },
        ),
      ),
    )
    const { user } = renderRoutes(routes, { initialEntries: ['/invitations/tok_abc'], me: meWith([]) })

    await user.click(await screen.findByRole('button', { name: 'Accept invitation' }))

    expect(await screen.findByRole('alert')).toHaveTextContent('sent to a different email address')
    expect(screen.getByText(/signed in as jan@example.com/i)).toBeInTheDocument()
  })
})

describe('Usage tab', () => {
  function serveUsage(today: { status: string; workspace_used: number; workspace_budget: number }[]) {
    server.use(
      http.get(apiUrl(`/workspaces/${ws.id}/usage`), () =>
        HttpResponse.json({
          from: '2026-11-26',
          to: '2026-12-02',
          days: [
            { day: '2026-12-02', provider: 'ors', endpoint: 'matrix', requests: 80, cache_hits: 12, errors: 1, rate_limited: 0 },
          ],
          today: today.map((t, i) => ({
            provider: 'ors',
            endpoint: ['matrix', 'directions', 'search'][i],
            global_used: t.workspace_used,
            global_budget: 1000,
            ...t,
          })),
        }),
      ),
    )
  }

  it("shows today's use against the budget, with warnings", async () => {
    serveUsage([
      { status: 'warning', workspace_used: 80, workspace_budget: 100 },
      { status: 'exhausted', workspace_used: 400, workspace_budget: 400 },
      { status: 'ok', workspace_used: 3, workspace_budget: 200 },
    ])
    open('usage', 'dispatcher')

    const meters = await screen.findByRole('list', { name: 'Today’s provider budgets' })
    expect(within(meters).getByText('80 of 100 today')).toBeInTheDocument()
    expect(within(meters).getByText('Close to today’s limit.')).toBeInTheDocument()
    expect(
      within(meters).getByText('Today’s limit is used up — new requests fall back or wait until midnight UTC.'),
    ).toBeInTheDocument()
    expect(within(meters).getByText('3 of 200 today')).toBeInTheDocument()
    expect(within(meters).getAllByText('All workspaces: 8% of the shared daily budget')).toHaveLength(1)
    expect(within(meters).queryByText(/of 1000/)).not.toBeInTheDocument()
    const table = screen.getByRole('table', { name: 'Daily provider calls' })
    expect(within(table).getByText('Road distances (matrix)')).toBeInTheDocument()
    expect(within(table).getByText('80')).toBeInTheDocument()
    expect(screen.getByText('Days are UTC — provider quotas reset at midnight UTC.')).toBeInTheDocument()
  })

  it('is hidden from viewers', async () => {
    open('general', 'viewer')

    const nav = await screen.findByRole('navigation', { name: 'Settings sections' })
    expect(within(nav).queryByRole('link', { name: 'Usage' })).not.toBeInTheDocument()
  })

  it('is listed for dispatchers', async () => {
    open('general', 'dispatcher')

    const nav = await screen.findByRole('navigation', { name: 'Settings sections' })
    expect(within(nav).getByRole('link', { name: 'Usage' })).toBeInTheDocument()
  })
})
