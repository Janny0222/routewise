import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { meQueryKey } from '@/features/auth/queries'
import type { WorkspaceSettingsUpdate, WorkspaceUpdate } from '@/lib/api/types'
import * as wsApi from './api'

export const workspaceKeys = {
  detail: (id: string) => ['workspaces', id] as const,
  settings: (id: string) => ['workspaces', id, 'settings'] as const,
}

export function useWorkspace(id: string) {
  return useQuery({ queryKey: workspaceKeys.detail(id), queryFn: () => wsApi.getWorkspace(id) })
}

export function useCreateWorkspace() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: wsApi.createWorkspace,
    onSuccess: async (workspace) => {
      queryClient.setQueryData(workspaceKeys.detail(workspace.id), workspace)
      await queryClient.invalidateQueries({ queryKey: meQueryKey })
    },
  })
}

export function useUpdateWorkspace(id: string) {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: (input: WorkspaceUpdate) => wsApi.updateWorkspace(id, input),
    onSuccess: async (workspace) => {
      queryClient.setQueryData(workspaceKeys.detail(id), workspace)
      await queryClient.invalidateQueries({ queryKey: meQueryKey })
    },
  })
}

export function useDeleteWorkspace(id: string) {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: () => wsApi.deleteWorkspace(id),
    onSuccess: async () => {
      queryClient.removeQueries({ queryKey: ['workspaces', id] })
      await queryClient.invalidateQueries({ queryKey: meQueryKey })
    },
  })
}

export function useWorkspaceSettings(id: string) {
  return useQuery({ queryKey: workspaceKeys.settings(id), queryFn: () => wsApi.getSettings(id) })
}

export function useUpdateSettings(id: string) {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: (input: WorkspaceSettingsUpdate) => wsApi.updateSettings(id, input),
    onSuccess: (settings) => queryClient.setQueryData(workspaceKeys.settings(id), settings),
  })
}
