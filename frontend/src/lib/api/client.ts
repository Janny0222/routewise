/**
 * The single HTTP client for the RouteWise API.
 *
 * - Same-origin `/api/v1` (Vite proxy in dev, Cloudflare Pages Function in prod), so
 *   the browser sends the HttpOnly session cookies itself. No tokens live in JS.
 * - Unsafe requests carry `X-CSRF-Token` copied from the readable `csrf_token` cookie.
 * - Errors become `ApiError` (see errors.ts).
 * - Access tokens last 15 minutes. On a 401 we refresh the session once — shared by
 *   every request that failed at the same moment — then retry. If refresh fails, the
 *   unauthorized handler signs the user out locally (it runs once, not per request).
 */
import axios, { AxiosError, type AxiosRequestConfig, type InternalAxiosRequestConfig } from 'axios'
import { ApiError } from './errors'

const SAFE_METHODS = new Set(['get', 'head', 'options'])
const NO_REFRESH_PATHS = [
  '/auth/login',
  '/auth/register',
  '/auth/refresh',
  '/auth/logout',
  '/auth/forgot-password',
  '/auth/reset-password',
]

export const api = axios.create({
  baseURL: '/api/v1',
  withCredentials: true,
  headers: { Accept: 'application/json' },
})

export function readCookie(name: string): string | null {
  const match = document.cookie
    .split('; ')
    .find((part) => part.startsWith(`${name}=`))
  return match ? decodeURIComponent(match.slice(name.length + 1)) : null
}

api.interceptors.request.use((config) => {
  const method = (config.method ?? 'get').toLowerCase()
  if (!SAFE_METHODS.has(method)) {
    const token = readCookie('csrf_token')
    if (token) config.headers.set('X-CSRF-Token', token)
  }
  return config
})

type EnvelopeBody = {
  error?: { code?: string; message?: string; details?: Record<string, unknown>; request_id?: string }
}

function toApiError(error: unknown): ApiError {
  if (error instanceof ApiError) return error
  if (error instanceof AxiosError) {
    if (!error.response) {
      return new ApiError(0, 'NETWORK_ERROR', "Can't reach RouteWise. Check your connection and try again.")
    }
    const body = error.response.data as EnvelopeBody | undefined
    const e = body?.error
    return new ApiError(
      error.response.status,
      e?.code ?? 'HTTP_ERROR',
      e?.message ?? 'Request failed.',
      e?.details ?? {},
      e?.request_id ?? null,
    )
  }
  return new ApiError(0, 'UNKNOWN_ERROR', 'Something went wrong. Try again.')
}

let onUnauthorized: () => void = () => {}

/** Register what happens when the session can't be renewed (e.g. clear cache, go to login). */
export function setUnauthorizedHandler(handler: () => void): void {
  onUnauthorized = handler
}

let refreshInFlight: Promise<boolean> | null = null

function refreshOnce(): Promise<boolean> {
  refreshInFlight ??= api
    .post('/auth/refresh', undefined, { _skipRefresh: true } as AxiosRequestConfig)
    .then(() => true)
    .catch(() => {
      onUnauthorized()
      return false
    })
    .finally(() => {
      // Callers already waiting hold this promise; later 401s start a new refresh.
      refreshInFlight = null
    })
  return refreshInFlight
}

type RetryConfig = InternalAxiosRequestConfig & { _retried?: boolean; _skipRefresh?: boolean }

api.interceptors.response.use(undefined, async (error: unknown) => {
  const apiError = toApiError(error)
  const config = (error instanceof AxiosError ? error.config : undefined) as RetryConfig | undefined
  const path = config?.url ?? ''
  const canRefresh =
    apiError.status === 401 &&
    config &&
    !config._retried &&
    !config._skipRefresh &&
    !NO_REFRESH_PATHS.some((p) => path.startsWith(p))

  if (!canRefresh) throw apiError

  const refreshed = await refreshOnce()
  if (!refreshed) throw apiError
  config._retried = true
  try {
    return await api.request(config)
  } catch (retryError) {
    throw toApiError(retryError)
  }
})
