import { useNavigate } from 'react-router'
import { useLogout } from '@/features/auth/queries'

export function initials(name: string): string {
  const parts = name.trim().split(/\s+/)
  return ((parts[0]?.[0] ?? '') + (parts.length > 1 ? (parts.at(-1)?.[0] ?? '') : '')).toUpperCase()
}

/** Sign out, then land on the sign-in page whatever the server said. */
export function useSignOut() {
  const logout = useLogout()
  const navigate = useNavigate()
  return () => logout.mutate(undefined, { onSettled: () => navigate('/login', { replace: true }) })
}
