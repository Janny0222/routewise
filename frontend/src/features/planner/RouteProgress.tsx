import { useMutation, useQueryClient } from '@tanstack/react-query'
import { Link } from 'react-router'
import { Button } from '@/components/ui/button'
import { FormAlert } from '@/features/auth/FormAlert'
import { workspacePath } from '@/layouts/nav-items'
import { errorMessage } from '@/lib/api/errors'
import type { PlanRoute, RoutePlan } from '@/lib/api/types'
import { planBanner, routeStatusLabels, stopStatusLabels, vehicleColor } from '@/lib/labels'
import { cn } from '@/lib/utils'
import { dispatchApi, planKeys } from './api'

/** A dispatched plan: who drives what, and how far each route has got. */
export function RouteProgress({
  workspaceId,
  plan,
  routes,
  canPlan,
}: {
  workspaceId: string
  plan: RoutePlan
  routes: PlanRoute[]
  canPlan: boolean
}) {
  const queryClient = useQueryClient()
  const untouched = routes.every((r) => r.status === 'not_started')
  const unpublish = useMutation({
    mutationFn: () => dispatchApi.unpublish(workspaceId, plan.id),
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: planKeys.plan(workspaceId, plan.id) })
      await queryClient.invalidateQueries({ queryKey: planKeys.results(workspaceId, plan.id) })
    },
  })

  return (
    <section aria-label="Route progress" className="space-y-2">
      <p className="bg-primary/10 text-primary rounded-md px-2.5 py-1.5 text-xs font-semibold">
        {planBanner(plan.status, plan.plan_date)}
      </p>
      {routes.map((r, i) => {
        const done = r.stops.filter((s) => s.status !== 'pending').length
        return (
          <article key={r.route_id} aria-label={r.vehicle_name} className="bg-card rounded-lg border p-2.5 text-xs">
            <div className="flex items-center gap-2">
              <span aria-hidden="true" className="size-3 shrink-0 rounded-full" style={{ backgroundColor: vehicleColor(i) }} />
              <span className="flex-1 text-sm font-semibold">{r.vehicle_name}</span>
              <span className="text-muted-foreground">{routeStatusLabels[r.status]}</span>
            </div>
            <div className="mt-1 flex items-center justify-between gap-2">
              <span>{r.driver_name ?? 'No driver'}</span>
              <span className="tabular text-muted-foreground">{`${done} of ${r.stops.length} stops`}</span>
            </div>
            <ol className="mt-1.5 flex flex-wrap gap-1" aria-label={`${r.vehicle_name} stops`}>
              {r.stops.map((s, n) => (
                <li
                  key={s.stop_id}
                  className={cn(
                    'rounded px-1.5 py-0.5 font-mono',
                    s.status === 'delivered' && 'bg-success/15 text-success',
                    s.status === 'failed' && 'bg-destructive/15 text-destructive',
                    s.status === 'pending' && 'bg-muted',
                  )}
                >
                  {n + 1}. {s.reference}
                  {s.status !== 'pending' && <span className="ml-1 font-sans">{stopStatusLabels[s.status]}</span>}
                </li>
              ))}
            </ol>
            <Link
              to={workspacePath(workspaceId, `routes/${r.route_id}`)}
              className="text-primary mt-1.5 inline-block font-semibold underline-offset-4 hover:underline"
            >
              Open route
            </Link>
          </article>
        )
      })}
      {unpublish.isError && <FormAlert>{errorMessage(unpublish.error)}</FormAlert>}
      {canPlan && plan.status === 'published' && untouched && (
        <Button variant="outline" size="sm" className="w-full" disabled={unpublish.isPending} onClick={() => unpublish.mutate()}>
          Unpublish
        </Button>
      )}
    </section>
  )
}
