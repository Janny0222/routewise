import { LoaderCircle } from 'lucide-react'
import { useEffect, useState } from 'react'
import { Button } from '@/components/ui/button'
import type { OptimizationJob } from '@/lib/api/types'
import { jobStageLabel } from '@/lib/labels'

/** What the optimizer is doing right now — its real stage, and time elapsed. */
export function OptimizeProgress({
  job,
  onCancel,
  cancelling,
}: {
  job: OptimizationJob
  onCancel: () => void
  cancelling: boolean
}) {
  const started = Date.parse(job.started_at ?? job.created_at)
  const [now, setNow] = useState(() => Date.now())
  useEffect(() => {
    const timer = window.setInterval(() => setNow(Date.now()), 1000)
    return () => window.clearInterval(timer)
  }, [])
  const elapsed = Math.max(0, Math.round((now - started) / 1000))

  return (
    <output className="bg-card flex items-center gap-3 rounded-lg border p-3">
      <LoaderCircle aria-hidden="true" className="text-primary size-5 shrink-0 animate-spin motion-reduce:animate-none" />
      <div className="min-w-0 flex-1">
        <p className="text-sm font-semibold">{jobStageLabel(job.status, job.stage, job.time_limit_s)}</p>
        <p className="text-muted-foreground tabular text-xs">{elapsed} s elapsed</p>
      </div>
      <Button size="sm" variant="outline" onClick={onCancel} disabled={cancelling}>
        Cancel
      </Button>
    </output>
  )
}
