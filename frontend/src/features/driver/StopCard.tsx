import { Check, MapPin, Navigation, Phone, X } from 'lucide-react'
import { useState } from 'react'
import { Button } from '@/components/ui/button'
import type { DriverStop, FailureReason } from '@/lib/api/types'
import { failureReasonLabels, formatClock, formatNumber, formatTapTime } from '@/lib/labels'
import { cn } from '@/lib/utils'
import { navigateUrl } from './api'
import { FailSheet } from './FailSheet'

/** One stop: where, who, and — once the route is running — what happened. */
export function StopCard({
  stop,
  number,
  canRecord,
  pending,
  timeZone,
  onDelivered,
  onFailed,
}: {
  stop: DriverStop
  number: number
  canRecord: boolean
  pending: boolean
  timeZone: string
  onDelivered: () => void
  onFailed: (reason: FailureReason, note: string) => void
}) {
  const [failing, setFailing] = useState(false)
  const done = stop.status !== 'pending'
  const tel = stop.contact_phone?.replace(/[^\d+]/g, '')

  return (
    <article
      aria-label={`${number}. ${stop.customer_name}`}
      className={cn('bg-card rounded-xl border p-3', done && 'opacity-80')}
    >
      <div className="flex items-start gap-3">
        <span
          aria-hidden="true"
          className={cn(
            'grid size-8 shrink-0 place-items-center rounded-full text-sm font-bold',
            stop.status === 'delivered' && 'bg-success text-white',
            stop.status === 'failed' && 'bg-destructive text-white',
            stop.status === 'pending' && 'bg-primary text-primary-foreground',
          )}
        >
          {stop.status === 'delivered' ? <Check className="size-4" /> : stop.status === 'failed' ? <X className="size-4" /> : number}
        </span>
        <div className="min-w-0 flex-1">
          <p className="font-semibold">{stop.customer_name}</p>
          <p className="text-muted-foreground flex items-start gap-1 text-sm">
            <MapPin aria-hidden="true" className="mt-0.5 size-3.5 shrink-0" />
            {stop.address}
          </p>
          <p className="text-muted-foreground mt-0.5 font-mono text-xs">
            {stop.reference} · {formatNumber(stop.weight_kg)} kg
          </p>
          {(stop.planned_arrival || stop.window_start || stop.window_end) && (
            <p className="tabular mt-0.5 flex flex-wrap gap-x-2 text-xs">
              {stop.planned_arrival && <span>{`Planned ${formatClock(stop.planned_arrival, timeZone)}`}</span>}
              {(stop.window_start || stop.window_end) && (
                <span className="text-muted-foreground">
                  {`Window ${stop.window_start ? formatClock(stop.window_start, timeZone) : 'any time'}–${stop.window_end ? formatClock(stop.window_end, timeZone) : 'end of day'}`}
                </span>
              )}
            </p>
          )}
        </div>
      </div>

      {done && stop.completed_at && (
        <p className={cn('mt-2 text-sm font-medium', stop.status === 'delivered' ? 'text-success' : 'text-destructive')}>
          {stop.status === 'delivered'
            ? `Marked delivered ${formatTapTime(stop.completed_at, timeZone)}`
            : `Marked failed ${formatTapTime(stop.completed_at, timeZone)} · ${failureReasonLabels[stop.failure_reason ?? 'other']}`}
          {stop.note && <span className="text-muted-foreground block font-normal">{stop.note}</span>}
        </p>
      )}

      {!done && (
        <div className="mt-3 grid grid-cols-2 gap-2">
          <Button asChild variant="outline" className="min-h-11">
            <a href={navigateUrl(stop.lat, stop.lng)} target="_blank" rel="noreferrer">
              <Navigation aria-hidden="true" />
              Navigate
            </a>
          </Button>
          {tel ? (
            <Button asChild variant="outline" className="min-h-11">
              <a href={`tel:${tel}`}>
                <Phone aria-hidden="true" />
                Call
              </a>
            </Button>
          ) : (
            <span className="text-muted-foreground grid min-h-11 place-items-center text-xs">No phone</span>
          )}
          {canRecord && (
            <>
              <Button className="bg-success hover:bg-success/90 min-h-11 text-white" disabled={pending} onClick={onDelivered}>
                <Check aria-hidden="true" />
                Delivered
              </Button>
              <Button variant="destructive" className="min-h-11" disabled={pending} onClick={() => setFailing(true)}>
                <X aria-hidden="true" />
                Failed
              </Button>
            </>
          )}
        </div>
      )}

      <FailSheet
        open={failing}
        customer={stop.customer_name}
        pending={pending}
        onClose={() => setFailing(false)}
        onSubmit={(reason, note) => {
          setFailing(false)
          onFailed(reason, note)
        }}
      />
    </article>
  )
}
