import { NavLink, Outlet } from 'react-router'
import { PageHeader } from '@/components/PageHeader'
import { useCurrentWorkspace } from '@/features/workspaces/context'
import { canReadUsage } from '@/lib/permissions'
import { cn } from '@/lib/utils'

const tabs = [
  { to: 'general', label: 'General' },
  { to: 'costs', label: 'Costs' },
  { to: 'members', label: 'Members' },
  { to: 'usage', label: 'Usage', show: canReadUsage },
]

export function SettingsPage() {
  const workspace = useCurrentWorkspace()
  return (
    <>
      <PageHeader title="Workspace settings" description={workspace.name} />
      <nav aria-label="Settings sections" className="mb-6 flex gap-1 overflow-x-auto border-b">
        {tabs.filter((tab) => !tab.show || tab.show(workspace.role)).map((tab) => (
          <NavLink
            key={tab.to}
            to={tab.to}
            className={({ isActive }) =>
              cn(
                '-mb-px border-b-2 px-3 py-2.5 text-sm font-semibold whitespace-nowrap transition-colors',
                isActive
                  ? 'border-brand text-foreground'
                  : 'text-muted-foreground hover:text-foreground border-transparent',
              )
            }
          >
            {tab.label}
          </NavLink>
        ))}
      </nav>
      <div className="max-w-3xl">
        <Outlet />
      </div>
    </>
  )
}

export function SettingsSection({
  title,
  description,
  children,
}: {
  title: string
  description?: string
  children: React.ReactNode
}) {
  return (
    <section className="bg-card rounded-2xl border p-6">
      <h2 className="text-lg font-bold tracking-tight">{title}</h2>
      {description && <p className="text-muted-foreground mt-1 text-sm">{description}</p>}
      <div className="mt-5">{children}</div>
    </section>
  )
}
