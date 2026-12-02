import { useQuery } from '@tanstack/react-query'
import { isAxiosError } from 'axios'
import { api } from '@/lib/api/client'
import type { OptimizationJob, PlanInput, PlanResults, RoutePlan } from '@/lib/api/types'

const plans = (ws: string) => `/workspaces/${ws}/route-plans`

export const plansApi = {
  create: async (ws: string, body: PlanInput) => (await api.post<RoutePlan>(plans(ws), body)).data,
  update: async (ws: string, id: string, body: Partial<PlanInput>) =>
    (await api.patch<RoutePlan>(`${plans(ws)}/${id}`, body)).data,
  get: async (ws: string, id: string) => (await api.get<RoutePlan>(`${plans(ws)}/${id}`)).data,
  /** The latest completed result, or null when the plan hasn't been optimized yet. */
  results: async (ws: string, id: string) => {
    try {
      return (await api.get<PlanResults>(`${plans(ws)}/${id}/results`)).data
    } catch (error) {
      if (isAxiosError(error) && error.response?.status === 404) return null
      throw error
    }
  },
  optimize: async (ws: string, id: string, idempotencyKey: string) =>
    (
      await api.post<OptimizationJob>(`${plans(ws)}/${id}/optimize`, undefined, {
        headers: { 'Idempotency-Key': idempotencyKey },
      })
    ).data,
  job: async (ws: string, jobId: string) =>
    (await api.get<OptimizationJob>(`/workspaces/${ws}/optimization-jobs/${jobId}`)).data,
  cancel: async (ws: string, jobId: string) =>
    (await api.post<OptimizationJob>(`/workspaces/${ws}/optimization-jobs/${jobId}/cancel`)).data,
}

export const planKeys = {
  plan: (ws: string, id: string) => ['workspaces', ws, 'route-plans', id] as const,
  results: (ws: string, id: string) => ['workspaces', ws, 'route-plans', id, 'results'] as const,
  job: (ws: string, id: string) => ['workspaces', ws, 'optimization-jobs', id] as const,
}

export const isActiveJob = (job: OptimizationJob | undefined) =>
  job?.status === 'queued' || job?.status === 'processing'

/** Poll every 1.5 s, backing off ×1.5 up to 5 s (tests poll fast). */
const POLL_START_MS = import.meta.env.MODE === 'test' ? 60 : 1500
export function pollDelay(attempt: number): number {
  return Math.min(POLL_START_MS * 1.5 ** attempt, import.meta.env.MODE === 'test' ? 200 : 5000)
}

export function newIdempotencyKey(): string {
  if (typeof crypto !== 'undefined' && 'randomUUID' in crypto) return crypto.randomUUID()
  return `${Date.now().toString(16)}-${Math.random().toString(16).slice(2)}`
}

export function usePlan(ws: string, id: string | undefined) {
  return useQuery({
    queryKey: planKeys.plan(ws, id ?? 'none'),
    queryFn: () => plansApi.get(ws, id as string),
    enabled: Boolean(id),
  })
}

export function useJob(ws: string, id: string | null) {
  return useQuery({
    queryKey: planKeys.job(ws, id ?? 'none'),
    queryFn: () => plansApi.job(ws, id as string),
    enabled: Boolean(id),
    refetchInterval: (query) =>
      isActiveJob(query.state.data) ? pollDelay(query.state.dataUpdateCount) : false,
  })
}

export function useResults(ws: string, id: string | undefined, enabled: boolean) {
  return useQuery({
    queryKey: planKeys.results(ws, id ?? 'none'),
    queryFn: () => plansApi.results(ws, id as string),
    enabled: Boolean(id) && enabled,
  })
}

export const dispatchApi = {
  publish: async (ws: string, id: string, body: { plan_date?: string; assignments: { vehicle_id: string; driver_id: string }[] }) =>
    (await api.post<RoutePlan>(`${plans(ws)}/${id}/publish`, body)).data,
  unpublish: async (ws: string, id: string) => (await api.post<RoutePlan>(`${plans(ws)}/${id}/unpublish`)).data,
}

export const routeActions = {
  assign: async (ws: string, routeId: string, driverId: string) =>
    (await api.post(`/workspaces/${ws}/routes/${routeId}/assign`, { driver_id: driverId })).data,
  returnToPending: async (ws: string, deliveryId: string, reason: string) =>
    (await api.post(`/workspaces/${ws}/deliveries/${deliveryId}/return-to-pending`, { reason })).data,
}
