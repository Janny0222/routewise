import { ArrowRight, Check, Users } from 'lucide-react'
import { Link } from 'react-router'
import { PageHeader } from '@/components/PageHeader'
import { useMe } from '@/features/auth/queries'
import { useCurrentWorkspace } from '@/features/workspaces/context'
import { workspacePath } from '@/layouts/nav-items'
import { canManageMembers, canReadReports, roleLabels } from '@/lib/permissions'
import { LastWeek } from './LastWeek'
import { cn } from '@/lib/utils'

function greeting(timeZone: string, now = new Date()): string {
  const hour = Number(
    new Intl.DateTimeFormat('en-US', { hour: 'numeric', hourCycle: 'h23', timeZone }).format(now),
  )
  if (hour < 12) return 'Good morning'
  if (hour < 18) return 'Good afternoon'
  return 'Good evening'
}

function today(timeZone: string, now = new Date()): string {
  return new Intl.DateTimeFormat('en-PH', {
    weekday: 'long',
    day: 'numeric',
    month: 'long',
    timeZone,
  }).format(now)
}

type Step = { title: string; detail: string; to?: string }

export function OverviewPage() {
  const workspace = useCurrentWorkspace()
  const me = useMe()
  const guest = me.data?.user.is_guest === true
  const firstName = me.data?.user.full_name.trim().split(/\s+/)[0] ?? ''

  const steps: Step[] = [
    {
      title: 'Invite your team',
      detail: 'Add dispatchers, drivers and viewers. They join with the role you choose.',
      to: canManageMembers(workspace.role) && !guest ? workspacePath(workspace.id, 'settings/members') : undefined,
    },
    {
      title: 'Add your depot',
      detail: 'Where vehicles start and end their routes.',
      to: workspacePath(workspace.id, 'fleet/depots'),
    },
    {
      title: 'Add vehicles',
      detail: 'Capacity and fuel efficiency drive the plan and cost estimates.',
      to: workspacePath(workspace.id, 'fleet/vehicles'),
    },
    {
      title: 'Import deliveries',
      detail: 'Upload a CSV; addresses are checked and placed on the map.',
      to: workspacePath(workspace.id, 'deliveries'),
    },
    {
      title: 'Plan your first route',
      detail: 'RouteWise assigns stops to vehicles and orders them.',
      to: workspacePath(workspace.id, 'planner'),
    },
  ]

  return (
    <>
      <PageHeader
        title={`${greeting(workspace.timezone)}, ${firstName}`}
        description={`${today(workspace.timezone)}, ${workspace.timezone.replaceAll('_', ' ')} time`}
      />

      <div className="grid gap-4 lg:grid-cols-12">
        <section
          aria-labelledby="setup-heading"
          className="bg-card relative overflow-hidden rounded-2xl border p-6 lg:col-span-8"
        >
          <div
            aria-hidden="true"
            className="from-accent pointer-events-none absolute inset-x-0 top-0 h-28 bg-linear-to-b to-transparent"
          />
          <div className="relative">
            <h2 id="setup-heading" className="text-lg font-bold tracking-tight">
              Get {workspace.name} ready to route
            </h2>
            <p className="text-muted-foreground mt-1 max-w-prose text-sm">
              The path from an empty workspace to your first optimized, published plan.
            </p>
            <ol aria-label="Setup steps" className="mt-6 grid gap-2">
              {steps.map((step, index) => (
                <li
                  key={step.title}
                  className={cn(
                    'flex items-start gap-4 rounded-xl border p-4',
                    step.to ? 'bg-card' : 'bg-muted/40 border-dashed',
                  )}
                >
                  <span
                    aria-hidden="true"
                    className={cn(
                      'grid size-7 shrink-0 place-items-center rounded-full font-mono text-xs font-semibold',
                      step.to ? 'bg-primary text-primary-foreground' : 'bg-muted text-muted-foreground',
                    )}
                  >
                    {index + 1}
                  </span>
                  <div className="min-w-0 flex-1">
                    <div className="flex flex-wrap items-center gap-x-2 gap-y-1">
                    {step.to ? (
                      <Link
                        to={step.to}
                        className="group inline-flex items-center gap-1.5 font-semibold underline-offset-4 hover:underline"
                      >
                        {step.title}
                        <ArrowRight aria-hidden="true" className="size-4 transition-transform group-hover:translate-x-0.5" />
                      </Link>
                    ) : (
                      <span className="font-semibold">{step.title}</span>
                    )}
                    </div>
                    <p className="text-muted-foreground mt-0.5 text-sm">{step.detail}</p>
                  </div>
                </li>
              ))}
            </ol>
          </div>
        </section>

        <div className="grid content-start gap-4 lg:col-span-4">
          <section aria-labelledby="ws-heading" className="bg-card rounded-2xl border p-6">
            <h2 id="ws-heading" className="text-muted-foreground text-sm font-semibold">
              Workspace
            </h2>
            <p className="mt-2 text-lg font-bold tracking-tight">{workspace.name}</p>
            <dl className="mt-4 grid grid-cols-[auto_1fr] gap-x-4 gap-y-2 text-sm">
              <dt className="text-muted-foreground">Your role</dt>
              <dd className="flex items-center gap-1.5 font-medium">
                <Check aria-hidden="true" className="text-success size-4" />
                {roleLabels[workspace.role]}
              </dd>
              <dt className="text-muted-foreground">Time zone</dt>
              <dd className="font-mono">{workspace.timezone}</dd>
              <dt className="text-muted-foreground">Currency</dt>
              <dd className="font-mono">{workspace.currency}</dd>
              <dt className="text-muted-foreground">Distances</dt>
              <dd className="font-mono">{workspace.distance_unit}</dd>
            </dl>
            <Link
              to={workspacePath(workspace.id, 'settings')}
              className="text-primary mt-5 inline-flex items-center gap-1.5 text-sm font-semibold underline-offset-4 hover:underline"
            >
              <Users aria-hidden="true" className="size-4" />
              Workspace settings and members
            </Link>
          </section>

          {canReadReports(workspace.role) && <LastWeek workspace={workspace} />}
        </div>
      </div>
    </>
  )
}
