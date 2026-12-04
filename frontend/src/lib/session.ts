import type { QueryClient } from '@tanstack/react-query'
import { useUiStore } from '@/stores/ui'

/**
 * The session can't be renewed: forget everything about the account.
 *
 * Don't `queryClient.clear()` here. This often runs while the `me` query is itself
 * mid-flight (its 401 triggered the failed refresh), and clearing would orphan it,
 * leaving guards stuck on "Loading". Instead drop every other query and mark the
 * visitor signed out; guarded pages then redirect to sign-in.
 */
export function handleSessionExpired(queryClient: QueryClient): void {
  const me = queryClient.getQueryData<{ user?: { is_guest?: boolean } } | null>(['me'])
  // A demo sandbox ends by expiring: say so on the sign-in page instead of a bare form.
  if (me?.user?.is_guest) useUiStore.getState().setDemoExpired(true)
  queryClient.removeQueries({ predicate: (query) => query.queryKey[0] !== 'me' })
  queryClient.setQueryData(['me'], null)
}
