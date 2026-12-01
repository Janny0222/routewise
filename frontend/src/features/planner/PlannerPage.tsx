import { useMutation, useQuery } from '@tanstack/react-query'
import {
  Box,
  ChevronDown,
  ChevronLeft,
  ChevronRight,
  ChevronUp,
  Info,
  Maximize,
  Route,
  ShieldCheck,
} from 'lucide-react'
import { lazy, Suspense, useEffect, useMemo, useState } from 'react'
import { Link } from 'react-router'
import { NativeSelect } from '@/components/NativeSelect'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Checkbox } from '@/components/ui/checkbox'
import { Skeleton } from '@/components/ui/skeleton'
import { FormAlert } from '@/features/auth/FormAlert'
import { deliveriesApi, needsLocation, useDeliverySummary } from '@/features/deliveries/api'
import { useVehicles, useWarehouses } from '@/features/fleet/queries'
import { useCurrentWorkspace } from '@/features/workspaces/context'
import { workspacePath } from '@/layouts/nav-items'
import { api } from '@/lib/api/client'
import { errorMessage } from '@/lib/api/errors'
import type { RoadAccess, RoutePreview } from '@/lib/api/types'
import { formatDistance, formatDuration, formatNumber } from '@/lib/labels'
import { canWriteResources } from '@/lib/permissions'
import { cn } from '@/lib/utils'
import { usePlannerStore } from './store'

const PlannerMap = lazy(() => import('@/components/map/PlannerMap').then((m) => ({ default: m.PlannerMap })))

function EstimateNote() {
  return (
    <p className="text-warning flex items-start gap-1.5 text-xs font-medium">
      <Info aria-hidden="true" className="mt-0.5 size-3.5 shrink-0" />
      Straight-line estimate, not road data. Real roads appear once openrouteservice is connected.
    </p>
  )
}

