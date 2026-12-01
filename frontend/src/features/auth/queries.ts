import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import type { Me } from '@/lib/api/types'
import { handleSessionExpired } from '@/lib/session'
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

export function useLogin() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: authApi.login,
    onSuccess: (me) => queryClient.setQueryData<Me | null>(meQueryKey, me),
  })
}

export function useRegister() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: authApi.register,
    // A brand-new account has no workspaces yet.
    onSuccess: (user) => {
      const me: Me = { user, memberships: [] }
      queryClient.setQueryData<Me | null>(meQueryKey, me)
    },
  })
}

export function useLogout() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: authApi.logout,
    // Drop every cached response so nothing from this account lingers.
    onSettled: () => handleSessionExpired(queryClient),
  })
}

export function useForgotPassword() {
  return useMutation({ mutationFn: authApi.forgotPassword })
}

export function useResetPassword() {
  return useMutation({ mutationFn: authApi.resetPassword })
}
