import { lazy, Suspense } from 'react'
import { Skeleton } from '@/components/ui/skeleton'
import { Table, TableBody, TableCell, TableFooter, TableHead, TableHeader, TableRow } from '@/components/ui/table'
import { SampleBadge } from '@/features/demo/SampleBadge'
import { jobErrorLabels } from '@/features/notifications/copy'
import {
  failureReasonLabels,
  formatDistance,
  formatDuration,
  formatMoney,
  objectiveLabels,
  unassignedReasonLabels,
} from '@/lib/labels'
import { NO_ROUTES, percent, type Range, useReport } from './api'
import { BarTable, Empty, KpiList, ReportSection } from './parts'

const OutcomesChart = lazy(async () => ({ default: (await import('./OutcomesChart')).OutcomesChart }))

type Props = { workspaceId: string; range: Range; currency: string }

export function DeliveriesSection({ workspaceId, range }: Props) {
  const report = useReport(workspaceId, 'deliveries', range)
  const data = report.data
  return (
    <ReportSection title="Deliveries" caption="Delivery outcomes as recorded by drivers." query={report}>
      {data && data.totals.stops === 0 ? (
        <Empty>{NO_ROUTES}</Empty>
      ) : (
        data && (
          <div className="grid gap-6">
            {data.includes_sample && (
              <div>
                <SampleBadge />
              </div>
            )}
            <KpiList
              label="Delivery figures"
              items={[
                { label: 'Delivered', value: String(data.totals.delivered), note: `of ${data.totals.stops} stops` },
                { label: 'Failed', value: String(data.totals.failed) },
                { label: 'Not yet recorded', value: String(data.totals.pending) },
                { label: 'Completion rate', value: percent(data.completion_rate) },
              ]}
            />
            <p className="text-sm">
              {data.on_time.with_window > 0
                ? `${data.on_time.on_time} of ${data.on_time.with_window} on time by the driver’s tap`
                : 'No delivered stop had a delivery window, so on-time isn’t measured.'}
            </p>
            <Suspense fallback={<Skeleton className="h-56 rounded-xl" />}>
              <OutcomesChart days={data.by_day} />
            </Suspense>
            {data.failure_reasons.length > 0 && (
              <BarTable label="Failure reasons" rows={data.failure_reasons} labels={failureReasonLabels} />
            )}
          </div>
        )
      )}
    </ReportSection>
  )
}

export function FleetSection({ workspaceId, range, currency }: Props) {
  const report = useReport(workspaceId, 'fleet', range)
  const data = report.data
  return (
    <ReportSection
      title="Fleet"
      caption="Planned figures from published routes — not measured driving."
      query={report}
    >
      {data && data.vehicles.length === 0 ? (
        <Empty>{NO_ROUTES}</Empty>
      ) : (
        data && (
          <div className="grid gap-4">
            {data.includes_sample && (
              <div>
                <SampleBadge />
              </div>
            )}
            <Table aria-label="Planned use per vehicle">
              <TableHeader>
                <TableRow>
                  <TableHead>Vehicle</TableHead>
                  <TableHead className="text-right">Routes</TableHead>
                  <TableHead className="text-right">Stops</TableHead>
                  <TableHead className="text-right">Planned distance</TableHead>
                  <TableHead className="text-right">Planned time</TableHead>
                  <TableHead className="text-right">Avg. load</TableHead>
                  <TableHead className="text-right">Est. cost</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {data.vehicles.map((v) => (
                  <TableRow key={v.vehicle_id ?? v.name}>
                    <TableCell className="font-medium">{v.name}</TableCell>
                    <TableCell className="text-right font-mono tabular-nums">
                      {v.routes}
                      {v.completed_routes > 0 && (
                        <span className="text-muted-foreground"> ({v.completed_routes} done)</span>
                      )}
                    </TableCell>
                    <TableCell className="text-right font-mono tabular-nums">{v.stops}</TableCell>
                    <TableCell className="text-right font-mono tabular-nums">{formatDistance(v.planned_distance_m)}</TableCell>
                    <TableCell className="text-right font-mono tabular-nums">{formatDuration(v.planned_duration_s)}</TableCell>
                    <TableCell className="text-right font-mono tabular-nums">
                      {v.avg_load_pct === null ? '—' : `${Math.round(v.avg_load_pct)}%`}
                    </TableCell>
                    <TableCell className="text-right font-mono tabular-nums">
                      {formatMoney(v.estimated_cost_centavos, currency)}
                    </TableCell>
                  </TableRow>
                ))}
              </TableBody>
              <TableFooter>
                <TableRow>
                  <TableCell className="font-semibold">All vehicles</TableCell>
                  <TableCell className="text-right font-mono tabular-nums">{data.totals.routes}</TableCell>
                  <TableCell className="text-right font-mono tabular-nums">{data.totals.stops}</TableCell>
                  <TableCell className="text-right font-mono tabular-nums">
                    {formatDistance(data.totals.planned_distance_m)}
                  </TableCell>
                  <TableCell className="text-right font-mono tabular-nums">
                    {formatDuration(data.totals.planned_duration_s)}
                  </TableCell>
                  <TableCell className="text-right font-mono tabular-nums">
                    {data.totals.avg_load_pct === null ? '—' : `${Math.round(data.totals.avg_load_pct)}%`}
                  </TableCell>
                  <TableCell className="text-right font-mono tabular-nums">
                    {formatMoney(data.totals.estimated_cost_centavos, currency)}
                  </TableCell>
                </TableRow>
              </TableFooter>
            </Table>
          </div>
        )
      )}
    </ReportSection>
  )
}

