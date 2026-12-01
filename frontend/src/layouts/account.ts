import { useQueryClient } from '@tanstack/react-query'
import { useNavigate } from 'react-router'
import { toast } from 'sonner'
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
 * - Only after the server confirms. If the request fails (offline), the session
 *   cookies are still valid; showing the sign-in page would let the next person on a
 *   shared computer walk straight back into this account. Say so instead.
 * - The old page's auth guard can render once more before navigation commits; the
 *   signedOut flag stops it from redirecting to /login?next=<old page>, which would
 *   send the next person who signs in to a workspace that isn't theirs.
 * - `returnTo` is for app-chosen destinations only (e.g. the invitation being
 *   accepted), never a value read from the URL.
 */
export function useSignOut(returnTo?: string) {
  const logout = useLogout()
  const navigate = useNavigate()
  const queryClient = useQueryClient()
  return () =>
    logout.mutate(undefined, {
      onSuccess: () => {
        useUiStore.getState().setSignedOut(true)
        navigate(returnTo ? `/login?next=${encodeURIComponent(returnTo)}` : '/login', {
          replace: true,
        })
        handleSessionExpired(queryClient)
      },
      onError: () => {
        toast.error("Couldn't sign out. Check your connection and try again.")
      },
    })
}
