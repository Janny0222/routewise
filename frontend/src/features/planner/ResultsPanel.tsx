import { Info, Sparkles } from 'lucide-react'
import type { PlanResults } from '@/lib/api/types'
import { formatClock, formatDistance, formatDuration, formatMoney, formatNumber, vehicleColor } from '@/lib/labels'
import { cn } from '@/lib/utils'
import { Comparison } from './Comparison'
import type { ResultView } from './store'
import { UnassignedList } from './UnassignedList'

export function EstimateNote() {
  return (
    <p className="text-warning flex items-start gap-1.5 text-xs font-medium">
      <Info aria-hidden="true" className="mt-0.5 size-3.5 shrink-0" />
      Straight-line estimate, not road data. Real roads appear once openrouteservice is connected.
    </p>
  )
}

export function RoadCredit() {
  return (
    <p className="text-muted-foreground text-[11px]">
      Road data ©{' '}
      <a className="underline" href="https://openrouteservice.org/" target="_blank" rel="noreferrer">
        openrouteservice
      </a>{' '}
      by HeiGIT · Map data © OpenStreetMap contributors
    </p>
  )
}

/** The latest optimization result: label, per-vehicle routes, unassigned, comparison. */
export function ResultsPanel({
  results,
  stale,
  view,
  onView,
  currency,
  timeZone,
}: {
  results: PlanResults
  stale: boolean
  view: ResultView
  onView: (view: ResultView) => void
  currency: string
  timeZone: string
}) {
  const routes = results.optimized.routes
  const anyEstimate = routes.some((r) => r.geometry_source === 'straight_line_estimate')
  const anyRoad = routes.some((r) => r.geometry_source === 'road')
  const timed = routes.some((r) => r.planned_start)

  return (
    <section aria-label="Optimization result" className="space-y-3">
      <div className="flex items-center justify-between gap-2">
        <h2 className="flex items-center gap-1.5 text-sm font-bold">
          <Sparkles aria-hidden="true" className="text-primary size-4" />
          {`Optimized (best found in ${results.time_limit_s ?? 10} s)`}
        </h2>
        <fieldset className="bg-muted flex rounded-md p-0.5 text-xs">
          <legend className="sr-only">Show on map</legend>
          {(['baseline', 'optimized'] as const).map((v) => (
            <button
              key={v}
              type="button"
              aria-pressed={view === v}
              onClick={() => onView(v)}
              className={cn('rounded px-2 py-0.5 font-medium', view === v ? 'bg-background shadow-sm' : 'text-muted-foreground')}
            >
              {v === 'baseline' ? 'Before' : 'After'}
            </button>
          ))}
        </fieldset>
      </div>
      {view === 'baseline' && (
        <p className="text-warning flex items-start gap-1.5 text-xs font-medium">
          <Info aria-hidden="true" className="mt-0.5 size-3.5 shrink-0" />
          Before: straight lines between stops in your pick order (grey, dashed). Its distances use the same road data.
        </p>
      )}
      {(stale || results.stale) && (
        <p className="text-warning text-xs font-medium">Selections changed since this result. Optimize again to update it.</p>
      )}

      <div className="space-y-2">
        {routes.length === 0 && <p className="text-muted-foreground text-xs">No routes — every delivery is unassigned.</p>}
        {routes.map((r, i) => (
          <article key={r.vehicle_id} aria-label={r.vehicle_name} className="bg-card rounded-lg border p-2.5 text-xs">
            <div className="flex items-center gap-2">
              <span aria-hidden="true" className="size-3 shrink-0 rounded-full" style={{ backgroundColor: vehicleColor(i) }} />
              <span className="flex-1 text-sm font-semibold">{r.vehicle_name}</span>
              <span className="tabular font-semibold">{formatDistance(r.distance_m)}</span>
            </div>
            {r.planned_start && r.planned_end && (
              <p className="tabular mt-0.5">{`${formatClock(r.planned_start, timeZone)} – ${formatClock(r.planned_end, timeZone)} planned`}</p>
            )}
            <dl className="text-muted-foreground tabular mt-1 grid grid-cols-3 gap-1">
              <div><dt className="sr-only">Time</dt><dd>{formatDuration(r.drive_s + r.service_s)}</dd></div>
              <div><dt className="sr-only">Load</dt><dd>{`${formatNumber(r.load_kg)} / ${formatNumber(r.capacity_kg)} kg`}</dd></div>
              <div className="text-right"><dt className="sr-only">Estimated cost</dt><dd>{formatMoney(r.cost_centavos, currency)}</dd></div>
            </dl>
            <ol className="mt-1.5 flex flex-wrap gap-1" aria-label={`${r.vehicle_name} stops in order`}>
              {r.stops.map((s, n) => (
                <li key={s.delivery_id} className="bg-muted rounded px-1.5 py-0.5 font-mono">
                  {`${n + 1}. ${s.reference}${s.planned_arrival ? ` · ${formatClock(s.planned_arrival, timeZone)}` : ''}`}
                </li>
              ))}
            </ol>
          </article>
        ))}
        {timed && (
          <p className="text-muted-foreground text-[11px]">Times are planned from road travel times — no live traffic.</p>
        )}
        {anyEstimate && <EstimateNote />}
        {anyRoad && <RoadCredit />}
      </div>

      <UnassignedList items={results.unassigned} />
      <Comparison results={results} currency={currency} />
    </section>
  )
}
