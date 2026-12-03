/**
 * Same-origin API proxy, run as a Cloudflare Pages Function (functions/api/[[path]].ts).
 *
 * The browser only ever talks to the Pages origin, so auth cookies stay first-party and
 * no CORS is involved — the same shape as the Vite proxy in development. The backend
 * trusts the client-IP header for rate limits only when the shared secret matches
 * (backend TRUST_PROXY / PROXY_SECRET), and both headers are overwritten here so a
 * client can't pick its own.
 */

export type ProxyEnv = { BACKEND_URL?: string; PROXY_SECRET?: string }

const CLIENT_IP_HEADER = 'x-routewise-client-ip'

function apiError(status: number, code: string, message: string) {
  return Response.json({ error: { code, message } }, { status })
}

export async function proxyToBackend(request: Request, env: ProxyEnv): Promise<Response> {
  if (!env.BACKEND_URL || !env.PROXY_SECRET) {
    return apiError(500, 'PROXY_NOT_CONFIGURED', 'The API proxy is missing BACKEND_URL or PROXY_SECRET.')
  }
  const url = new URL(request.url)
  const target = new URL(url.pathname + url.search, env.BACKEND_URL)

  const headers = new Headers(request.headers)
  headers.delete('host')
  headers.set(CLIENT_IP_HEADER, request.headers.get('cf-connecting-ip') ?? 'unknown')
  headers.set('x-proxy-secret', env.PROXY_SECRET)

  const hasBody = request.method !== 'GET' && request.method !== 'HEAD'
  try {
    return await fetch(target, {
      method: request.method,
      headers,
      // API bodies are small JSON or CSV uploads; buffering avoids streaming quirks.
      body: hasBody ? await request.arrayBuffer() : undefined,
      redirect: 'manual',
    })
  } catch {
    // Render's free tier sleeps when idle; the first request after a nap can fail.
    return apiError(502, 'BACKEND_UNREACHABLE', 'The server is waking up. Try again in a minute.')
  }
}