export function PlannerPage() {
  const workspace = useCurrentWorkspace()
  const canPlan = canWriteResources(workspace.role)
  const store = usePlannerStore()
  const depots = useWarehouses(workspace.id)
  const vehicles = useVehicles(workspace.id)
  const summary = useDeliverySummary(workspace.id)
  const deliveries = useQuery({
    queryKey: ['workspaces', workspace.id, 'deliveries', 'plannable'],
    queryFn: () =>
      deliveriesApi.list(workspace.id, {
        location_status: 'verified',
        status: ['pending', 'planned'],
        page_size: 100,
        sort: 'reference',
      }),
  })
  const [fitKey, setFitKey] = useState(0)

  // One planner per workspace: reset selections when switching workspaces.
  useEffect(() => {
    if (store.workspaceId !== workspace.id) store.reset(workspace.id)
  }, [store, workspace.id])

  const locatedDepots = (depots.data ?? []).filter((d) => d.lat !== null && d.lng !== null)
  const depot =
    locatedDepots.find((d) => d.id === store.warehouseId) ??
    locatedDepots.find((d) => d.is_default) ??
    locatedDepots[0] ??
    null
  const items = useMemo(() => deliveries.data?.items ?? [], [deliveries.data])
  const byId = useMemo(() => new Map(items.map((d) => [d.id, d])), [items])
  const selected = store.selected.filter((id) => byId.has(id))
  const selectionKey = `${depot?.id}|${selected.join(',')}`
  const selectedWeight = selected.reduce((sum, id) => sum + Number(byId.get(id)?.weight_kg ?? 0), 0)
  const capacity = (vehicles.data ?? [])
    .filter((v) => store.vehicleIds.includes(v.id))
    .reduce((sum, v) => sum + Number(v.capacity_kg), 0)
  const unlocated = needsLocation(summary.data)

  const check = useMutation({
    mutationFn: async () =>
      (await api.post<RoadAccess>(`/workspaces/${workspace.id}/routing/check`, {
        warehouse_id: depot?.id,
        delivery_ids: selected,
      })).data,
  })
  const preview = useMutation({
    mutationFn: async () =>
      (await api.post<RoutePreview>(`/workspaces/${workspace.id}/routing/preview`, {
        warehouse_id: depot?.id,
        delivery_ids: selected,
        return_to_depot: true,
      })).data,
    onSuccess: () => setFitKey((k) => k + 1),
  })
  // Each result describes the selection it was run for; hide it once that changes.
  // (One key per result: a newer preview must not revive an older check.)
  const [checkKey, setCheckKey] = useState('')
  const [previewKey, setPreviewKey] = useState('')
  const access = checkKey === selectionKey ? check.data : undefined
  const route = previewKey === selectionKey ? preview.data : undefined
  const seqOf = new Map(route ? selected.map((id, i) => [id, i + 1]) : [])
  const accessOf = new Map(access?.stops.map((s) => [s.delivery_id, s]) ?? [])

  const stops = items
    .filter((d) => d.lat !== null && d.lng !== null)
    .map((d) => ({
      id: d.id,
      lng: d.lng as number,
      lat: d.lat as number,
      label: d.reference,
      seq: seqOf.get(d.id) ?? null,
      selected: selected.includes(d.id),
    }))

  return (
    <div className="fixed inset-x-0 top-14 bottom-[calc(3.5rem+env(safe-area-inset-bottom))] lg:bottom-0">
      <Suspense fallback={<Skeleton className="h-full w-full rounded-none" />}>
        <PlannerMap
          depot={depot ? { lng: depot.lng as number, lat: depot.lat as number, name: depot.name } : null}
          stops={stops}
          route={route ? { coordinates: route.geometry.coordinates, estimated: route.estimated } : null}
          mode3d={store.mode3d}
          onToggleStop={store.toggleDelivery}
          fitKey={fitKey}
        />
      </Suspense>

      <div className="glass absolute top-3 right-3 flex gap-1 rounded-xl p-1">
        <Button size="sm" variant={store.mode3d ? 'ghost' : 'secondary'} aria-pressed={!store.mode3d} onClick={() => store.setMode3d(false)}>
          2D
        </Button>
        <Button size="sm" variant={store.mode3d ? 'secondary' : 'ghost'} aria-pressed={store.mode3d} onClick={() => store.setMode3d(true)}>
          <Box aria-hidden="true" />
          3D
        </Button>
        <Button size="sm" variant="ghost" onClick={() => setFitKey((k) => k + 1)}>
          <Maximize aria-hidden="true" />
          Fit
        </Button>
      </div>

      {/*
        Desktop: a floating panel on the left; collapsed, it slides away leaving a strip
        with the toggle. Phone: a bottom sheet over the map; collapsed, only its header
        shows. Whatever is hidden is `inert` (out of the tab order and screen readers).
      */}
      <aside
        aria-label="Plan settings"
        className={cn(
          'glass absolute z-10 flex flex-col overflow-hidden transition-transform duration-300',
          'inset-x-0 bottom-0 max-h-[70%] rounded-t-2xl',
          'lg:inset-x-auto lg:top-3 lg:bottom-auto lg:left-3 lg:max-h-[calc(100%-1.5rem)] lg:w-96 lg:rounded-2xl',
          !store.panelOpen && 'max-lg:translate-y-[calc(100%-4.5rem)] lg:-translate-x-[calc(100%-3.25rem)]',
        )}
      >
        <div className="flex items-start gap-2 border-b p-4">
          <div className="min-w-0 flex-1">
            <h1 className="text-lg font-bold tracking-tight">Route planner</h1>
            <p className="text-muted-foreground mt-0.5 text-xs" inert={!store.panelOpen}>
              Check road access and preview a route. Automatic optimization arrives in the next update.
            </p>
          </div>
          <Button
            variant="ghost"
            size="icon"
            className="shrink-0"
            aria-label={store.panelOpen ? 'Hide plan panel' : 'Show plan panel'}
            aria-expanded={store.panelOpen}
            onClick={() => store.setPanelOpen(!store.panelOpen)}
          >
            {store.panelOpen ? (
              <>
                <ChevronDown aria-hidden="true" className="lg:hidden" />
                <ChevronLeft aria-hidden="true" className="max-lg:hidden" />
              </>
            ) : (
              <>
                <ChevronUp aria-hidden="true" className="lg:hidden" />
                <ChevronRight aria-hidden="true" className="max-lg:hidden" />
              </>
            )}
          </Button>
        </div>

        <div className="flex-1 space-y-5 overflow-y-auto p-4" inert={!store.panelOpen}>
          {depots.isPending ? (
            <Skeleton className="h-10" />
          ) : !depot ? (
            <div className="bg-card rounded-lg border p-3 text-sm">
              <p className="font-semibold">Set your depot’s location to start planning.</p>
              <Link to={workspacePath(workspace.id, 'fleet/depots')} className="text-primary font-semibold underline-offset-4 hover:underline">
                Go to depots
              </Link>
            </div>
          ) : (
            <NativeSelect label="Start and end at" value={depot.id} onChange={(e) => store.setWarehouse(e.target.value)}>
              {locatedDepots.map((d) => (
                <option key={d.id} value={d.id}>{d.name}</option>
              ))}
            </NativeSelect>
          )}

          <section aria-labelledby="planner-deliveries">
            <div className="mb-2 flex items-center justify-between">
              <h2 id="planner-deliveries" className="text-sm font-bold">Deliveries</h2>
              {items.length > 0 && (
                <Button variant="link" size="sm" className="h-auto p-0" onClick={() => store.setSelected(selected.length === items.length ? [] : items.map((d) => d.id))}>
                  {selected.length === items.length ? 'Clear' : 'Select all'}
                </Button>
              )}
            </div>
            {deliveries.isPending ? (
              <Skeleton className="h-24" />
            ) : items.length === 0 ? (
              <p className="text-muted-foreground text-sm">
                No located deliveries waiting.{' '}
                <Link to={workspacePath(workspace.id, 'deliveries')} className="text-primary font-semibold">Add or import deliveries</Link>.
              </p>
            ) : (
              <fieldset className="bg-card max-h-64 divide-y overflow-y-auto rounded-lg border">
                <legend className="sr-only">Deliveries to route</legend>
                {items.map((d) => {
                  const a = accessOf.get(d.id)
                  const seq = seqOf.get(d.id)
                  return (
                    <label key={d.id} className="hover:bg-muted/60 flex cursor-pointer items-start gap-2.5 p-2.5 text-sm">
                      <Checkbox
                        checked={selected.includes(d.id)}
                        onCheckedChange={() => store.toggleDelivery(d.id)}
                        aria-label={`${d.reference} ${d.customer_name}`}
                        className="mt-0.5"
                      />
                      <span className="min-w-0 flex-1">
                        <span className="flex items-center gap-1.5">
                          {seq && <Badge className="h-5 px-1.5 font-mono">{seq}</Badge>}
                          <span className="font-mono text-xs font-semibold">{d.reference}</span>
                        </span>
                        <span className="block truncate">{d.customer_name}</span>
                        {a && (
                          a.reachable ? (
                            <span className="text-muted-foreground tabular block text-xs">
                              {formatDistance(a.from_depot_m)} from depot, {formatDuration(a.from_depot_s)}
                            </span>
                          ) : (
                            <span className="text-destructive block text-xs font-medium">{a.issue}</span>
                          )
                        )}
                      </span>
                      <span className="text-muted-foreground tabular text-xs">{formatNumber(d.weight_kg)} kg</span>
                    </label>
                  )
                })}
              </fieldset>
            )}
            {unlocated > 0 && (
              <p className="text-muted-foreground mt-2 text-xs">
                {unlocated === 1 ? '1 delivery has no location yet' : `${unlocated} deliveries have no location yet`} and can’t be routed.{' '}
                <Link to={workspacePath(workspace.id, 'deliveries')} className="text-primary font-semibold">Fix locations</Link>
              </p>
            )}
          </section>

          <section aria-labelledby="planner-vehicles">
            <h2 id="planner-vehicles" className="mb-2 text-sm font-bold">Vehicles</h2>
            {(vehicles.data ?? []).filter((v) => v.status === 'available').length === 0 ? (
              <p className="text-muted-foreground text-sm">
                No available vehicles. <Link to={workspacePath(workspace.id, 'fleet/vehicles')} className="text-primary font-semibold">Add one</Link>.
              </p>
            ) : (
              <div className="grid gap-1.5">
                {(vehicles.data ?? []).filter((v) => v.status === 'available').map((v) => (
                  <label key={v.id} className="bg-card flex items-center gap-2.5 rounded-lg border p-2.5 text-sm">
                    <Checkbox checked={store.vehicleIds.includes(v.id)} onCheckedChange={() => store.toggleVehicle(v.id)} aria-label={v.name} />
                    <span className="flex-1 font-medium">{v.name}</span>
                    <span className="text-muted-foreground tabular text-xs">{formatNumber(v.capacity_kg)} kg</span>
                  </label>
                ))}
              </div>
            )}
          </section>
        </div>

        <div className="space-y-3 border-t p-4" inert={!store.panelOpen}>
          <p className="text-sm font-semibold">
            {selected.length === 1 ? '1 stop' : `${selected.length} stops`}, {formatNumber(selectedWeight)} kg
          </p>
          {store.vehicleIds.length > 0 && (
            <p className={cn('text-xs', capacity < selectedWeight ? 'text-destructive font-medium' : 'text-muted-foreground')}>
              Selected vehicles carry {formatNumber(capacity)} kg
              {capacity < selectedWeight ? ' — not enough for these deliveries.' : '.'}
            </p>
          )}
          {check.isError && <FormAlert>{errorMessage(check.error)}</FormAlert>}
          {preview.isError && <FormAlert>{errorMessage(preview.error)}</FormAlert>}
          {access && (
            <div className="space-y-1 text-xs">
              <p className={cn('flex items-center gap-1.5 font-semibold', access.unreachable_count ? 'text-destructive' : 'text-success')}>
                <ShieldCheck aria-hidden="true" className="size-4" />
                {access.unreachable_count === 0
                  ? 'Every stop is reachable from the depot.'
                  : `${access.unreachable_count} stop${access.unreachable_count === 1 ? '' : 's'} can’t be reached.`}
              </p>
              {access.estimated && !route && <EstimateNote />}
            </div>
          )}
          {route && (
            <section aria-label="Route preview" className="bg-card rounded-lg border p-3">
              <div className="flex items-baseline gap-4">
                <span className="tabular text-lg font-semibold">{formatDistance(route.distance_m)}</span>
                <span className="tabular text-muted-foreground">{formatDuration(route.duration_s)}</span>
              </div>
              <p className="text-muted-foreground mt-1 text-xs">
                Driving time only, in the order you picked the stops, returning to the depot. Not optimized.
              </p>
              {route.estimated ? (
                <div className="mt-1.5"><EstimateNote /></div>
              ) : (
                <p className="text-muted-foreground mt-1.5 text-[11px]">
                  Road data ©{' '}
                  <a className="underline" href="https://openrouteservice.org/" target="_blank" rel="noreferrer">
                    openrouteservice
                  </a>{' '}
                  by HeiGIT · Map data © OpenStreetMap contributors
                </p>
              )}
            </section>
          )}
          {canPlan && (
            <div className="grid grid-cols-2 gap-2">
              <Button
                variant="outline"
                disabled={!depot || selected.length === 0 || check.isPending}
                onClick={() => {
                  const key = selectionKey
                  check.mutate(undefined, { onSuccess: () => setCheckKey(key) })
                }}
              >
                <ShieldCheck aria-hidden="true" />
                Check road access
              </Button>
              <Button
                disabled={!depot || selected.length === 0 || preview.isPending}
                onClick={() => {
                  const key = selectionKey
                  preview.mutate(undefined, { onSuccess: () => setPreviewKey(key) })
                }}
              >
                <Route aria-hidden="true" />
                Preview route
              </Button>
            </div>
          )}
        </div>
      </aside>
    </div>
  )
}
