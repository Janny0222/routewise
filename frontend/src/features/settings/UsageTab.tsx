import { useQuery } from '@tanstack/react-query'
import { Skeleton } from '@/components/ui/skeleton'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table'
import { FormAlert } from '@/features/auth/FormAlert'
import { useCurrentWorkspace } from '@/features/workspaces/context'
import { api } from '@/lib/api/client'
import { errorMessage } from '@/lib/api/errors'
import type { UsageReport, UsageToday } from '@/lib/api/types'
import { formatPlanDate } from '@/lib/labels'
import { cn } from '@/lib/utils'
import { SettingsSection } from './SettingsPage'

const endpointLabels: Record<string, string> = {
  matrix: 'Road distances (matrix)',
  directions: 'Route shapes (directions)',
  search: 'Address lookup',
}
const providerLabels: Record<string, string> = {
  ors: 'openrouteservice',
  nominatim: 'Nominatim',
  fixture: 'Test geocoder',
  estimate: 'Straight-line estimate',
}

const statusCopy: Record<UsageToday['status'], string | null> = {
  ok: null,
  warning: 'Close to today’s limit.',
  exhausted: 'Today’s limit is used up — new requests fall back or wait until midnight UTC.',
}

function Meter({ row }: { row: UsageToday }) {
  const share = row.workspace_budget > 0 ? Math.min(1, row.workspace_used / row.workspace_budget) : 1
  const globalShare = row.global_budget > 0 ? Math.min(1, row.global_used / row.global_budget) : 1
  const label = endpointLabels[row.endpoint] ?? row.endpoint
  const message = statusCopy[row.status]
  return (
    <li className="grid gap-2">
      <div className="flex flex-wrap items-baseline justify-between gap-x-3">
        <span className="font-semibold">{label}</span>
        <span className="text-muted-foreground font-mono text-sm tabular-nums">
          {row.workspace_used} of {row.workspace_budget} today
        </span>
      </div>
      <meter
        className="sr-only"
        aria-label={`${label} used today`}
        min={0}
        max={row.workspace_budget}
        value={row.workspace_used}
      />
      <div aria-hidden="true" className="bg-muted h-2 overflow-hidden rounded-full">
        <div
          className={cn(
            'h-full rounded-full',
            row.status === 'exhausted' ? 'bg-destructive' : row.status === 'warning' ? 'bg-amber-500' : 'bg-brand',
          )}
          style={{ width: `${Math.max(share, row.status === 'ok' ? 0 : globalShare) * 100}%` }}
        />
      </div>
      <p className="text-muted-foreground text-xs">
        {providerLabels[row.provider] ?? row.provider} ·{' '}
        <span>All workspaces: {Math.round(globalShare * 100)}% of the shared daily budget</span>
      </p>
      {message && (
        <p className={cn('text-sm font-medium', row.status === 'exhausted' ? 'text-destructive' : 'text-amber-700 dark:text-amber-400')}>
          {message}
        </p>
      )}
    </li>
  )
}

export function UsageTab() {
  const workspace = useCurrentWorkspace()
  const usage = useQuery({
    queryKey: ['workspaces', workspace.id, 'usage'],
    queryFn: async () => (await api.get<UsageReport>(`/workspaces/${workspace.id}/usage`)).data,
  })

  if (usage.isPending) return <Skeleton className="h-96 rounded-2xl" />
  if (usage.isError) return <FormAlert>{errorMessage(usage.error)}</FormAlert>
  const { today, days } = usage.data

  return (
    <div className="grid gap-6">
      <SettingsSection
        title="Today"
        description="Free provider quotas are shared, so RouteWise keeps a daily budget per workspace and for everyone."
      >
        <ul aria-label="Today’s provider budgets" className="grid gap-5">
          {today.map((row) => (
            <Meter key={`${row.provider}-${row.endpoint}`} row={row} />
          ))}
        </ul>
        {!today.some((t) => t.endpoint !== 'search') && (
          <p className="text-muted-foreground mt-4 text-sm">
            Road routing uses the straight-line estimate, which calls no provider.
          </p>
        )}
      </SettingsSection>
      <SettingsSection title="Last 7 days" description="Days are UTC — provider quotas reset at midnight UTC.">
        {days.length === 0 ? (
          <p className="text-muted-foreground text-sm">No provider calls in the last 7 days.</p>
        ) : (
          <Table aria-label="Daily provider calls">
            <TableHeader>
              <TableRow>
                <TableHead>Day</TableHead>
                <TableHead>Call</TableHead>
                <TableHead className="text-right">Requests</TableHead>
                <TableHead className="text-right">Cache hits</TableHead>
                <TableHead className="text-right">Errors</TableHead>
                <TableHead className="text-right">Rate-limited</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {days.map((d) => (
                <TableRow key={`${d.day}-${d.provider}-${d.endpoint}`}>
                  <TableCell className="whitespace-nowrap">{formatPlanDate(d.day)}</TableCell>
                  <TableCell>{endpointLabels[d.endpoint] ?? d.endpoint}</TableCell>
                  <TableCell className="text-right font-mono tabular-nums">{d.requests}</TableCell>
                  <TableCell className="text-right font-mono tabular-nums">{d.cache_hits}</TableCell>
                  <TableCell className="text-right font-mono tabular-nums">{d.errors}</TableCell>
                  <TableCell className="text-right font-mono tabular-nums">{d.rate_limited}</TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        )}
      </SettingsSection>
    </div>
  )
}
