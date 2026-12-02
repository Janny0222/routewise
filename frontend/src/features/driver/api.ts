import { api } from '@/lib/api/client'
import type { DriverRoute, FailureReason } from '@/lib/api/types'

export type StopUpdate =
  | { status: 'delivered' }
  | { status: 'failed'; reason: FailureReason; note?: string }

export const driverApi = {
  myRoutes: async (ws: string, date: string) =>
    (await api.get<DriverRoute[]>(`/workspaces/${ws}/me/routes`, { params: { date } })).data,
  route: async (ws: string, id: string) => (await api.get<DriverRoute>(`/workspaces/${ws}/routes/${id}`)).data,
  start: async (ws: string, id: string) =>
    (await api.post<DriverRoute>(`/workspaces/${ws}/routes/${id}/start`)).data,
  setStop: async (ws: string, stopId: string, body: StopUpdate) =>
    (await api.post<DriverRoute>(`/workspaces/${ws}/route-stops/${stopId}/status`, body)).data,
}

export const driverKeys = {
  all: (ws: string) => ['workspaces', ws, 'driver'] as const,
  mine: (ws: string, date: string) => ['workspaces', ws, 'driver', 'mine', date] as const,
  route: (ws: string, id: string) => ['workspaces', ws, 'driver', 'route', id] as const,
}

/** Opens turn-by-turn directions in Google Maps (no SDK, no key). */
export function navigateUrl(lat: number, lng: number): string {
  return `https://www.google.com/maps/dir/?api=1&destination=${lat},${lng}`
}
