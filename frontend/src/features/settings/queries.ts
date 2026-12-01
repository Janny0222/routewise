import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { meQueryKey } from '@/features/auth/queries'
import type { InvitationCreate, Role } from '@/lib/api/types'
import * as settingsApi from './api'

export const memberKeys = {
  members: (workspaceId: string) => ['workspaces', workspaceId, 'members'] as const,
  invitations: (workspaceId: string) => ['workspaces', workspaceId, 'invitations'] as const,
}

export function useMembers(workspaceId: string) {
  return useQuery({
    queryKey: memberKeys.members(workspaceId),
    queryFn: () => settingsApi.listMembers(workspaceId),
  })
}

export function useInvitations(workspaceId: string, enabled: boolean) {
  return useQuery({
    queryKey: memberKeys.invitations(workspaceId),
    queryFn: () => settingsApi.listInvitations(workspaceId),
    enabled,
  })
}

export function useChangeRole(workspaceId: string) {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: ({ userId, role }: { userId: string; role: Role }) =>
      settingsApi.changeRole(workspaceId, userId, role),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: memberKeys.members(workspaceId) }),
  })
}

export function useRemoveMember(workspaceId: string) {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: (userId: string) => settingsApi.removeMember(workspaceId, userId),
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: memberKeys.members(workspaceId) })
      await queryClient.invalidateQueries({ queryKey: meQueryKey })
    },
  })
}

export function useCreateInvitation(workspaceId: string) {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: (input: InvitationCreate) => settingsApi.createInvitation(workspaceId, input),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: memberKeys.invitations(workspaceId) }),
  })
}

export function useRevokeInvitation(workspaceId: string) {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: (invitationId: string) => settingsApi.revokeInvitation(workspaceId, invitationId),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: memberKeys.invitations(workspaceId) }),
  })
}

export function useAcceptInvitation() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: settingsApi.acceptInvitation,
    onSuccess: () => queryClient.invalidateQueries({ queryKey: meQueryKey }),
  })
}
