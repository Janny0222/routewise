import { http, HttpResponse } from 'msw'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { apiUrl, server } from '@/test/msw'
import { api, setUnauthorizedHandler } from './client'
import { ApiError, isApiError, toFieldErrors } from './errors'

const envelope = (status: number, code: string, extra: Record<string, unknown> = {}) =>
  HttpResponse.json(
    { error: { code, message: `${code} happened.`, details: {}, request_id: 'req-1', ...extra } },
    { status },
  )

afterEach(() => setUnauthorizedHandler(() => {}))

describe('api client', () => {
  it('adds the CSRF header on unsafe requests from the csrf_token cookie', async () => {
    document.cookie = 'csrf_token=abc123; path=/'
    let seen: string | null = null
    server.use(
      http.post(apiUrl('/workspaces'), ({ request }) => {
        seen = request.headers.get('x-csrf-token')
        return HttpResponse.json({ ok: true })
      }),
    )

    await api.post('/workspaces', { name: 'Acme' })

    expect(seen).toBe('abc123')
  })

  it('does not add the CSRF header on GET', async () => {
    document.cookie = 'csrf_token=abc123; path=/'
    let seen: string | null = 'unset'
    server.use(
      http.get(apiUrl('/workspaces'), ({ request }) => {
        seen = request.headers.get('x-csrf-token')
        return HttpResponse.json({ items: [] })
      }),
    )

    await api.get('/workspaces')

    expect(seen).toBeNull()
  })

  it('turns the error envelope into an ApiError', async () => {
    server.use(http.post(apiUrl('/workspaces'), () => envelope(409, 'SLUG_UNAVAILABLE')))

    const error = await api.post('/workspaces', {}).catch((e: unknown) => e)

    expect(isApiError(error)).toBe(true)
    const apiError = error as ApiError
    expect(apiError.status).toBe(409)
    expect(apiError.code).toBe('SLUG_UNAVAILABLE')
    expect(apiError.message).toBe('SLUG_UNAVAILABLE happened.')
    expect(apiError.requestId).toBe('req-1')
  })

  it('turns a network failure into a NETWORK_ERROR ApiError', async () => {
    server.use(http.get(apiUrl('/workspaces'), () => HttpResponse.error()))

    const error = (await api.get('/workspaces').catch((e: unknown) => e)) as ApiError

    expect(error.code).toBe('NETWORK_ERROR')
    expect(error.status).toBe(0)
  })

  it('maps validation details to field errors', () => {
    const error = new ApiError(422, 'VALIDATION_ERROR', 'Some fields are invalid.', {
      errors: [{ loc: ['body', 'email'], msg: 'Not a valid email', type: 'value_error' }],
    })

    expect(toFieldErrors(error)).toEqual({ email: 'Not a valid email' })
  })

  it('refreshes once for concurrent 401s and retries every request', async () => {
    let refreshes = 0
    let sessionValid = false
    server.use(
      http.post(apiUrl('/auth/refresh'), () => {
        refreshes += 1
        sessionValid = true
        return HttpResponse.json({})
      }),
      http.get(apiUrl('/workspaces/:id'), ({ params }) =>
        sessionValid
          ? HttpResponse.json({ id: params.id })
          : envelope(401, 'TOKEN_EXPIRED'),
      ),
    )

    const results = await Promise.all(
      ['a', 'b', 'c'].map((id) => api.get<{ id: string }>(`/workspaces/${id}`)),
    )

    expect(refreshes).toBe(1)
    expect(results.map((r) => r.data.id)).toEqual(['a', 'b', 'c'])
  })

  it('calls the unauthorized handler once when refresh fails, without looping', async () => {
    let refreshes = 0
    const onUnauthorized = vi.fn()
    setUnauthorizedHandler(onUnauthorized)
    server.use(
      http.post(apiUrl('/auth/refresh'), () => {
        refreshes += 1
        return envelope(401, 'REFRESH_REUSED')
      }),
      http.get(apiUrl('/workspaces/:id'), () => envelope(401, 'TOKEN_EXPIRED')),
    )

    const errors = await Promise.all(
      ['a', 'b'].map((id) => api.get(`/workspaces/${id}`).catch((e: unknown) => e as ApiError)),
    )

    expect(refreshes).toBe(1)
    expect(onUnauthorized).toHaveBeenCalledTimes(1)
    expect(errors.map((e) => e.status)).toEqual([401, 401])
  })

  it('does not try to refresh when signing in fails', async () => {
    let refreshes = 0
    server.use(
      http.post(apiUrl('/auth/refresh'), () => {
        refreshes += 1
        return HttpResponse.json({})
      }),
      http.post(apiUrl('/auth/login'), () => envelope(401, 'INVALID_CREDENTIALS')),
    )

    const error = (await api.post('/auth/login', {}).catch((e: unknown) => e)) as ApiError

    expect(error.code).toBe('INVALID_CREDENTIALS')
    expect(refreshes).toBe(0)
  })
})
