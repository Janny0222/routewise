import { useMutation, useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { Link } from 'react-router'
import { NativeSelect } from '@/components/NativeSelect'
import { Button } from '@/components/ui/button'
import { FormAlert } from '@/features/auth/FormAlert'
import { useDrivers } from '@/features/fleet/queries'
import { workspacePath } from '@/layouts/nav-items'
import { errorMessage } from '@/lib/api/errors'
import type { PlanRoute, RoutePlan } from '@/lib/api/types'
import { planBanner, routeStatusLabels, stopStatusLabels, vehicleColor } from '@/lib/labels'
import { cn } from '@/lib/utils'
import { dispatchApi, planKeys, routeActions } from './api'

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
  const drivers = useDrivers(workspaceId)
  const available = (drivers.data ?? []).filter((d) => d.status === 'available')
  const refresh = () => queryClient.invalidateQueries({ queryKey: planKeys.results(workspaceId, plan.id) })
  const assign = useMutation({
    mutationFn: ({ routeId, driverId }: { routeId: string; driverId: string }) =>
      routeActions.assign(workspaceId, routeId, driverId),
    onSettled: refresh,
  })
  // Failed deliveries go back to pending from here so they can be planned again.
  const [returned, setReturned] = useState<string[]>([])
  const giveBack = useMutation({
    mutationFn: (deliveryId: string) =>
      routeActions.returnToPending(workspaceId, deliveryId, 'Returned to pending to plan again'),
    onSuccess: (_data, deliveryId) => setReturned((ids) => [...ids, deliveryId]),
  })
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
              {canPlan && r.status !== 'completed' ? (
                <NativeSelect
                  label={`Driver for ${r.vehicle_name}`}
                  className="h-8 text-xs"
                  value={r.driver_id ?? ''}
                  disabled={assign.isPending}
                  onChange={(e) => e.target.value && assign.mutate({ routeId: r.route_id, driverId: e.target.value })}
                >
                  {!r.driver_id && <option value="">No driver</option>}
                  {r.driver_id && !available.some((d) => d.id === r.driver_id) && (
                    <option value={r.driver_id}>{r.driver_name ?? 'Unavailable driver'}</option>
                  )}
                  {available.map((d) => (
                    <option key={d.id} value={d.id}>{d.name}</option>
                  ))}
                </NativeSelect>
              ) : (
                <span>{r.driver_name ?? 'No driver'}</span>
              )}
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
            {canPlan &&
              r.stops
                .filter((s) => s.status === 'failed')
                .map((s) =>
                  returned.includes(s.delivery_id) ? (
                    <p key={s.delivery_id} className="text-muted-foreground mt-1">{`${s.reference} is pending again.`}</p>
                  ) : (
                    <Button
                      key={s.delivery_id}
                      variant="link"
                      size="sm"
                      className="h-auto p-0 text-xs"
                      disabled={giveBack.isPending}
                      onClick={() => giveBack.mutate(s.delivery_id)}
                    >
                      {`Return ${s.reference} to pending`}
                    </Button>
                  ),
                )}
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
      {assign.isError && <FormAlert>{errorMessage(assign.error)}</FormAlert>}
      {giveBack.isError && <FormAlert>{errorMessage(giveBack.error)}</FormAlert>}
      {canPlan && plan.status === 'published' && untouched && (
        <Button variant="outline" size="sm" className="w-full" disabled={unpublish.isPending} onClick={() => unpublish.mutate()}>
          Unpublish
        </Button>
      )}
    </section>
  )
}
