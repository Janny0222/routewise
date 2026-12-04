import { useMutation, useQueryClient } from '@tanstack/react-query'
import { Play } from 'lucide-react'
import { lazy, Suspense } from 'react'
import { Button } from '@/components/ui/button'
import { Skeleton } from '@/components/ui/skeleton'
import { FormAlert } from '@/features/auth/FormAlert'
import { EstimateNote } from '@/features/planner/ResultsPanel'
import { errorMessage } from '@/lib/api/errors'
import type { DriverRoute } from '@/lib/api/types'
import { SampleBadge } from '@/features/demo/SampleBadge'
import { formatDistance, formatDuration, formatPlanDate, routeStatusLabels } from '@/lib/labels'
import { driverApi, driverKeys, type StopUpdate } from './api'
import { StopCard } from './StopCard'

const PlannerMap = lazy(() => import('@/components/map/PlannerMap').then((m) => ({ default: m.PlannerMap })))

/** A driver's route: summary, map strip, Start, and the stops in order. */
export function RouteView({ workspaceId, route, timeZone }: { workspaceId: string; route: DriverRoute; timeZone: string }) {
  const queryClient = useQueryClient()
  // Whatever happens (success or a refused change), show the server's latest state.
  const refresh = () => queryClient.invalidateQueries({ queryKey: driverKeys.all(workspaceId) })
  const start = useMutation({ mutationFn: () => driverApi.start(workspaceId, route.route_id), onSettled: refresh })
  const record = useMutation({
    mutationFn: ({ stopId, body }: { stopId: string; body: StopUpdate }) => driverApi.setStop(workspaceId, stopId, body),
    onSettled: refresh,
  })
  const done = route.stops.filter((s) => s.status !== 'pending').length

  return (
    <section aria-label={`${route.vehicle_name} route`} className="space-y-3">
      <div className="bg-card rounded-2xl border p-4">
        <div className="flex items-start justify-between gap-3">
          <div className="min-w-0">
            <h2 className="text-lg font-bold">{route.vehicle_name}</h2>
            <p className="text-muted-foreground text-sm">
              {route.plan_name}
              {route.plan_date ? ` · ${formatPlanDate(route.plan_date)}` : ''}
            </p>
            {route.driver_name && <p className="text-sm">{route.driver_name}</p>}
            {route.sample && (
              <div className="mt-1.5">
                <SampleBadge label="Sample history" />
              </div>
            )}
          </div>
          <span className="bg-muted rounded-full px-2.5 py-1 text-xs font-semibold">{routeStatusLabels[route.status]}</span>
        </div>
        <p className="tabular mt-2 text-sm">
          {`${route.stops.length} stops · ${formatDistance(route.distance_m)} · ${formatDuration(route.drive_s + route.service_s)} planned`}
        </p>
        {route.status !== 'not_started' && (
          <p className="text-muted-foreground tabular text-xs">{`${done} of ${route.stops.length} done`}</p>
        )}
        {route.status === 'not_started' && (
          <Button className="mt-3 min-h-11 w-full" disabled={start.isPending} onClick={() => start.mutate()}>
            <Play aria-hidden="true" />
            Start route
          </Button>
        )}
      </div>

      <div className="h-48 overflow-hidden rounded-2xl border">
        <Suspense fallback={<Skeleton className="h-full w-full rounded-none" />}>
          <PlannerMap
            depot={{ lng: route.depot.lng, lat: route.depot.lat, name: route.depot.name }}
            stops={route.stops.map((s, i) => ({
              id: s.stop_id,
              lng: s.lng,
              lat: s.lat,
              label: s.reference,
              seq: i + 1,
              selected: s.status === 'pending',
              color: s.status === 'delivered' ? '#16a34a' : s.status === 'failed' ? '#dc2626' : undefined,
            }))}
            route={{
              coordinates: route.geometry.coordinates as number[][],
              estimated: route.geometry_source === 'straight_line_estimate',
            }}
            mode3d={false}
            onToggleStop={() => undefined}
            fitKey={route.route_id}
          />
        </Suspense>
      </div>
      {route.geometry_source === 'straight_line_estimate' && <EstimateNote />}

      {start.isError && <FormAlert>{errorMessage(start.error)}</FormAlert>}
      {record.isError && <FormAlert>{errorMessage(record.error)}</FormAlert>}

      <div className="space-y-2">
        {route.stops.map((s, i) => (
          <StopCard
            key={s.stop_id}
            stop={s}
            number={i + 1}
            canRecord={route.status === 'in_progress'}
            pending={record.isPending}
            timeZone={timeZone}
            onDelivered={() => record.mutate({ stopId: s.stop_id, body: { status: 'delivered' } })}
            onFailed={(reason, note) =>
              record.mutate({
                stopId: s.stop_id,
                body: note ? { status: 'failed', reason, note } : { status: 'failed', reason },
              })
            }
          />
        ))}
      </div>
    </section>
  )
}
