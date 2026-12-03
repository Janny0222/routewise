import { useState } from 'react'
import { PageHeader } from '@/components/PageHeader'
import { useCurrentWorkspace } from '@/features/workspaces/context'
import { todayIn } from '@/lib/labels'
import { type Range, shiftDate } from './api'
import { RangePicker } from './RangePicker'
import { DeliveriesSection, FleetSection, OptimizationSection } from './Sections'

/** Reports from real records: recorded outcomes, planned fleet use, optimization runs. */
export function ReportsPage() {
  const workspace = useCurrentWorkspace()
  const today = todayIn(workspace.timezone)
  const [range, setRange] = useState<Range>({ from: shiftDate(today, -6), to: today })
  const props = { workspaceId: workspace.id, range, currency: workspace.currency }

  return (
    <>
      <PageHeader
        title="Reports"
        description={`From your real route history, by plan date (${workspace.timezone.replaceAll('_', ' ')} time).`}
      />
      <div className="mb-6">
        <RangePicker today={today} onChange={setRange} />
      </div>
      <div className="grid gap-4">
        <DeliveriesSection {...props} />
        <FleetSection {...props} />
        <OptimizationSection {...props} />
      </div>
    </>
  )
}
