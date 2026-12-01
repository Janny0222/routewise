import { MapPin, Pencil, Plus, Search, Upload, XCircle } from 'lucide-react'
import { useEffect, useState } from 'react'
import { toast } from 'sonner'
import { NativeSelect } from '@/components/NativeSelect'
import { PageHeader } from '@/components/PageHeader'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { Skeleton } from '@/components/ui/skeleton'
import { Textarea } from '@/components/ui/textarea'
import { FormAlert } from '@/features/auth/FormAlert'
import { EmptyPanel } from '@/features/fleet/FleetPage'
import { useCurrentWorkspace } from '@/features/workspaces/context'
import { errorMessage } from '@/lib/api/errors'
import type { Delivery, DeliveryStatus, LocationStatus } from '@/lib/api/types'
import {
  deliveryStatusLabels,
  formatNumber,
  locationStatusLabels,
  priorityLabels,
} from '@/lib/labels'
import { canWriteResources } from '@/lib/permissions'
import { formatWindow } from '@/lib/time'
import { cn } from '@/lib/utils'
import {
  deliveriesApi,
  needsLocation,
  useDeliveries,
  useDeliveryMutation,
  useDeliverySummary,
  type DeliveryFilters,
} from './api'
import { DeliverySheet } from './DeliverySheet'
import { ImportDialog } from './ImportDialog'
import { LocateRunner } from './LocateRunner'
import { LocationSheet } from './LocationSheet'

const PAGE_SIZE = 25
const EDITABLE: DeliveryStatus[] = ['pending', 'planned']
const CANCELLABLE: DeliveryStatus[] = ['pending', 'planned', 'assigned']

const locationTone: Record<LocationStatus, string> = {
  verified: 'text-success',
  pending: 'text-muted-foreground',
  needs_review: 'text-warning',
  failed: 'text-destructive',
}

function useDebounced<T>(value: T, ms = 300): T {
  const [debounced, setDebounced] = useState(value)
  useEffect(() => {
    const t = setTimeout(() => setDebounced(value), ms)
    return () => clearTimeout(t)
  }, [value, ms])
  return debounced
}

