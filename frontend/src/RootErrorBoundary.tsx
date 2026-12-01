import { RefreshCw } from 'lucide-react'
import { Link, useRouteError } from 'react-router'
import { Logo } from '@/components/Logo'
import { Button } from '@/components/ui/button'
import { useApplyTheme } from '@/hooks/use-theme'

/** A page's code chunk is gone, usually because a new version was deployed while
 *  this tab was open. Reloading fetches the new chunk names. */
function isChunkLoadError(error: unknown): boolean {
  const message = error instanceof Error ? error.message : String(error)
  return /dynamically imported module|Importing a module script failed|error loading dynamically imported|ChunkLoadError/i.test(
    message,
  )
}

/** Route-level error screen: never React Router's developer page, never a stack trace. */
export function RootErrorBoundary() {
  const error = useRouteError()
  useApplyTheme()
  const updated = isChunkLoadError(error)

  if (import.meta.env.DEV) console.error(error)

  return (
    <main className="mx-auto flex min-h-dvh max-w-md flex-col justify-center gap-6 px-4 py-10">
      <Logo />
      <div>
        <h1 className="text-2xl font-bold tracking-tight">
          {updated ? 'RouteWise was updated' : 'Something went wrong'}
        </h1>
        <p className="text-muted-foreground mt-2 text-sm">
          {updated
            ? 'A newer version is available. Reload to continue where you left off.'
            : 'This page hit an unexpected error. Reload to try again, or go back to the start.'}
        </p>
      </div>
      <div className="flex flex-wrap gap-2">
        <Button onClick={() => window.location.reload()}>
          <RefreshCw aria-hidden="true" />
          Reload
        </Button>
        <Button asChild variant="outline">
          <Link to="/" reloadDocument>
            Go to start
          </Link>
        </Button>
      </div>
    </main>
  )
}

/** Shown while a lazy page's first chunk downloads. */
export function RouteLoading() {
  return (
    <output aria-live="polite" className="grid min-h-dvh place-items-center">
      <span className="text-muted-foreground text-sm">Loading RouteWise…</span>
    </output>
  )
}
