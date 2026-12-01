import { screen, waitFor } from '@testing-library/react'
import { http, HttpResponse } from 'msw'
import { describe, expect, it } from 'vitest'
import { apiUrl, server } from '@/test/msw'
import { fixtures, meWith, renderRoutes } from '@/test/render'
import { LoginPage } from './pages/LoginPage'
import { RegisterPage } from './pages/RegisterPage'
import { ResetPasswordPage } from './pages/ResetPasswordPage'
import { RequireAuth } from './RequireAuth'

const Probe = ({ label }: { label: string }) => <p>{label}</p>

const routes = [
  { path: '/login', element: <LoginPage /> },
  { path: '/register', element: <RegisterPage /> },
  { path: '/reset-password', element: <ResetPasswordPage /> },
  {
    element: <RequireAuth />,
    children: [{ path: '/w/:id/overview', element: <Probe label="Overview page" /> }],
  },
  { path: '/', element: <Probe label="Home" /> },
]

const error = (status: number, code: string, message: string, details = {}) =>
  HttpResponse.json({ error: { code, message, details, request_id: 'r' } }, { status })

describe('LoginPage', () => {
  it('shows field errors on an empty submit', async () => {
    const { user } = renderRoutes(routes, { initialEntries: ['/login'], me: null })

    await user.click(screen.getByRole('button', { name: 'Sign in' }))

    expect(await screen.findByText('Enter your email address.')).toBeInTheDocument()
    expect(screen.getByText('Enter your password.')).toBeInTheDocument()
    expect(screen.getByLabelText('Email')).toHaveAttribute('aria-invalid', 'true')
  })

  it('shows the server message when credentials are wrong', async () => {
    server.use(
      http.post(apiUrl('/auth/login'), () =>
        error(401, 'INVALID_CREDENTIALS', 'Email or password is incorrect.'),
      ),
    )
    const { user } = renderRoutes(routes, { initialEntries: ['/login'], me: null })

    await user.type(screen.getByLabelText('Email'), 'jan@example.com')
    await user.type(screen.getByLabelText('Password'), 'wrong-password')
    await user.click(screen.getByRole('button', { name: 'Sign in' }))

    expect(await screen.findByRole('alert')).toHaveTextContent('Email or password is incorrect.')
  })

  it('goes to the safe next path after signing in', async () => {
    const ws = fixtures.workspace
    server.use(
      http.post(apiUrl('/auth/login'), () =>
        HttpResponse.json(meWith([{ workspace_id: ws.id, workspace_name: ws.name, role: 'owner' }])),
      ),
    )
    const next = encodeURIComponent(`/w/${ws.id}/overview`)
    const { user } = renderRoutes(routes, { initialEntries: [`/login?next=${next}`], me: null })

    await user.type(screen.getByLabelText('Email'), 'jan@example.com')
    await user.type(screen.getByLabelText('Password'), 'correct-horse-battery')
    await user.click(screen.getByRole('button', { name: 'Sign in' }))

    expect(await screen.findByText('Overview page')).toBeInTheDocument()
  })

  it('ignores an off-site next parameter', async () => {
    server.use(http.post(apiUrl('/auth/login'), () => HttpResponse.json(meWith())))
    const { user, router } = renderRoutes(routes, {
      initialEntries: ['/login?next=%2F%2Fevil.com'],
      me: null,
    })

    await user.type(screen.getByLabelText('Email'), 'jan@example.com')
    await user.type(screen.getByLabelText('Password'), 'correct-horse-battery')
    await user.click(screen.getByRole('button', { name: 'Sign in' }))

    await waitFor(() => expect(router.state.location.pathname).toBe('/'))
  })
})

