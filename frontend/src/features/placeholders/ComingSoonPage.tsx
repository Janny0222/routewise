import { Hourglass } from 'lucide-react'
import { PageHeader } from '@/components/PageHeader'

/** Pages whose backend lands in a later phase: say what's coming, show nothing fake. */
export function ComingSoonPage({
  title,
  description,
  phase,
}: {
  title: string
  description: string
  phase: string
}) {
  return (
    <>
      <PageHeader title={title} description={description} />
      <section className="bg-card grid place-items-center rounded-2xl border border-dashed px-6 py-16 text-center">
        <span className="bg-accent text-accent-foreground grid size-12 place-items-center rounded-full">
          <Hourglass aria-hidden="true" className="size-5" />
        </span>
        <h2 className="mt-4 text-lg font-bold tracking-tight">{phase} is on its way</h2>
        <p className="text-muted-foreground mt-1 max-w-md text-sm">
          This page will fill in as RouteWise's {phase.toLowerCase()} ships. Nothing here is sample
          data, so there's nothing to show yet.
        </p>
      </section>
    </>
  )
}
