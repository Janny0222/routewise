import type { PlanResults } from '@/lib/api/types'
import { formatDelta, formatDistance, formatDuration, formatMoney } from '@/lib/labels'
import { cn } from '@/lib/utils'

type Row = {
  label: string
  values: { baseline: number; optimized: number; delta: number }
  format: (n: number) => string
  /** True when a smaller number is better (distance, time, cost). */
  lowerIsBetter: boolean
}

/**
 * Baseline · Optimized · Δ, from the same road data. A worse result is shown as worse:
 * only a real improvement gets the success color.
 */
export function Comparison({ results, currency }: { results: PlanResults; currency: string }) {
  const c = results.comparison
  const rows: Row[] = [
    { label: 'Distance', values: c.distance_m, format: formatDistance, lowerIsBetter: true },
    { label: 'Time', values: c.duration_s, format: formatDuration, lowerIsBetter: true },
    { label: 'Est. cost', values: c.cost_centavos, format: (n) => formatMoney(n, currency), lowerIsBetter: true },
    { label: 'Deliveries served', values: c.served, format: String, lowerIsBetter: false },
  ]
  const distanceChange = c.distance_m.baseline ? (c.distance_m.delta / c.distance_m.baseline) * 100 : 0

  return (
    <div className="space-y-2">
      <table aria-label="Baseline vs optimized" className="w-full text-xs">
        <thead>
          <tr className="text-muted-foreground text-left">
            <th scope="col" className="py-1 font-medium"><span className="sr-only">Measure</span></th>
            <th scope="col" className="py-1 text-right font-medium">Baseline</th>
            <th scope="col" className="py-1 text-right font-medium">Optimized</th>
            <th scope="col" className="py-1 text-right font-medium">Δ</th>
          </tr>
        </thead>
        <tbody className="tabular">
          {rows.map((row) => {
            const { delta } = row.values
            const better = row.lowerIsBetter ? delta < 0 : delta > 0
            const worse = row.lowerIsBetter ? delta > 0 : delta < 0
            return (
              <tr key={row.label} className="border-t">
                <th scope="row" className="py-1.5 text-left font-medium leading-tight">{row.label}</th>
                <td className="py-1.5 pl-2 text-right whitespace-nowrap">{row.format(row.values.baseline)}</td>
                <td className="py-1.5 pl-2 text-right font-semibold whitespace-nowrap">{row.format(row.values.optimized)}</td>
                <td className="py-1.5 pl-2 text-right whitespace-nowrap">
                  <span className={cn(better && 'text-success font-semibold', worse && 'text-destructive font-semibold')}>
                    {formatDelta(delta, row.format)}
                  </span>
                </td>
              </tr>
            )
          })}
        </tbody>
      </table>
      {c.like_for_like ? (
        c.distance_m.delta !== 0 && (
          <p className="text-xs">
            {c.distance_m.delta < 0
              ? `${Math.abs(distanceChange).toFixed(1)}% less distance than your pick order.`
              : `${distanceChange.toFixed(1)}% more distance than your pick order — the baseline was already good.`}
          </p>
        )
      ) : (
        <p className="text-warning text-xs font-medium">
          Not like-for-like: baseline serves {c.served.baseline}, optimized serves {c.served.optimized}.
        </p>
      )}
      <p className="text-muted-foreground text-[11px]">
        Baseline = your pick order, filled into vehicles in order, same road data. Costs are estimates.
      </p>
    </div>
  )
}
