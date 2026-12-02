import { useId } from 'react'
import { Skeleton } from '@/components/ui/skeleton'
import { FormAlert } from '@/features/auth/FormAlert'
import { errorMessage } from '@/lib/api/errors'

/** A report section: title, an honesty caption saying what kind of number it holds. */
export function ReportSection({
  title,
  caption,
  query,
  children,
}: {
  title: string
  caption: string
  query: { isPending: boolean; isError: boolean; error: unknown }
  children: React.ReactNode
}) {
  const id = useId()
  return (
    <section aria-labelledby={id} className="bg-card viz-root rounded-2xl border p-5 sm:p-6">
      <h2 id={id} className="text-lg font-bold tracking-tight">
        {title}
      </h2>
      <p className="text-muted-foreground mt-1 text-sm">{caption}</p>
      <div className="mt-5">
        {query.isPending ? (
          <Skeleton className="h-48 rounded-xl" />
        ) : query.isError ? (
          <FormAlert>{errorMessage(query.error)}</FormAlert>
        ) : (
          children
        )}
      </div>
    </section>
  )
}

export type Kpi = { label: string; value: string; note?: string }

/** Stat tiles: a headline number is not a chart. */
export function KpiList({ label, items }: { label: string; items: Kpi[] }) {
  return (
    <ul aria-label={label} className="grid grid-cols-2 gap-3 sm:grid-cols-4">
      {items.map((k) => (
        <li key={k.label} className="bg-muted/40 rounded-xl border px-4 py-3">
          <p className="text-muted-foreground text-xs font-semibold">{k.label}</p>
          <p className="mt-1 font-mono text-2xl font-semibold tracking-tight tabular-nums">{k.value}</p>
          {k.note && <p className="text-muted-foreground mt-0.5 text-xs">{k.note}</p>}
        </li>
      ))}
    </ul>
  )
}

export function Empty({ children }: { children: React.ReactNode }) {
  return <p className="text-muted-foreground rounded-xl border border-dashed px-4 py-8 text-center text-sm">{children}</p>
}

/** Horizontal bars as a table: one series, one hue, value labels beside each bar. */
export function BarTable({
  label,
  rows,
  labels,
}: {
  label: string
  rows: { key: string; count: number }[]
  labels: Record<string, string>
}) {
  const max = Math.max(1, ...rows.map((r) => r.count))
  return (
    <table aria-label={label} className="w-full text-sm">
      <caption className="text-muted-foreground mb-2 text-left text-xs font-semibold">{label}</caption>
      <tbody>
        {rows.map((r) => (
          <tr key={r.key} className="align-middle">
            <th scope="row" className="w-1/2 py-1.5 pr-3 text-left font-normal">
              {labels[r.key] ?? r.key}
            </th>
            <td className="py-1.5">
              <div className="flex items-center gap-2">
                <div
                  aria-hidden="true"
                  className="h-2.5 rounded-r-sm"
                  style={{ width: `${(r.count / max) * 100}%`, minWidth: 4, background: 'var(--viz-1)' }}
                />
                <span className="font-mono tabular-nums">{r.count}</span>
              </div>
            </td>
          </tr>
        ))}
      </tbody>
    </table>
  )
}
