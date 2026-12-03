import { afterEach, describe, expect, it, vi } from 'vitest'
import { proxyToBackend } from './apiProxy'

const env = { BACKEND_URL: 'https://routewise-api.onrender.com', PROXY_SECRET: 'shared-secret' }

function upstream(response = new Response('{"ok":true}', { status: 200 })) {
  const fetchMock = vi.fn<typeof fetch>().mockResolvedValue(response)
  vi.stubGlobal('fetch', fetchMock)
  return fetchMock
}

afterEach(() => vi.unstubAllGlobals())

describe('Pages Function API proxy', () => {
  it('forwards path, query, method and body to the backend', async () => {
    const fetchMock = upstream()
    const request = new Request('https://routewise.pages.dev/api/v1/auth/login?x=1', {
      method: 'POST',
      headers: { 'content-type': 'application/json', cookie: 'csrf_token=abc' },
      body: '{"email":"a@example.com"}',
    })

    await proxyToBackend(request, env)

    const [target, init] = fetchMock.mock.calls[0]
    expect(String(target)).toBe('https://routewise-api.onrender.com/api/v1/auth/login?x=1')
    expect(init?.method).toBe('POST')
    expect(new TextDecoder().decode(init?.body as ArrayBuffer)).toBe('{"email":"a@example.com"}')
    expect(init?.redirect).toBe('manual')
    const headers = new Headers(init?.headers)
    expect(headers.get('cookie')).toBe('csrf_token=abc')
    expect(headers.get('host')).toBeNull()
  })

  it('stamps the client IP and the shared secret, overwriting anything the client sent', async () => {
    const fetchMock = upstream()
    const request = new Request('https://routewise.pages.dev/api/v1/healthz', {
      headers: {
        'cf-connecting-ip': '203.0.113.7',
        'x-routewise-client-ip': '1.2.3.4',
        'x-proxy-secret': 'guess',
      },
    })

    await proxyToBackend(request, env)

    const headers = new Headers(fetchMock.mock.calls[0][1]?.headers)
    expect(headers.get('x-routewise-client-ip')).toBe('203.0.113.7')
    expect(headers.get('x-proxy-secret')).toBe('shared-secret')
    expect(fetchMock.mock.calls[0][1]?.body).toBeUndefined()
  })

  it('passes the backend response through, cookies included', async () => {
    const reply = new Response('{"user":{}}', { status: 201 })
    reply.headers.append('set-cookie', 'access_token=a; Path=/; HttpOnly; Secure')
    reply.headers.append('set-cookie', 'refresh_token=r; Path=/api/v1/auth; HttpOnly; Secure')
    upstream(reply)

    const response = await proxyToBackend(new Request('https://routewise.pages.dev/api/v1/auth/login'), env)

    expect(response.status).toBe(201)
    expect(response.headers.getSetCookie()).toHaveLength(2)
  })

  it('answers 502 in the API error shape when the backend is unreachable', async () => {
    vi.stubGlobal('fetch', vi.fn<typeof fetch>().mockRejectedValue(new TypeError('connect failed')))

    const response = await proxyToBackend(new Request('https://routewise.pages.dev/api/v1/me'), env)

    expect(response.status).toBe(502)
    expect((await response.json()).error.code).toBe('BACKEND_UNREACHABLE')
  })

  it('refuses to run without its configuration instead of calling a wrong host', async () => {
    const fetchMock = upstream()

    const response = await proxyToBackend(new Request('https://routewise.pages.dev/api/v1/me'), {
      BACKEND_URL: '',
      PROXY_SECRET: '',
    })

    expect(response.status).toBe(500)
    expect((await response.json()).error.code).toBe('PROXY_NOT_CONFIGURED')
    expect(fetchMock).not.toHaveBeenCalled()
  })
})
