import { useQueryClient } from '@tanstack/react-query'
import { Loader2, MapPinned } from 'lucide-react'
import { useRef, useState } from 'react'
import { Button } from '@/components/ui/button'
import { useCurrentWorkspace } from '@/features/workspaces/context'
import { errorMessage, isApiError } from '@/lib/api/errors'
import { deliveriesApi, deliveryKeys } from './api'

type Progress = { done: number; located: number; total: number; error: string | null; running: boolean }

/**
 * Looks up pending addresses one at a time. The server allows about one lookup per
 * second (Nominatim's policy), so this runs in the open with progress, and stops as
 * soon as the service says no (daily limit, rate limit, outage). Results already
 * saved stay saved.
 */
export function LocateRunner({ pendingCount }: { pendingCount: number }) {
  const workspace = useCurrentWorkspace()
  const queryClient = useQueryClient()
  const [progress, setProgress] = useState<Progress | null>(null)
  const stop = useRef(false)

  const run = async () => {
    stop.current = false
    // Only deliveries that can still be planned; cancelled ones never spend lookups.
    const page = await deliveriesApi.list(workspace.id, {
      location_status: 'pending',
      status: ['pending', 'planned'],
      page_size: 100,
    })
    const items = page.items
    let state: Progress = { done: 0, located: 0, total: items.length, error: null, running: true }
    setProgress(state)
    for (const item of items) {
      if (stop.current) break
      try {
        const result = await deliveriesApi.locate(workspace.id, item.id)
        state = {
          ...state,
          done: state.done + 1,
          located: state.located + (result.delivery.location_status === 'verified' ? 1 : 0),
        }
      } catch (error) {
        const blocking = isApiError(error) && (error.status === 503 || error.status === 429)
        if (blocking) {
          state = { ...state, error: errorMessage(error) }
          break
        }
        state = { ...state, done: state.done + 1 }
      }
      setProgress(state)
    }
    setProgress({ ...state, running: false })
    await queryClient.invalidateQueries({ queryKey: deliveryKeys.all(workspace.id) })
  }

  if (!progress) {
    return (
      <Button variant="outline" onClick={run} disabled={pendingCount === 0}>
        <MapPinned aria-hidden="true" />
        Locate addresses ({pendingCount})
      </Button>
    )
  }

  return (
    <div className="bg-card flex flex-wrap items-center gap-3 rounded-xl border px-4 py-3 text-sm" aria-live="polite">
      {progress.running && <Loader2 aria-hidden="true" className="text-brand size-4 animate-spin" />}
      <span className="font-semibold">
        Located {progress.located} of {progress.total}
      </span>
      {progress.running ? (
        <>
          <span className="text-muted-foreground">About one address per second.</span>
          <Button variant="ghost" size="sm" onClick={() => (stop.current = true)}>
            Stop
          </Button>
        </>
      ) : progress.error ? (
        <span className="text-destructive">{progress.error}</span>
      ) : (
        <span className="text-muted-foreground">
          Done. Addresses that couldn't be placed precisely are marked "Needs review".
        </span>
      )}
      {!progress.running && (
        <Button variant="ghost" size="sm" onClick={() => setProgress(null)}>
          Close
        </Button>
      )}
    </div>
  )
}
