import { ArrowRight } from 'lucide-react'
import { Link } from 'react-router'
import { Skeleton } from '@/components/ui/skeleton'
import { SampleBadge } from '@/features/demo/SampleBadge'
import { type Range, shiftDate, useReport } from '@/features/reports/api'
import { workspacePath } from '@/layouts/nav-items'
import type { Workspace } from '@/lib/api/types'
import { formatDistance, todayIn } from '@/lib/labels'

/** Overview KPIs for the last 7 days, from the same reports the Reports page shows. */
export function LastWeek({ workspace }: { workspace: Workspace }) {
  const today = todayIn(workspace.timezone)
  const range: Range = { from: shiftDate(today, -6), to: today }
  const deliveries = useReport(workspace.id, 'deliveries', range)
  const fleet = useReport(workspace.id, 'fleet', range)
  const d = deliveries.data
  const f = fleet.data

  const tiles = d && f
    ? [
        { label: 'Delivered', value: String(d.totals.delivered) },
        { label: 'Failed', value: String(d.totals.failed) },
        { label: 'Completion', value: d.completion_rate === null ? '—' : `${Math.round(d.completion_rate * 100)}%` },
        { label: 'Planned km', value: formatDistance(f.totals.planned_distance_m) },
      ]
    : null

  return (
    <section aria-labelledby="week-heading" className="bg-card rounded-2xl border p-6">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2 id="week-heading" className="text-muted-foreground text-sm font-semibold">
          Last 7 days
        </h2>
        {d?.includes_sample && <SampleBadge />}
      </div>
      {deliveries.isError || fleet.isError ? (
        <p className="text-muted-foreground mt-3 text-sm">Couldn’t load the figures. Open Reports to try again.</p>
      ) : tiles === null ? (
        <Skeleton className="mt-3 h-28 rounded-xl" />
      ) : (
        <>
          <dl className="mt-3 grid grid-cols-2 gap-3">
            {tiles.map((t) => (
              <div key={t.label} className="bg-muted/40 rounded-xl border px-3 py-2.5">
                <dt className="text-muted-foreground text-xs font-semibold">{t.label}</dt>
                <dd className="mt-0.5 font-mono text-xl font-semibold tabular-nums">{t.value}</dd>
              </div>
            ))}
          </dl>
          <p className="text-muted-foreground mt-3 text-xs">
            {d && d.totals.stops === 0
              ? 'No published routes yet. Publish a plan to start the record.'
              : 'Outcomes as recorded by drivers; kilometres are planned, not measured.'}
          </p>
        </>
      )}
      <Link
        to={workspacePath(workspace.id, 'reports')}
        className="text-primary mt-4 inline-flex items-center gap-1.5 text-sm font-semibold underline-offset-4 hover:underline"
      >
        Open reports
        <ArrowRight aria-hidden="true" className="size-4" />
      </Link>
    </section>
  )
}