export function DeliveriesPage() {
  const workspace = useCurrentWorkspace()
  const canWrite = canWriteResources(workspace.role)
  const [search, setSearch] = useState('')
  const [status, setStatus] = useState<DeliveryStatus | ''>('')
  const [location, setLocation] = useState<LocationStatus | ''>('')
  const [page, setPage] = useState(1)
  const q = useDebounced(search)
  const filters: DeliveryFilters = { q, status, location_status: location, page, page_size: PAGE_SIZE }
  const list = useDeliveries(workspace.id, filters)
  const summary = useDeliverySummary(workspace.id)

  const [editing, setEditing] = useState<Delivery | 'new' | null>(null)
  const [locating, setLocating] = useState<Delivery | null>(null)
  const [cancelling, setCancelling] = useState<Delivery | null>(null)
  const [importing, setImporting] = useState(false)

  const missing = needsLocation(summary.data)
  const pending = summary.data?.by_location_status.pending ?? 0
  const totalPages = Math.max(1, Math.ceil((list.data?.total ?? 0) / PAGE_SIZE))


  return (
    <>
      <PageHeader
        title="Deliveries"
        description={
          summary.data
            ? `${summary.data.total} in this workspace. Times shown in ${workspace.timezone.replaceAll('_', ' ')} time.`
            : 'Orders to deliver, with where and when.'
        }
        actions={
          canWrite && (
            <>
              <Button variant="outline" onClick={() => setImporting(true)}>
                <Upload aria-hidden="true" />
                Import CSV
              </Button>
              <Button onClick={() => setEditing('new')}>
                <Plus aria-hidden="true" />
                New delivery
              </Button>
            </>
          )
        }
      />

      {missing > 0 && (
        <div className="border-warning/40 bg-card mb-4 flex flex-wrap items-center gap-3 rounded-xl border px-4 py-3 text-sm">
          <MapPin aria-hidden="true" className="text-warning size-4" />
          <span className="font-semibold">
            {missing} {missing === 1 ? 'delivery needs' : 'deliveries need'} a location
          </span>
          <span className="text-muted-foreground">Routes can only include located deliveries.</span>
          <div className="ml-auto flex flex-wrap gap-2">
            <Button variant="ghost" size="sm" onClick={() => {
              setLocation('needs_review')
              setPage(1)
            }}>
              Show ones to review
            </Button>
            {canWrite && <LocateRunner pendingCount={pending} />}
          </div>
        </div>
      )}

      <div className="mb-4 grid gap-3 sm:grid-cols-[1fr_auto_auto]">
        <div className="relative">
          <Label htmlFor="delivery-search" className="sr-only">
            Search deliveries
          </Label>
          <Search aria-hidden="true" className="text-muted-foreground absolute top-1/2 left-3 size-4 -translate-y-1/2" />
          <Input
            id="delivery-search"
            type="search"
            aria-label="Search deliveries"
            placeholder="Search reference, customer or address"
            value={search}
            onChange={(e) => {
              setSearch(e.target.value)
              setPage(1)
            }}
            className="h-10 pl-9"
          />
        </div>
        <NativeSelect label="Status" className="sm:w-44" value={status} onChange={(e) => {
          setStatus(e.target.value as DeliveryStatus | '')
          setPage(1)
        }}>
          <option value="">Any status</option>
          {Object.entries(deliveryStatusLabels).map(([value, label]) => (
            <option key={value} value={value}>{label}</option>
          ))}
        </NativeSelect>
        <NativeSelect label="Location" className="sm:w-44" value={location} onChange={(e) => {
          setLocation(e.target.value as LocationStatus | '')
          setPage(1)
        }}>
          <option value="">Any location</option>
          {Object.entries(locationStatusLabels).map(([value, label]) => (
            <option key={value} value={value}>{label}</option>
          ))}
        </NativeSelect>
      </div>

      {list.isPending ? (
        <Skeleton className="h-64 rounded-2xl" />
      ) : list.isError ? (
        <FormAlert>{errorMessage(list.error)}</FormAlert>
      ) : list.data.items.length === 0 ? (
        q || status || location ? (
          <EmptyPanel title="No matches" description="Try a different search or clear the filters." />
        ) : (
          <EmptyPanel
            title="No deliveries yet"
            description="Add deliveries one by one, or import a spreadsheet of orders."
            action={canWrite && <Button onClick={() => setImporting(true)}>Import CSV</Button>}
          />
        )
      ) : (
        <>
          <ul aria-label="Deliveries" className="bg-card divide-y rounded-2xl border">
            {list.data.items.map((d) => (
              <li key={d.id} aria-label={`${d.reference} ${d.customer_name}`} className="grid gap-3 p-4 md:grid-cols-[minmax(0,2fr)_minmax(0,1fr)_minmax(0,1fr)_auto] md:items-center">
                <div className="min-w-0">
                  <p className="flex flex-wrap items-center gap-2">
                    <span className="font-mono text-sm font-semibold">{d.reference}</span>
                    {d.priority !== 'normal' && (
                      <Badge variant={d.priority === 'urgent' || d.priority === 'high' ? 'default' : 'outline'}>
                        {priorityLabels[d.priority]}
                      </Badge>
                    )}
                    {d.status !== 'pending' && <Badge variant="outline">{deliveryStatusLabels[d.status]}</Badge>}
                  </p>
                  <p className="mt-0.5 truncate font-semibold">{d.customer_name}</p>
                  <p className="text-muted-foreground truncate text-sm">{d.address}</p>
                </div>
                <div className="text-sm">
                  <p>{formatWindow(d.window_start, d.window_end, workspace.timezone)}</p>
                  <p className="text-muted-foreground tabular">{formatNumber(d.weight_kg)} kg</p>
                </div>
                <p className={cn('flex items-center gap-1.5 text-sm font-medium', locationTone[d.location_status])}>
                  <MapPin aria-hidden="true" className="size-4" />
                  {locationStatusLabels[d.location_status]}
                </p>
                {canWrite && EDITABLE.includes(d.status) && (
                  <div className="flex gap-1 md:justify-end">
                    <Button variant="ghost" size="icon" aria-label={`Set location for ${d.reference}`} onClick={() => setLocating(d)}>
                      <MapPin aria-hidden="true" />
                    </Button>
                    <Button variant="ghost" size="icon" aria-label={`Edit ${d.reference}`} onClick={() => setEditing(d)}>
                      <Pencil aria-hidden="true" />
                    </Button>
                    {CANCELLABLE.includes(d.status) && (
                      <Button variant="ghost" size="icon" aria-label={`Cancel ${d.reference}`} onClick={() => setCancelling(d)}>
                        <XCircle aria-hidden="true" />
                      </Button>
                    )}
                  </div>
                )}
              </li>
            ))}
          </ul>
          {totalPages > 1 && (
            <nav aria-label="Pages" className="mt-4 flex items-center justify-between text-sm">
              <Button variant="outline" size="sm" disabled={page === 1} onClick={() => setPage(page - 1)}>
                Previous
              </Button>
              <span className="text-muted-foreground">
                Page {page} of {totalPages}
              </span>
              <Button variant="outline" size="sm" disabled={page >= totalPages} onClick={() => setPage(page + 1)}>
                Next
              </Button>
            </nav>
          )}
        </>
      )}

      <DeliverySheet key={editing === 'new' ? 'new' : `edit-${editing?.id ?? 'closed'}`} delivery={editing} onClose={() => setEditing(null)} />
      <LocationSheet key={`location-${locating?.id ?? 'closed'}`} delivery={locating} onClose={() => setLocating(null)} />
      <CancelDialog delivery={cancelling} onClose={() => setCancelling(null)} />
      <ImportDialog open={importing} onOpenChange={setImporting} />
    </>
  )
}

function CancelDialog({ delivery, onClose }: { delivery: Delivery | null; onClose: () => void }) {
  const workspace = useCurrentWorkspace()
  const [reason, setReason] = useState('')
  const cancel = useDeliveryMutation(workspace.id, (id: string) =>
    deliveriesApi.cancel(workspace.id, id, reason.trim() || undefined),
  )
  return (
    <Dialog
      open={delivery !== null}
      onOpenChange={(open) => {
        if (!open) {
          setReason('')
          cancel.reset()
          onClose()
        }
      }}
    >
      <DialogContent>
        <DialogHeader>
          <DialogTitle>Cancel {delivery?.reference}?</DialogTitle>
          <DialogDescription>It stays in the list as cancelled and won't be planned.</DialogDescription>
        </DialogHeader>
        {cancel.isError && <FormAlert>{errorMessage(cancel.error)}</FormAlert>}
        <div className="grid gap-1.5">
          <Label htmlFor="cancel-reason">Reason (optional)</Label>
          <Textarea id="cancel-reason" rows={2} value={reason} onChange={(e) => setReason(e.target.value)} />
        </div>
        <DialogFooter>
          <Button variant="outline" onClick={onClose}>
            Keep delivery
          </Button>
          <Button
            variant="destructive"
            disabled={cancel.isPending}
            onClick={() =>
              delivery &&
              cancel.mutate(delivery.id, {
                onSuccess: () => {
                  toast.success(`${delivery.reference} was cancelled.`)
                  setReason('')
                  onClose()
                },
              })
            }
          >
            Cancel delivery
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  )
}
