import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import type { DeliveriesReport } from '@/lib/api/types'
import { formatPlanDate } from '@/lib/labels'

const SERIES = [
  { key: 'delivered', label: 'Delivered', color: 'var(--viz-1)' },
  { key: 'failed', label: 'Failed', color: 'var(--viz-2)' },
  { key: 'pending', label: 'Not yet recorded', color: 'var(--viz-3)' },
] as const

type Day = DeliveriesReport['by_day'][number]

function TooltipBox({ active, payload }: { active?: boolean; payload?: { payload: Day }[] }) {
  const day = payload?.[0]?.payload
  if (!active || !day) return null
  return (
    <div className="bg-popover text-popover-foreground rounded-lg border px-3 py-2 text-xs shadow-md">
      <p className="mb-1 font-semibold">{formatPlanDate(day.day)}</p>
      {SERIES.map((s) => (
        <p key={s.key} className="flex items-center gap-2">
          <span aria-hidden="true" className="size-2 rounded-full" style={{ background: s.color }} />
          {s.label}
          <span className="ml-auto pl-3 font-mono tabular-nums">{day[s.key]}</span>
        </p>
      ))}
    </div>
  )
}

/** Stops per plan date, stacked by outcome; a legend plus a table view carry identity. */
export function OutcomesChart({ days }: { days: Day[] }) {
  const short = (iso: string) => formatPlanDate(iso).replace(/^\w+, /, '')
  return (
    <figure className="grid gap-3">
      <figcaption className="flex flex-wrap items-center gap-x-4 gap-y-1 text-xs">
        <span className="text-muted-foreground font-semibold">Stops per day</span>
        <ul aria-label="Legend" className="flex flex-wrap gap-x-4 gap-y-1">
          {SERIES.map((s) => (
            <li key={s.key} className="flex items-center gap-1.5">
              <span aria-hidden="true" className="size-2.5 rounded-sm" style={{ background: s.color }} />
              {s.label}
            </li>
          ))}
        </ul>
      </figcaption>
      <div aria-hidden="true" className="h-56">
        <ResponsiveContainer width="100%" height="100%">
          <BarChart data={days} margin={{ top: 4, right: 4, bottom: 0, left: -20 }} barCategoryGap="25%">
            <CartesianGrid vertical={false} stroke="var(--border)" />
            <XAxis
              dataKey="day"
              tickFormatter={short}
              tickLine={false}
              axisLine={{ stroke: 'var(--border)' }}
              tick={{ fill: 'var(--muted-foreground)', fontSize: 11 }}
              interval="preserveStartEnd"
              minTickGap={16}
            />
            <YAxis
              allowDecimals={false}
              tickLine={false}
              axisLine={false}
              tick={{ fill: 'var(--muted-foreground)', fontSize: 11 }}
            />
            <Tooltip cursor={{ fill: 'var(--muted)', opacity: 0.6 }} content={<TooltipBox />} />
            {SERIES.map((s, i) => (
              <Bar
                key={s.key}
                dataKey={s.key}
                stackId="stops"
                fill={s.color}
                stroke="var(--card)"
                strokeWidth={2}
                radius={i === SERIES.length - 1 ? [4, 4, 0, 0] : 0}
                isAnimationActive={false}
              />
            ))}
          </BarChart>
        </ResponsiveContainer>
      </div>
      <details className="text-sm">
        <summary className="text-muted-foreground cursor-pointer text-xs font-semibold">Show as table</summary>
        <table aria-label="Stops per day" className="mt-2 w-full text-sm">
          <thead>
            <tr className="text-muted-foreground text-left text-xs">
              <th className="py-1 font-semibold">Day</th>
              {SERIES.map((s) => (
                <th key={s.key} className="py-1 text-right font-semibold">
                  {s.label}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {days.map((d) => (
              <tr key={d.day} className="border-t">
                <td className="py-1">{formatPlanDate(d.day)}</td>
                {SERIES.map((s) => (
                  <td key={s.key} className="py-1 text-right font-mono tabular-nums">
                    {d[s.key]}
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </details>
    </figure>
  )
}
