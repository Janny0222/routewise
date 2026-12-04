import { Navigate, Outlet, useLocation, useSearchParams } from 'react-router'
import { safeNext } from '@/lib/safe-redirect'
import { useUiStore } from '@/stores/ui'
import { useMe } from './queries'

function FullPageLoading() {
  return (
    <output aria-live="polite" className="grid min-h-dvh place-items-center">
      <span className="text-muted-foreground text-sm">Loading RouteWise…</span>
    </output>
  )
}

/** Layout route: renders children only for signed-in users. */
export function RequireAuth() {
  const me = useMe()
  const location = useLocation()
  const signedOut = useUiStore((s) => s.signedOut)
  const demoExpired = useUiStore((s) => s.demoExpired)

  if (me.isPending) return <FullPageLoading />
  if (!me.data) {
    // Expired session: come back here after signing in. Deliberate sign-out: don't.
    // An expired demo sandbox is gone for good: no `next` back into it.
    const here = `${location.pathname}${location.search}`
    const to = signedOut
      ? '/login'
      : demoExpired
        ? '/login?expired=demo'
        : here === '/'
          ? '/login'
          : `/login?next=${encodeURIComponent(here)}`
    return <Navigate to={to} replace />
  }
  return <Outlet />
}

/** Layout route for sign-in/sign-up: signed-in users skip straight to `next`. */
export function RedirectIfAuthed() {
  const me = useMe()
  const [params] = useSearchParams()

  if (me.isPending) return <FullPageLoading />
  if (me.data) return <Navigate to={safeNext(params.get('next'))} replace />
  return <Outlet />
}