describe('RegisterPage', () => {
  it('rejects a password equal to the email before calling the API', async () => {
    const { user } = renderRoutes(routes, { initialEntries: ['/register'], me: null })

    await user.type(screen.getByLabelText('Full name'), 'Jan Dela Cruz')
    await user.type(screen.getByLabelText('Email'), 'jan.dela.cruz@example.com')
    await user.type(screen.getByLabelText('Password'), 'jan.dela.cruz@example.com')
    await user.click(screen.getByRole('button', { name: 'Create account' }))

    expect(await screen.findByText("Password can't be the same as your email.")).toBeInTheDocument()
  })

  it('puts EMAIL_TAKEN on the email field', async () => {
    server.use(
      http.post(apiUrl('/auth/register'), () =>
        error(409, 'EMAIL_TAKEN', 'An account with this email already exists.'),
      ),
    )
    const { user } = renderRoutes(routes, { initialEntries: ['/register'], me: null })

    await user.type(screen.getByLabelText('Full name'), 'Jan Dela Cruz')
    await user.type(screen.getByLabelText('Email'), 'jan@example.com')
    await user.type(screen.getByLabelText('Password'), 'correct-horse-battery')
    await user.click(screen.getByRole('button', { name: 'Create account' }))

    const email = screen.getByLabelText('Email')
    await waitFor(() => expect(email).toHaveAttribute('aria-invalid', 'true'))
    expect(email).toHaveAccessibleDescription(/already exists/)
  })
})

describe('RequireAuth', () => {
  it('sends signed-out visitors to sign in, remembering where they were going', async () => {
    const { router } = renderRoutes(routes, { initialEntries: ['/w/abc/overview'], me: null })

    await waitFor(() => expect(router.state.location.pathname).toBe('/login'))
    expect(router.state.location.search).toBe(`?next=${encodeURIComponent('/w/abc/overview')}`)
  })

  it('renders the page for signed-in users', async () => {
    renderRoutes(routes, { initialEntries: ['/w/abc/overview'], me: meWith() })

    expect(await screen.findByText('Overview page')).toBeInTheDocument()
  })
})

describe('ResetPasswordPage', () => {
  it('explains a link without a token', async () => {
    renderRoutes(routes, { initialEntries: ['/reset-password'], me: null })

    expect(await screen.findByText('This reset link is incomplete')).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'Request a new link' })).toHaveAttribute(
      'href',
      '/forgot-password',
    )
  })

  it('sets the new password and sends the user to sign in', async () => {
    let body: unknown
    server.use(
      http.post(apiUrl('/auth/reset-password'), async ({ request }) => {
        body = await request.json()
        return new HttpResponse(null, { status: 204 })
      }),
    )
    const { user, router } = renderRoutes(routes, {
      initialEntries: ['/reset-password?token=tok_1234567890'],
      me: null,
    })

    await user.type(screen.getByLabelText('New password'), 'a-brand-new-password')
    await user.type(screen.getByLabelText('Confirm new password'), 'a-brand-new-password')
    await user.click(screen.getByRole('button', { name: 'Set new password' }))

    await waitFor(() => expect(router.state.location.pathname).toBe('/login'))
    expect(body).toEqual({ token: 'tok_1234567890', password: 'a-brand-new-password' })
    expect(await screen.findByText('Password updated. Sign in with your new password.')).toBeInTheDocument()
  })

  it('offers a new link when the token is invalid', async () => {
    server.use(
      http.post(apiUrl('/auth/reset-password'), () =>
        error(400, 'RESET_TOKEN_INVALID', 'This reset link is invalid or expired. Request a new one.'),
      ),
    )
    const { user } = renderRoutes(routes, {
      initialEntries: ['/reset-password?token=tok_1234567890'],
      me: null,
    })

    await user.type(screen.getByLabelText('New password'), 'a-brand-new-password')
    await user.type(screen.getByLabelText('Confirm new password'), 'a-brand-new-password')
    await user.click(screen.getByRole('button', { name: 'Set new password' }))

    expect(await screen.findByRole('alert')).toHaveTextContent('invalid or expired')
  })
})
