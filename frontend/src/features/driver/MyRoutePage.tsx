import { useQuery } from '@tanstack/react-query'
import { Truck } from 'lucide-react'
import { Skeleton } from '@/components/ui/skeleton'
import { FormAlert } from '@/features/auth/FormAlert'
import { useCurrentWorkspace } from '@/features/workspaces/context'
import { errorMessage } from '@/lib/api/errors'
import { formatPlanDate, todayIn } from '@/lib/labels'
import { driverApi, driverKeys } from './api'
import { RouteView } from './RouteView'

/** The driver's home: today's routes (today in the workspace's time zone). */
export function MyRoutePage() {
  const workspace = useCurrentWorkspace()
  const timeZone = workspace.timezone ?? 'Asia/Manila'
  const today = todayIn(timeZone)
  const routes = useQuery({
    queryKey: driverKeys.mine(workspace.id, today),
    queryFn: () => driverApi.myRoutes(workspace.id, today),
  })

  return (
    <main className="mx-auto max-w-xl space-y-4 px-4 py-4 pb-24">
      <header>
        <p className="text-muted-foreground text-sm">Today · {formatPlanDate(today)}</p>
        <h1 className="text-2xl font-bold tracking-tight">My route</h1>
      </header>
      {routes.isPending ? (
        <Skeleton className="h-40 rounded-2xl" />
      ) : routes.isError ? (
        <FormAlert>{errorMessage(routes.error)}</FormAlert>
      ) : routes.data.length === 0 ? (
        <div className="bg-card grid place-items-center gap-2 rounded-2xl border p-8 text-center">
          <Truck aria-hidden="true" className="text-muted-foreground size-8" />
          <p className="font-semibold">No route assigned for today</p>
          <p className="text-muted-foreground text-sm">When your dispatcher publishes a plan for you, it shows up here.</p>
        </div>
      ) : (
        routes.data.map((r) => <RouteView key={r.route_id} workspaceId={workspace.id} route={r} timeZone={timeZone} />)
      )}
    </main>
  )
}
