/** Regression tests for findings from the Phase 3 final review. */
import { screen, waitFor } from '@testing-library/react'
import { http, HttpResponse } from 'msw'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { AcceptInvitationPage } from '@/features/invitations/AcceptInvitationPage'
import { WorkspaceLayout } from '@/features/workspaces/WorkspaceLayout'
import { api, setUnauthorizedHandler } from '@/lib/api/client'
import type { ApiError } from '@/lib/api/errors'
import { safeNext } from '@/lib/safe-redirect'
import { RootErrorBoundary } from '@/RootErrorBoundary'
import { apiUrl, server } from '@/test/msw'
import { fixtures, meWith, renderRoutes } from '@/test/render'

const Probe = ({ label }: { label: string }) => <p>{label}</p>
afterEach(() => setUnauthorizedHandler(() => {}))

// --- #1: control characters in `next` must not survive ------------------------------
describe('safeNext hardening', () => {
  it.each(['/\t/evil.com', '/\n/evil.com', '/%09/evil.com', '/%0A/evil.com', '/%5Cevil.com', '/\u0000x'])(
    'rejects %j',
    (value) => {
      expect(safeNext(value, '/home')).toBe('/home')
    },
  )

  it('keeps query and hash on a same-site path', () => {
    expect(safeNext('/w/1/settings/members?x=1#top')).toBe('/w/1/settings/members?x=1#top')
  })
})

// --- #2: crashes and failed chunk loads get a recoverable screen -------------------
describe('RootErrorBoundary', () => {
  it('offers a reload when a page chunk fails to load (e.g. after a deploy)', async () => {
    vi.spyOn(console, 'error').mockImplementation(() => {})
    renderRoutes(
      [
        {
          path: '/',
          errorElement: <RootErrorBoundary />,
          lazy: async () => {
            throw new TypeError('Failed to fetch dynamically imported module: /assets/Settings-old.js')
          },
        },
      ],
      { me: meWith() },
    )

    expect(await screen.findByRole('heading', { name: 'RouteWise was updated' })).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Reload' })).toBeInTheDocument()
  })

  it('shows a friendly message instead of a stack trace on a crash', async () => {
    vi.spyOn(console, 'error').mockImplementation(() => {})
    const Boom = () => {
      throw new Error('kaboom internals')
    }
    renderRoutes([{ path: '/', errorElement: <RootErrorBoundary />, element: <Boom /> }], {
      me: meWith(),
    })

    expect(await screen.findByRole('heading', { name: 'Something went wrong' })).toBeInTheDocument()
    expect(screen.queryByText(/kaboom internals/)).not.toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'Go to start' })).toHaveAttribute('href', '/')
  })
})

// --- #3: a refresh that fails for network/server reasons is not a sign-out ---------
describe('refresh failures', () => {
  it('keeps the session when refresh fails because the network is down', async () => {
    const onUnauthorized = vi.fn()
    setUnauthorizedHandler(onUnauthorized)
    server.use(
      http.post(apiUrl('/auth/refresh'), () => HttpResponse.error()),
      http.get(apiUrl('/workspaces/x'), () =>
        HttpResponse.json({ error: { code: 'TOKEN_EXPIRED', message: 'expired', details: {}, request_id: 'r' } }, { status: 401 }),
      ),
    )

    const error = (await api.get('/workspaces/x').catch((e: unknown) => e)) as ApiError

    expect(onUnauthorized).not.toHaveBeenCalled()
    expect(error.code).toBe('NETWORK_ERROR')
  })

  it('keeps the session when refresh hits a server error', async () => {
    const onUnauthorized = vi.fn()
    setUnauthorizedHandler(onUnauthorized)
    server.use(
      http.post(apiUrl('/auth/refresh'), () => new HttpResponse(null, { status: 503 })),
      http.get(apiUrl('/workspaces/x'), () =>
        HttpResponse.json({ error: { code: 'TOKEN_EXPIRED', message: 'expired', details: {}, request_id: 'r' } }, { status: 401 }),
      ),
    )

    await api.get('/workspaces/x').catch(() => {})

    expect(onUnauthorized).not.toHaveBeenCalled()
  })
})

// --- #4: signing out from an invitation mismatch keeps the invitation --------------
describe('invitation mismatch sign-out', () => {
  it('returns to the invitation after signing in as the right account', async () => {
    server.use(
      http.post(apiUrl('/invitations/tok_abc/accept'), () =>
        HttpResponse.json(
          { error: { code: 'INVITATION_EMAIL_MISMATCH', message: 'This invitation was sent to a different email address.', details: {}, request_id: 'r' } },
          { status: 403 },
        ),
      ),
      http.post(apiUrl('/auth/logout'), () => new HttpResponse(null, { status: 204 })),
    )
    const { user, router } = renderRoutes(
      [
        { path: '/invitations/:token', element: <AcceptInvitationPage /> },
        { path: '/login', element: <Probe label="Login page" /> },
      ],
      { initialEntries: ['/invitations/tok_abc'], me: meWith([]) },
    )

    await user.click(await screen.findByRole('button', { name: 'Accept invitation' }))
    await user.click(await screen.findByRole('button', { name: 'Sign out' }))

    await waitFor(() => expect(router.state.location.pathname).toBe('/login'))
    expect(router.state.location.search).toBe(`?next=${encodeURIComponent('/invitations/tok_abc')}`)
  })
})

// --- re-graded minor: a failed sign-out must not pretend to have worked ------------
describe('failed sign-out', () => {
  it('stays signed in and says so when the server cannot be reached', async () => {
    const ws = fixtures.workspace
    server.use(
      http.get(apiUrl(`/workspaces/${ws.id}`), () => HttpResponse.json(ws)),
      http.post(apiUrl('/auth/logout'), () => HttpResponse.error()),
    )
    const { user, router, queryClient } = renderRoutes(
      [
        {
          path: '/w/:workspaceId',
          element: <WorkspaceLayout />,
          children: [{ path: 'overview', element: <Probe label="Overview page" /> }],
        },
        { path: '/login', element: <Probe label="Login page" /> },
      ],
      {
        initialEntries: [`/w/${ws.id}/overview`],
        me: meWith([{ workspace_id: ws.id, workspace_name: ws.name, role: 'owner' }]),
      },
    )

    await user.click(await screen.findByRole('button', { name: 'Account menu' }))
    await user.click(await screen.findByRole('menuitem', { name: 'Sign out' }))

    expect(await screen.findByText("Couldn't sign out. Check your connection and try again.")).toBeInTheDocument()
    expect(router.state.location.pathname).toBe(`/w/${ws.id}/overview`)
    expect(queryClient.getQueryData(['me'])).not.toBeNull()
  })
})
