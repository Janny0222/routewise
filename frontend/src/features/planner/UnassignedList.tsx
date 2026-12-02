import type { UnassignedDelivery } from '@/lib/api/types'
import { unassignedReasonLabels } from '@/lib/labels'

/** Every delivery that isn't on a route, with the reason — never silently dropped. */
export function UnassignedList({ items }: { items: UnassignedDelivery[] }) {
  if (items.length === 0) return null
  return (
    <section aria-labelledby="planner-unassigned" className="space-y-1.5">
      <h3 id="planner-unassigned" className="text-destructive text-xs font-bold">
        Unassigned ({items.length})
      </h3>
      <ul aria-label="Unassigned deliveries" className="bg-card divide-y rounded-lg border">
        {items.map((u) => (
          <li key={u.delivery_id} className="p-2 text-xs">
            <span className="font-mono font-semibold">{u.reference}</span>
            <span className="text-muted-foreground block">
              {unassignedReasonLabels[u.reason_code] ?? u.reason_code}
            </span>
          </li>
        ))}
      </ul>
    </section>
  )
}
