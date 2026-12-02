import { useQuery } from '@tanstack/react-query'
import { useParams } from 'react-router'
import { Skeleton } from '@/components/ui/skeleton'
import { FormAlert } from '@/features/auth/FormAlert'
import { useCurrentWorkspace } from '@/features/workspaces/context'
import { errorMessage } from '@/lib/api/errors'
import { driverApi, driverKeys } from './api'
import { RouteView } from './RouteView'

/** One route by link (dispatchers open it from the planner; drivers only their own). */
export function RoutePage() {
  const workspace = useCurrentWorkspace()
  const { routeId = '' } = useParams()
  const route = useQuery({
    queryKey: driverKeys.route(workspace.id, routeId),
    queryFn: () => driverApi.route(workspace.id, routeId),
  })

  return (
    <main className="mx-auto max-w-xl space-y-4 px-4 py-4 pb-24">
      {route.isPending ? (
        <Skeleton className="h-40 rounded-2xl" />
      ) : route.isError ? (
        <FormAlert>{errorMessage(route.error)}</FormAlert>
      ) : (
        <RouteView workspaceId={workspace.id} route={route.data} timeZone={workspace.timezone ?? 'Asia/Manila'} />
      )}
    </main>
  )
}
