import { useMutation, useQuery, useQueryClient, keepPreviousData } from '@tanstack/react-query'
import { api } from '@/lib/api/client'
import type {
  CsvImportResult,
  CsvPreview,
  Delivery,
  DeliveryInput,
  DeliveryPage,
  DeliveryStatus,
  DeliverySummary,
  DeliveryUpdate,
  GeoSource,
  LocateResult,
  LocationStatus,
} from '@/lib/api/types'

export type DeliveryFilters = {
  q?: string
  status?: DeliveryStatus | DeliveryStatus[] | ''
  location_status?: LocationStatus | ''
  page?: number
  page_size?: number
  sort?: string
}

const base = (ws: string) => `/workspaces/${ws}/deliveries`
export const deliveryKeys = {
  all: (ws: string) => ['workspaces', ws, 'deliveries'] as const,
  list: (ws: string, f: DeliveryFilters) => ['workspaces', ws, 'deliveries', 'list', f] as const,
  summary: (ws: string) => ['workspaces', ws, 'deliveries', 'summary'] as const,
}

function params(f: DeliveryFilters): Record<string, string | number | string[]> {
  const out: Record<string, string | number | string[]> = {}
  for (const [k, v] of Object.entries(f)) if (v !== undefined && v !== '') out[k] = v
  return out
}

export const deliveriesApi = {
  list: async (ws: string, f: DeliveryFilters) =>
    // Repeated keys (status=pending&status=planned), which is what FastAPI reads as a list.
    (await api.get<DeliveryPage>(base(ws), { params: params(f), paramsSerializer: { indexes: null } })).data,
  summary: async (ws: string) => (await api.get<DeliverySummary>(`${base(ws)}/summary`)).data,
  create: async (ws: string, input: DeliveryInput) => (await api.post<Delivery>(base(ws), input)).data,
  update: async (ws: string, id: string, input: DeliveryUpdate) =>
    (await api.patch<Delivery>(`${base(ws)}/${id}`, input)).data,
  remove: async (ws: string, id: string) => {
    await api.delete(`${base(ws)}/${id}`)
  },
  cancel: async (ws: string, id: string, reason?: string) =>
    (await api.post<Delivery>(`${base(ws)}/${id}/cancel`, reason ? { reason } : {})).data,
  setLocation: async (
    ws: string,
    id: string,
    body: { lat: number; lng: number; label: string | null; source: GeoSource },
  ) => (await api.put<Delivery>(`${base(ws)}/${id}/location`, body)).data,
  locate: async (ws: string, id: string) =>
    (await api.post<LocateResult>(`${base(ws)}/${id}/locate`)).data,
  preview: async (ws: string, file: File) => {
    const form = new FormData()
    form.append('file', file)
    return (await api.post<CsvPreview>(`${base(ws)}/import/preview`, form)).data
  },
  import: async (ws: string, file: File) => {
    const form = new FormData()
    form.append('file', file)
    return (await api.post<CsvImportResult>(`${base(ws)}/import`, form)).data
  },
  templateUrl: (ws: string) => `/api/v1${base(ws)}/csv-template`,
}

export function useDeliveries(ws: string, filters: DeliveryFilters) {
  return useQuery({
    queryKey: deliveryKeys.list(ws, filters),
    queryFn: () => deliveriesApi.list(ws, filters),
    placeholderData: keepPreviousData,
  })
}

export function useDeliverySummary(ws: string) {
  return useQuery({ queryKey: deliveryKeys.summary(ws), queryFn: () => deliveriesApi.summary(ws) })
}

/** Any delivery change: refresh lists and counts. */
export function useDeliveryMutation<TArgs, TResult>(ws: string, fn: (args: TArgs) => Promise<TResult>) {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: fn,
    onSuccess: () => queryClient.invalidateQueries({ queryKey: deliveryKeys.all(ws) }),
  })
}

/** How many deliveries still need a location (not cancelled). */
export function needsLocation(summary: DeliverySummary | undefined): number {
  const s = summary?.by_location_status ?? {}
  return (s.pending ?? 0) + (s.needs_review ?? 0) + (s.failed ?? 0)
}
