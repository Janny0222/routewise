import { useState } from 'react'
import { Button } from '@/components/ui/button'
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from '@/components/ui/dialog'
import { Label } from '@/components/ui/label'
import { Textarea } from '@/components/ui/textarea'
import type { FailureReason } from '@/lib/api/types'
import { failureReasonLabels } from '@/lib/labels'

/** Pick why a delivery failed; "Other" needs a short note. */
export function FailSheet({
  open,
  customer,
  pending,
  onClose,
  onSubmit,
}: {
  open: boolean
  customer: string
  pending: boolean
  onClose: () => void
  onSubmit: (reason: FailureReason, note: string) => void
}) {
  const [reason, setReason] = useState<FailureReason | null>(null)
  const [note, setNote] = useState('')
  const ready = reason !== null && (reason !== 'other' || note.trim().length > 0)

  return (
    <Dialog open={open} onOpenChange={(next) => !next && onClose()}>
      <DialogContent>
        <DialogHeader>
          <DialogTitle>Why couldn’t you deliver?</DialogTitle>
          <DialogDescription>{customer}</DialogDescription>
        </DialogHeader>
        <fieldset className="grid gap-1.5">
          <legend className="sr-only">Reason</legend>
          {Object.entries(failureReasonLabels).map(([value, label]) => (
            <label key={value} className="hover:bg-muted/60 flex min-h-11 items-center gap-3 rounded-lg border px-3 text-sm">
              <input
                type="radio"
                name="failure-reason"
                value={value}
                checked={reason === value}
                onChange={() => setReason(value as FailureReason)}
                className="accent-primary size-4"
              />
              {label}
            </label>
          ))}
        </fieldset>
        <div className="grid gap-1.5">
          <Label htmlFor="fail-note">Note</Label>
          <Textarea
            id="fail-note"
            maxLength={300}
            value={note}
            onChange={(e) => setNote(e.target.value)}
            placeholder={reason === 'other' ? 'Required for Other' : 'Optional'}
          />
        </div>
        <DialogFooter>
          <Button variant="outline" className="min-h-11" onClick={onClose}>Back</Button>
          <Button
            variant="destructive"
            className="min-h-11"
            disabled={!ready || pending}
            onClick={() => reason && onSubmit(reason, note.trim())}
          >
            Mark failed
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  )
}
