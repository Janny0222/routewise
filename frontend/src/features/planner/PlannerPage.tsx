import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import {
  Box,
  ChevronDown,
  ChevronLeft,
  ChevronRight,
  ChevronUp,
  Maximize,
  Route,
  ShieldCheck,
  Sparkles,
} from 'lucide-react'
import { lazy, Suspense, useEffect, useMemo, useState } from 'react'
import { Link, useNavigate, useParams } from 'react-router'
import { NativeSelect } from '@/components/NativeSelect'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Checkbox } from '@/components/ui/checkbox'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { Skeleton } from '@/components/ui/skeleton'
import { FormAlert } from '@/features/auth/FormAlert'
import { deliveriesApi, needsLocation, useDeliverySummary } from '@/features/deliveries/api'
import { SampleBadge } from '@/features/demo/SampleBadge'
import { useVehicles, useWarehouses } from '@/features/fleet/queries'
import { useCurrentWorkspace } from '@/features/workspaces/context'
import { workspacePath } from '@/layouts/nav-items'
import { api } from '@/lib/api/client'
import { errorMessage } from '@/lib/api/errors'
import type { RoadAccess, RoutePreview } from '@/lib/api/types'
import {
  DISPATCHED_PLAN_STATUSES,
  objectiveLabels,
  todayIn,
  formatDistance,
  formatDuration,
  formatNumber,
  vehicleColor,
} from '@/lib/labels'
import { canWriteResources } from '@/lib/permissions'
import { cn } from '@/lib/utils'
import { isActiveJob, newIdempotencyKey, planKeys, plansApi, useJob, usePlan, useResults } from './api'
import { OptimizeProgress } from './OptimizeProgress'
import { PublishPanel } from './PublishPanel'
import { EstimateNote, ResultsPanel, RoadCredit } from './ResultsPanel'
import { RouteProgress } from './RouteProgress'
import { type Objective, usePlannerStore } from './store'

