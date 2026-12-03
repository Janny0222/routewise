// Cloudflare Pages routes every /api/* request here; the logic lives in src/deploy.
import { proxyToBackend, type ProxyEnv } from '../../src/deploy/apiProxy'

export const onRequest = (context: { request: Request; env: ProxyEnv }) => proxyToBackend(context.request, context.env)
