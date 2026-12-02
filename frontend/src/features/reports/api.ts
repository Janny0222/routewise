import { keepPreviousData, useQuery } from '@tanstack/react-query'
import { api } from '@/lib/api/client'
import type { DeliveriesReport, FleetReport, OptimizationReport } from '@/lib/api/types'

export type Range = { from: string; to: string }

type Reports = { deliveries: DeliveriesReport; fleet: FleetReport; optimization: OptimizationReport }

export function useReport<K extends keyof Reports>(workspaceId: string, name: K, range: Range, enabled = true) {
  return useQuery({
    queryKey: ['workspaces', workspaceId, 'reports', name, range.from, range.to],
    queryFn: async () =>
      (await api.get<Reports[K]>(`/workspaces/${workspaceId}/reports/${name}`, { params: range })).data,
    placeholderData: keepPreviousData,
    enabled,
  })
}

/** "2026-12-02" shifted by whole days (calendar arithmetic, no time zone). */
export function shiftDate(iso: string, days: number): string {
  const d = new Date(`${iso}T00:00:00Z`)
  d.setUTCDate(d.getUTCDate() + days)
  return d.toISOString().slice(0, 10)
}

/** Days in an inclusive range; NaN for an unparsable date. */
export function spanDays(range: Range): number {
  return (Date.parse(`${range.to}T00:00:00Z`) - Date.parse(`${range.from}T00:00:00Z`)) / 86_400_000 + 1
}

export const MAX_DAYS = 92

export const NO_ROUTES = 'No published routes in this period.'

export const percent = (share: number | null | undefined) =>
  share === null || share === undefined ? '—' : `${Math.round(share * 100)}%`