function savingsSentence(s: { compared_runs: number; distance_m: number; cost_centavos: number }, currency: string) {
  const runs = `${s.compared_runs} comparable run${s.compared_runs === 1 ? '' : 's'}`
  // Each figure is worded by its own sign: a run can be shorter yet cost more.
  const km = formatDistance(Math.abs(s.distance_m))
  const distance = s.distance_m === 0 ? 'same distance' : `${km} ${s.distance_m > 0 ? 'shorter' : 'longer'}`
  const money = formatMoney(Math.abs(s.cost_centavos), currency)
  const cost = s.cost_centavos === 0 ? 'same cost' : `${money} ${s.cost_centavos > 0 ? 'cheaper' : 'more expensive'}`
  return `Planned routes vs. the simple baseline across ${runs}: ${distance} · ${cost}.`
}

export function OptimizationSection({ workspaceId, range, currency }: Props) {
  const report = useReport(workspaceId, 'optimization', range)
  const data = report.data
  const reasons = { ...unassignedReasonLabels, ...jobErrorLabels }
  return (
    <ReportSection title="Optimization" caption="Optimization runs started in this period." query={report}>
      {data && data.runs.total === 0 ? (
        <Empty>No optimization runs in this period.</Empty>
      ) : (
        data && (
          <div className="grid gap-6">
            <KpiList
              label="Optimization figures"
              items={[
                { label: 'Runs', value: String(data.runs.total) },
                { label: 'Completed', value: String(data.runs.completed) },
                {
                  label: 'Failed or cancelled',
                  value: String(data.runs.failed + data.runs.cancelled),
                },
                {
                  label: 'Average solve time',
                  value: data.avg_solve_ms === null ? '—' : `${(data.avg_solve_ms / 1000).toFixed(1)} s`,
                },
              ]}
            />
            <div className="grid gap-1 text-sm">
              {data.savings.compared_runs > 0 ? (
                <p className="font-medium">{savingsSentence(data.savings, currency)}</p>
              ) : (
                <p className="text-muted-foreground">No completed run to compare with the baseline.</p>
              )}
              {data.savings.skipped_runs > 0 && (
                <p className="text-muted-foreground">
                  {data.savings.skipped_runs} run{data.savings.skipped_runs === 1 ? '' : 's'} not comparable
                  (different stops served).
                </p>
              )}
            </div>
            <div className="grid gap-6 md:grid-cols-2">
              {data.unassigned_reasons.length > 0 && (
                <BarTable label="Unassigned reasons" rows={data.unassigned_reasons} labels={reasons} />
              )}
              {data.failure_codes.length > 0 && (
                <BarTable label="Why runs failed" rows={data.failure_codes} labels={reasons} />
              )}
              {data.objectives.length > 0 && (
                <BarTable
                  label="Optimized for"
                  rows={data.objectives}
                  labels={{ ...objectiveLabels, not_recorded: 'Not recorded (older runs)' }}
                />
              )}
            </div>
          </div>
        )
      )}
    </ReportSection>
  )
}
