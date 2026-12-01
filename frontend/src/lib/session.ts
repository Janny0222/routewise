import type { QueryClient } from '@tanstack/react-query'

/**
 * The session can't be renewed: forget everything about the account.
 *
 * Don't `queryClient.clear()` here. This often runs while the `me` query is itself
 * mid-flight (its 401 triggered the failed refresh), and clearing would orphan it,
 * leaving guards stuck on "Loading". Instead drop every other query and mark the
 * visitor signed out; guarded pages then redirect to sign-in.
 */
export function handleSessionExpired(queryClient: QueryClient): void {
  queryClient.removeQueries({ predicate: (query) => query.queryKey[0] !== 'me' })
  queryClient.setQueryData(['me'], null)
}
