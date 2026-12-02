import { screen, waitFor, within } from '@testing-library/react'
import { http, HttpResponse } from 'msw'
import { describe, expect, it } from 'vitest'
import { useUiStore } from '@/stores/ui'
import { apiUrl, server } from '@/test/msw'
import { fixtures, meWith, renderRoutes } from '@/test/render'
import { RequireAuth } from '@/features/auth/RequireAuth'
import { OnboardingPage } from './pages/OnboardingPage'
import { WorkspaceHome } from './pages/WorkspaceHome'
import { WorkspaceLayout } from './WorkspaceLayout'

const ws = fixtures.workspace
const other = { ...ws, id: '01a21684-aaaa-7ebe-9025-937d2b8514f2', name: 'Bayside Freight' }
const membership = (w: typeof ws) => ({
  workspace_id: w.id,
  workspace_name: w.name,
  role: w.role,
})

const Probe = ({ label }: { label: string }) => <p>{label}</p>

const routes = [
  { path: '/', element: <WorkspaceHome /> },
  { path: '/onboarding', element: <OnboardingPage /> },
  {
    path: '/w/:workspaceId',
    element: <WorkspaceLayout />,
    children: [
      { path: 'overview', element: <Probe label="Overview page" /> },
      { path: 'fleet', element: <Probe label="Fleet page" /> },
    ],
  },
]

const serveWorkspace = (...items: (typeof ws)[]) =>
  server.use(
    http.get(apiUrl('/workspaces/:id'), ({ params }) => {
      const found = items.find((w) => w.id === params.id)
      return found
        ? HttpResponse.json(found)
        : HttpResponse.json(
            { error: { code: 'NOT_FOUND', message: 'Workspace not found.', details: {}, request_id: 'r' } },
            { status: 404 },
          )
    }),
  )

describe('WorkspaceHome', () => {
  it('sends users without a workspace to onboarding', async () => {
    const { router } = renderRoutes(routes, { me: meWith([]) })

    await waitFor(() => expect(router.state.location.pathname).toBe('/onboarding'))
  })

  it('opens the last workspace when the user is still a member', async () => {
    useUiStore.setState({ lastWorkspaceId: other.id })
    serveWorkspace(ws, other)
    const { router } = renderRoutes(routes, { me: meWith([membership(ws), membership(other)]) })

    await waitFor(() => expect(router.state.location.pathname).toBe(`/w/${other.id}/overview`))
  })

  it('falls back to the first workspace when the last one is gone', async () => {
    useUiStore.setState({ lastWorkspaceId: 'gone' })
    serveWorkspace(ws)
    const { router } = renderRoutes(routes, { me: meWith([membership(ws)]) })

    await waitFor(() => expect(router.state.location.pathname).toBe(`/w/${ws.id}/overview`))
  })
})

describe('WorkspaceLayout', () => {
  it('explains when a workspace is not available and offers a way back', async () => {
    serveWorkspace(ws)
    renderRoutes(routes, {
      initialEntries: ['/w/01a21684-dead-7ebe-9025-937d2b8514f2/overview'],
      me: meWith([membership(ws)]),
    })

    expect(await screen.findByRole('heading', { name: "This workspace isn't available" })).toBeInTheDocument()
    // The workspace index sends each member to their own home (drivers: My route).
    expect(screen.getByRole('link', { name: `Open ${ws.name}` })).toHaveAttribute('href', `/w/${ws.id}`)
  })

  it('marks the current page in the top navigation', async () => {
    serveWorkspace(ws)
    renderRoutes(routes, { initialEntries: [`/w/${ws.id}/fleet`], me: meWith([membership(ws)]) })

    const nav = await screen.findByRole('navigation', { name: 'Main' })
    expect(within(nav).getByRole('link', { name: 'Fleet' })).toHaveAttribute('aria-current', 'page')
    expect(within(nav).getByRole('link', { name: 'Overview' })).not.toHaveAttribute('aria-current')
  })

  it('remembers the workspace for next time', async () => {
    serveWorkspace(ws)
    renderRoutes(routes, { initialEntries: [`/w/${ws.id}/overview`], me: meWith([membership(ws)]) })

    await screen.findByText('Overview page')
    expect(useUiStore.getState().lastWorkspaceId).toBe(ws.id)
  })

  it('switches to dark mode from the theme toggle', async () => {
    useUiStore.setState({ theme: 'light' })
    serveWorkspace(ws)
    const { user } = renderRoutes(routes, {
      initialEntries: [`/w/${ws.id}/overview`],
      me: meWith([membership(ws)]),
    })

    await user.click(await screen.findByRole('button', { name: 'Switch to dark mode' }))

    expect(document.documentElement).toHaveClass('dark')
  })
})

describe('OnboardingPage', () => {
  it('creates the first workspace and opens it', async () => {
    let body: unknown
    server.use(
      http.post(apiUrl('/workspaces'), async ({ request }) => {
        body = await request.json()
        return HttpResponse.json(ws, { status: 201 })
      }),
      http.get(apiUrl('/auth/me'), () => HttpResponse.json(meWith([membership(ws)]))),
    )
    serveWorkspace(ws)
    const { user, router } = renderRoutes(routes, { initialEntries: ['/onboarding'], me: meWith([]) })

    await user.type(screen.getByLabelText('Workspace name'), 'MetroSwift Logistics')
    await user.click(screen.getByRole('button', { name: 'Create workspace' }))

    await waitFor(() => expect(router.state.location.pathname).toBe(`/w/${ws.id}/overview`))
    expect(body).toEqual({ name: 'MetroSwift Logistics', timezone: 'Asia/Manila', currency: 'PHP' })
  })

  it('requires a name', async () => {
    const { user } = renderRoutes(routes, { initialEntries: ['/onboarding'], me: meWith([]) })

    await user.click(screen.getByRole('button', { name: 'Create workspace' }))

    expect(await screen.findByText('Give your workspace a name.')).toBeInTheDocument()
  })
})

describe('Sign out', () => {
  it('lands on the sign-in page without pointing back at the old workspace', async () => {
    serveWorkspace(ws)
    server.use(http.post(apiUrl('/auth/logout'), () => new HttpResponse(null, { status: 204 })))
    const signedInRoutes = [
      { path: '/login', element: <Probe label="Login page" /> },
      { element: <RequireAuth />, children: routes },
    ]
    const { user, router } = renderRoutes(signedInRoutes, {
      initialEntries: [`/w/${ws.id}/overview`],
      me: meWith([membership(ws)]),
    })

    await user.click(await screen.findByRole('button', { name: 'Account menu' }))
    await user.click(await screen.findByRole('menuitem', { name: 'Sign out' }))

    await waitFor(() => expect(router.state.location.pathname).toBe('/login'))
    expect(router.state.location.search).toBe('')
  })
})
