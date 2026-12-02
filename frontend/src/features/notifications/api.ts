import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { api } from '@/lib/api/client'
import type { NotificationItem, NotificationList } from '@/lib/api/types'

const base = (workspaceId: string) => `/workspaces/${workspaceId}/notifications`
export const notificationKeys = { list: (workspaceId: string) => ['workspaces', workspaceId, 'notifications'] as const }

/** Polled every 60 s while the tab is visible (no websockets: simple and free). */
export function useNotifications(workspaceId: string) {
  return useQuery({
    queryKey: notificationKeys.list(workspaceId),
    queryFn: async () => (await api.get<NotificationList>(base(workspaceId))).data,
    refetchInterval: 60_000,
    refetchIntervalInBackground: false,
  })
}

export function useMarkRead(workspaceId: string) {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: async (id: string) => (await api.post<NotificationItem>(`${base(workspaceId)}/${id}/read`)).data,
    onSettled: () => queryClient.invalidateQueries({ queryKey: notificationKeys.list(workspaceId) }),
  })
}

export function useMarkAllRead(workspaceId: string) {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: async () => (await api.post<{ updated: number }>(`${base(workspaceId)}/read-all`)).data,
    onSettled: () => queryClient.invalidateQueries({ queryKey: notificationKeys.list(workspaceId) }),
  })
}
