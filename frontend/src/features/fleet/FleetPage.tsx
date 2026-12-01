import { NavLink, Outlet } from 'react-router'
import { PageHeader } from '@/components/PageHeader'
import { cn } from '@/lib/utils'

const tabs = [
  { to: 'vehicles', label: 'Vehicles' },
  { to: 'drivers', label: 'Drivers' },
  { to: 'depots', label: 'Depots' },
]

export function FleetPage() {
  return (
    <>
      <PageHeader title="Fleet" description="Vehicles, drivers and the depots routes start from." />
      <nav aria-label="Fleet sections" className="mb-6 flex gap-1 overflow-x-auto border-b">
        {tabs.map((tab) => (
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
      <Outlet />
    </>
  )
}

export function EmptyPanel({
  title,
  description,
  action,
}: {
  title: string
  description: string
  action?: React.ReactNode
}) {
  return (
    <section className="bg-card grid place-items-center rounded-2xl border border-dashed px-6 py-14 text-center">
      <h2 className="text-lg font-bold tracking-tight">{title}</h2>
      <p className="text-muted-foreground mt-1 max-w-md text-sm">{description}</p>
      {action && <div className="mt-5">{action}</div>}
    </section>
  )
}