const PlannerMap = lazy(() => import('@/components/map/PlannerMap').then((m) => ({ default: m.PlannerMap })))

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
  const timeZone = workspace.timezone ?? 'Asia/Manila'
  const planDate = store.planDate ?? todayIn(timeZone)
  const { planId } = useParams()
  const navigate = useNavigate()
  const queryClient = useQueryClient()
  const plan = usePlan(workspace.id, planId)
  const [jobId, setJobId] = useState<string | null>(null)
  // The run started here, else the plan's running one, else its last finished one — so a
  // failure or cancel that ends after a reload still shows its message.
  const trackedJobId = jobId ?? plan.data?.active_job?.id ?? plan.data?.last_job?.id ?? null
  const job = useJob(workspace.id, trackedJobId)
  const running = job.data ? isActiveJob(job.data) : Boolean(trackedJobId)
  // Published plans are frozen: no selection changes, no re-optimizing.
  const locked = (DISPATCHED_PLAN_STATUSES as readonly string[]).includes(plan.data?.status ?? '')
  const results = useResults(
    workspace.id,
    planId,
    plan.data?.status === 'ready' || locked,
  )

  // One planner per workspace: reset selections when switching workspaces.
  useEffect(() => {
    if (store.workspaceId !== workspace.id) store.reset(workspace.id)
  }, [store, workspace.id])

  // Opening a saved plan (e.g. after a reload) restores its selections once.
  useEffect(() => {
    if (plan.data && store.planId !== plan.data.id) store.hydrate(plan.data)
  }, [plan.data, store])

  // When the tracked job finishes, refresh the plan and its results.
  const jobStatus = job.data?.status
  useEffect(() => {
    if (!planId || !jobStatus || jobStatus === 'queued' || jobStatus === 'processing') return
    void queryClient.invalidateQueries({ queryKey: planKeys.plan(workspace.id, planId) })
    void queryClient.invalidateQueries({ queryKey: planKeys.results(workspace.id, planId) })
  }, [jobStatus, planId, queryClient, workspace.id])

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
  const optimize = useMutation({
    mutationFn: async () => {
      const body = {
        warehouse_id: depot?.id as string,
        delivery_ids: selected,
        vehicle_ids: store.vehicleIds,
        allow_drops: store.allowDrops,
        plan_date: planDate,
        objective: store.objective,
      }
      const saved = planId
        ? await plansApi.update(workspace.id, planId, body)
        : await plansApi.create(workspace.id, { name: 'Route plan', ...body })
      store.setPlanId(saved.id)
      if (!planId) void navigate(workspacePath(workspace.id, `planner/${saved.id}`), { replace: true })
      return plansApi.optimize(workspace.id, saved.id, newIdempotencyKey())
    },
    onSuccess: (started) => {
      queryClient.setQueryData(planKeys.job(workspace.id, started.id), started)
      setJobId(started.id)
      store.setView('optimized')
    },
  })
  const cancel = useMutation({
    mutationFn: () => plansApi.cancel(workspace.id, trackedJobId as string),
    onSuccess: (cancelled) => queryClient.setQueryData(planKeys.job(workspace.id, cancelled.id), cancelled),
  })
  const result = results.data ?? null
  const savedSelection = plan.data
    ? [
        plan.data.warehouse_id,
        plan.data.delivery_ids.join(','),
        plan.data.vehicle_ids.join(','),
        plan.data.allow_drops,
        plan.data.plan_date,
        plan.data.objective,
      ].join('|')
    : ''
  const localSelection = [
    depot?.id,
    selected.join(','),
    store.vehicleIds.join(','),
    store.allowDrops,
    planDate,
    store.objective,
  ].join('|')
  // A published plan can't change (the server refuses), so its result is never stale —
  // even though its deliveries have left the "plannable" list the planner shows.
  const resultStale = Boolean(result && plan.data && !locked && savedSelection !== localSelection)
  const finished = job.data && !running ? job.data : null
  const showingResult = Boolean(result && !running)
  const vehicleIndex = new Map(result?.optimized.routes.map((r, i) => [r.vehicle_id, i]) ?? [])
  const resultStops = new Map<string, { seq: number; color: string }>()
  if (showingResult && result) {
    const shown = store.view === 'baseline' ? result.baseline.routes : result.optimized.routes
    shown.forEach((r) =>
      r.stops.forEach((st, n) =>
        resultStops.set(st.delivery_id, {
          seq: n + 1,
          color: store.view === 'baseline' ? '#64748b' : vehicleColor(vehicleIndex.get(r.vehicle_id) ?? 0),
        }),
      ),
    )
  }
  // Each result describes the selection it was run for; hide it once that changes.
  // (One key per result: a newer preview must not revive an older check.)
  const [checkKey, setCheckKey] = useState('')
  const [previewKey, setPreviewKey] = useState('')
  const access = checkKey === selectionKey ? check.data : undefined
  const route = previewKey === selectionKey ? preview.data : undefined
  const seqOf = new Map(route ? selected.map((id, i) => [id, i + 1]) : [])
  const accessOf = new Map(access?.stops.map((s) => [s.delivery_id, s]) ?? [])

  // A dispatched plan's stops come from its result (they're no longer plannable).
  const stops =
    locked && result
      ? (store.view === 'baseline' ? result.baseline.routes : result.optimized.routes).flatMap((r) =>
          r.stops.map((s) => ({
            id: s.delivery_id,
            lng: s.lng,
            lat: s.lat,
            label: s.reference,
            seq: resultStops.get(s.delivery_id)?.seq ?? null,
            selected: true,
            color: resultStops.get(s.delivery_id)?.color,
          })),
        )
      : items
          .filter((d) => d.lat !== null && d.lng !== null)
          .map((d) => ({
            id: d.id,
            lng: d.lng as number,
            lat: d.lat as number,
            label: d.reference,
            seq: resultStops.get(d.id)?.seq ?? seqOf.get(d.id) ?? null,
            selected: selected.includes(d.id),
            color: resultStops.get(d.id)?.color,
          }))

  return (
    <div className="fixed inset-x-0 top-[calc(3.5rem+var(--demo-banner-h,0px))] bottom-[calc(3.5rem+env(safe-area-inset-bottom))] lg:bottom-0">
      <Suspense fallback={<Skeleton className="h-full w-full rounded-none" />}>
        <PlannerMap
          depot={depot ? { lng: depot.lng as number, lat: depot.lat as number, name: depot.name } : null}
          stops={stops}
          route={!showingResult && route ? { coordinates: route.geometry.coordinates, estimated: route.estimated } : null}
          results={
            showingResult && result
              ? {
                  view: store.view,
                  routes: result.optimized.routes.map((r, i) => ({
                    coordinates: r.geometry.coordinates as number[][],
                    color: vehicleColor(i),
                    estimated: r.geometry_source === 'straight_line_estimate',
                  })),
                  baseline: result.baseline.routes.map((r) => ({ coordinates: r.geometry.coordinates as number[][] })),
                }
              : null
          }
          mode3d={store.mode3d}
          onToggleStop={store.toggleDelivery}
          fitKey={`${fitKey}:${result?.job_id ?? ''}`}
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
            <div className="flex flex-wrap items-center gap-2">
              <h1 className="text-lg font-bold tracking-tight">Route planner</h1>
              {plan.data?.sample && <SampleBadge label="Sample history" />}
            </div>
            <p className="text-muted-foreground mt-0.5 text-xs" inert={!store.panelOpen}>
              Pick a depot, deliveries and vehicles, then optimize. Results are the best found in the time limit.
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
          {showingResult && result && (
            <ResultsPanel
              results={result}
              stale={resultStale}
              view={store.view}
              onView={store.setView}
              currency={workspace.currency ?? 'PHP'}
              timeZone={timeZone}
            />
          )}
          {showingResult && result && plan.data && locked && (
            <RouteProgress workspaceId={workspace.id} plan={plan.data} routes={result.optimized.routes} canPlan={canPlan} />
          )}
          {showingResult && result && plan.data?.status === 'ready' && !resultStale && canPlan && result.optimized.routes.length > 0 && (
            <PublishPanel
              workspaceId={workspace.id}
              planId={plan.data.id}
              routes={result.optimized.routes}
              planDate={plan.data.plan_date ?? planDate}
            />
          )}
          <fieldset disabled={locked} className="m-0 min-w-0 space-y-5 border-0 p-0">
            <legend className="sr-only">Plan selections</legend>
            <div className="grid grid-cols-2 gap-2">
              <div className="grid gap-1.5">
                <Label htmlFor="planner-date">Date</Label>
                <Input
                  id="planner-date"
                  type="date"
                  value={planDate}
                  onChange={(e) => e.target.value && store.setPlanDate(e.target.value)}
                />
              </div>
              <NativeSelect
                label="Optimize for"
                value={store.objective}
                onChange={(e) => store.setObjective(e.target.value as Objective)}
              >
                {Object.entries(objectiveLabels).map(([value, label]) => (
                  <option key={value} value={value}>{label}</option>
                ))}
              </NativeSelect>
            </div>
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
          </fieldset>
        </div>

        <div className="space-y-3 border-t p-4" inert={!store.panelOpen}>
          {locked && plan.data ? (
            <p className="text-sm font-semibold">
              {plan.data.delivery_ids.length === 1 ? '1 stop in this plan' : `${plan.data.delivery_ids.length} stops in this plan`}
            </p>
          ) : (
            <p className="text-sm font-semibold">
              {selected.length === 1 ? '1 stop' : `${selected.length} stops`}, {formatNumber(selectedWeight)} kg
            </p>
          )}
          {!locked && store.vehicleIds.length > 0 && (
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
          {route && !showingResult && (
            <section aria-label="Route preview" className="bg-card rounded-lg border p-3">
              <div className="flex items-baseline gap-4">
                <span className="tabular text-lg font-semibold">{formatDistance(route.distance_m)}</span>
                <span className="tabular text-muted-foreground">{formatDuration(route.duration_s)}</span>
              </div>
              <p className="text-muted-foreground mt-1 text-xs">
                Driving time only, in the order you picked the stops, returning to the depot. Not optimized.
              </p>
              <div className="mt-1.5">{route.estimated ? <EstimateNote /> : <RoadCredit />}</div>
            </section>
          )}
          {running && job.data && (
            <OptimizeProgress job={job.data} onCancel={() => cancel.mutate()} cancelling={cancel.isPending} />
          )}
          {optimize.isError && <FormAlert>{errorMessage(optimize.error)}</FormAlert>}
          {cancel.isError && <FormAlert>{errorMessage(cancel.error)}</FormAlert>}
          {finished?.status === 'failed' && (
            <div className="space-y-2">
              <FormAlert>{finished.error_message ?? 'Optimization failed.'}</FormAlert>
              {['INFEASIBLE', 'NO_SOLUTION_FOUND'].includes(finished.error_code ?? '') && !store.allowDrops && (
                <Button size="sm" variant="outline" onClick={() => store.setAllowDrops(true)}>
                  Allow dropping deliveries
                </Button>
              )}
            </div>
          )}
          {finished?.status === 'cancelled' && <p className="text-muted-foreground text-xs">Optimization cancelled.</p>}
          {locked && (
            <p className="text-muted-foreground text-xs">Published plans can’t be changed — unpublish first.</p>
          )}
          {canPlan && (
            <div className="flex items-start gap-2 text-xs">
              <Checkbox
                id="planner-allow-drops"
                disabled={locked}
                checked={store.allowDrops}
                onCheckedChange={(v) => store.setAllowDrops(v === true)}
                aria-label="Allow leaving deliveries out if they don't fit"
                className="mt-0.5"
              />
              <label htmlFor="planner-allow-drops">
                Allow leaving deliveries out if they don’t fit (they’re listed as unassigned)
              </label>
            </div>
          )}
          {canPlan && (
            <Button
              className="w-full"
              disabled={locked || !depot || selected.length === 0 || store.vehicleIds.length === 0 || running || optimize.isPending}
              onClick={() => optimize.mutate()}
            >
              <Sparkles aria-hidden="true" />
              Optimize
            </Button>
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
                variant="outline"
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
