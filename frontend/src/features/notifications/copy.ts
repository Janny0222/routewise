import type { NotificationItem } from '@/lib/api/types'
import { failureReasonLabels, formatPlanDate } from '@/lib/labels'

/** Short wording for why an optimization run failed (the planner shows the full message). */
export const jobErrorLabels: Record<string, string> = {
  INFEASIBLE: 'The vehicles can’t carry every delivery together.',
  NO_SOLUTION_FOUND: 'No workable routes were found in time.',
  RESULT_VALIDATION_FAILED: 'The routes failed our safety check.',
  WORKER_LOST: 'The optimizer stopped unexpectedly.',
  NO_VEHICLES: 'None of its vehicles is available any more.',
  VEHICLE_NO_WORKING_HOURS: 'No vehicle can drive that day.',
  DEPOT_NOT_LOCATED: 'Its depot was removed or has no location.',
  ROUTING_BUDGET_EXHAUSTED: 'Today’s road-routing limit is used up.',
}

type Text = { title: string; body: string; to: string }

/** Title, body and in-app link for a notification, built from its type and payload. */
export function notificationText(n: NotificationItem): Text {
  const p = n.payload as Record<string, string | number | null | undefined>
  const plan = String(p.plan_name ?? '')
  const planner = `planner/${String(p.plan_id ?? '')}`
  switch (n.type) {
    case 'route_assigned':
      return {
        title: `New route: ${String(p.vehicle_name)}`,
        body: [plan, `${String(p.stops)} stops`, p.plan_date ? formatPlanDate(String(p.plan_date)) : null]
          .filter(Boolean)
          .join(' · '),
        to: 'my-route',
      }
    case 'route_unassigned':
      return {
        title: `Route removed: ${String(p.vehicle_name)}`,
        body: `${plan} is no longer assigned to you.`,
        to: 'my-route',
      }
    case 'optimization_completed':
      return {
        title: 'Optimization finished',
        body: `${plan}: ${String(p.routes)} routes, ${String(p.unassigned)} unassigned.`,
        to: planner,
      }
    case 'optimization_failed':
      return {
        title: 'Optimization failed',
        body: `${plan}: ${jobErrorLabels[String(p.error_code)] ?? 'It couldn’t finish.'}`,
        to: planner,
      }
    case 'stop_failed':
      return {
        title: `Delivery failed: ${String(p.reference)}`,
        body: `${plan} · ${failureReasonLabels[String(p.reason)] ?? 'No reason given'}`,
        to: planner,
      }
    case 'route_completed':
      return {
        title: `Route completed: ${String(p.vehicle_name)}`,
        body: `${plan} · ${String(p.delivered)} delivered, ${String(p.failed)} failed`,
        to: planner,
      }
  }
}

/** "5 min ago", "yesterday" — relative to now. */
export function relativeTime(iso: string, now = Date.now()): string {
  const seconds = Math.round((new Date(iso).getTime() - now) / 1000)
  const format = new Intl.RelativeTimeFormat('en', { numeric: 'auto' })
  const steps: [Intl.RelativeTimeFormatUnit, number][] = [
    ['day', 86_400],
    ['hour', 3_600],
    ['minute', 60],
  ]
  for (const [unit, size] of steps) {
    if (Math.abs(seconds) >= size) return format.format(Math.round(seconds / size), unit)
  }
  return 'just now'
}
