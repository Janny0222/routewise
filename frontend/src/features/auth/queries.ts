import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import type { Me } from '@/lib/api/types'
import { useUiStore } from '@/stores/ui'
import * as authApi from './api'

export const meQueryKey = ['me'] as const

export function useMe() {
  return useQuery({
    queryKey: meQueryKey,
    queryFn: authApi.fetchMe,
    retry: false,
    staleTime: 60_000,
  })
}

/** Demo guests use a sandbox: no new workspaces, members, invitations or renames. */
export function useIsGuest(): boolean {
  return useMe().data?.user.is_guest === true
}

export function useLogin() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: authApi.login,
    onSuccess: (me) => {
      useUiStore.getState().setSignedOut(false)
      useUiStore.getState().setDemoExpired(false)
      queryClient.setQueryData<Me | null>(meQueryKey, me)
    },
  })
}

export function useRegister() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: authApi.register,
    // A brand-new account has no workspaces yet.
    onSuccess: (user) => {
      useUiStore.getState().setSignedOut(false)
      useUiStore.getState().setDemoExpired(false)
      const me: Me = { user, memberships: [] }
      queryClient.setQueryData<Me | null>(meQueryKey, me)
    },
  })
}

/** Ends the session on the server. Callers clear local state (see layouts/account.ts). */
export function useLogout() {
  return useMutation({ mutationFn: authApi.logout })
}

export function useForgotPassword() {
  return useMutation({ mutationFn: authApi.forgotPassword })
}

export function useResetPassword() {
  return useMutation({ mutationFn: authApi.resetPassword })
}
