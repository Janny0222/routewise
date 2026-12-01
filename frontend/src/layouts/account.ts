import { useQueryClient } from '@tanstack/react-query'
import { useNavigate } from 'react-router'
import { useLogout } from '@/features/auth/queries'
import { handleSessionExpired } from '@/lib/session'
import { useUiStore } from '@/stores/ui'

export function initials(name: string): string {
  const parts = name.trim().split(/\s+/)
  return ((parts[0]?.[0] ?? '') + (parts.length > 1 ? (parts.at(-1)?.[0] ?? '') : '')).toUpperCase()
}

/**
 * Sign out, then land on a clean sign-in page.
 *
 * The old page's auth guard can render once more before navigation commits; the
 * signedOut flag stops it from redirecting to /login?next=<old page>, which would
 * send the next person who signs in on this browser to a workspace that isn't theirs.
 */
export function useSignOut() {
  const logout = useLogout()
  const navigate = useNavigate()
  const queryClient = useQueryClient()
  return () =>
    logout.mutate(undefined, {
      onSettled: () => {
        // Tell the auth guard this was deliberate, so it doesn't add ?next=<old page>.
        useUiStore.getState().setSignedOut(true)
        navigate('/login', { replace: true })
        handleSessionExpired(queryClient)
      },
    })
}
