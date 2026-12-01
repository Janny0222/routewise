import { zodResolver } from '@hookform/resolvers/zod'
import { MapPin, Plus, Star } from 'lucide-react'
import { useState } from 'react'
import { useForm } from 'react-hook-form'
import { toast } from 'sonner'
import { z } from 'zod'
import { ConfirmDialog } from '@/components/ConfirmDialog'
import { FormField } from '@/components/FormField'
import { LocationPicker, type PickedLocation } from '@/components/map/LocationPicker'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import {
  Sheet,
  SheetContent,
  SheetDescription,
  SheetFooter,
  SheetHeader,
  SheetTitle,
} from '@/components/ui/sheet'
import { Skeleton } from '@/components/ui/skeleton'
import { FormAlert } from '@/features/auth/FormAlert'
import { useCurrentWorkspace } from '@/features/workspaces/context'
import { errorMessage } from '@/lib/api/errors'
import type { Warehouse } from '@/lib/api/types'
import { canWriteResources } from '@/lib/permissions'
import { warehousesApi } from './api'
import { EmptyPanel } from './FleetPage'
import { useFleetMutation, useWarehouses } from './queries'

export function DepotsTab() {
  const workspace = useCurrentWorkspace()
  const depots = useWarehouses(workspace.id)
  const canWrite = canWriteResources(workspace.role)
  const [editing, setEditing] = useState<Warehouse | 'new' | null>(null)
  const [deleting, setDeleting] = useState<Warehouse | null>(null)
  const remove = useFleetMutation(workspace.id, 'warehouses', (id: string) => warehousesApi.remove(workspace.id, id))
  const makeDefault = useFleetMutation(workspace.id, 'warehouses', (id: string) => warehousesApi.setDefault(workspace.id, id))

  if (depots.isPending) return <Skeleton className="h-48 rounded-2xl" />
  if (depots.isError) return <FormAlert>{errorMessage(depots.error)}</FormAlert>

  const addButton = canWrite && (
    <Button onClick={() => setEditing('new')}>
      <Plus aria-hidden="true" />
      Add depot
    </Button>
  )

  return (
    <>
      {depots.data.length === 0 ? (
        <EmptyPanel
          title="No depots yet"
          description="A depot is where vehicles load up and start their routes. Add at least one before planning."
          action={addButton}
        />
      ) : (
        <>
          <div className="mb-4 flex justify-end">{addButton}</div>
          <ul className="grid gap-4 md:grid-cols-2">
            {depots.data.map((w) => (
              <li key={w.id}>
                <article aria-label={w.name} className="bg-card flex h-full flex-col rounded-2xl border p-5">
                  <div className="flex items-start gap-3">
                    <span className="bg-navy text-background grid size-10 shrink-0 place-items-center rounded-xl">
                      <MapPin aria-hidden="true" className="size-5" />
                    </span>
                    <div className="min-w-0 flex-1">
                      <h3 className="font-bold">{w.name}</h3>
                      <p className="text-muted-foreground text-sm">{w.address}</p>
                    </div>
                    {w.is_default && <Badge>Default</Badge>}
                  </div>
                  <p className="mt-3 text-sm">
                    {w.lat !== null && w.lng !== null ? (
                      <span className="text-muted-foreground tabular">
                        {w.lat.toFixed(5)}, {w.lng.toFixed(5)}
                      </span>
                    ) : (
                      <span className="text-warning font-medium">Location not set</span>
                    )}
                  </p>
                  {canWrite && (
                    <div className="mt-auto flex flex-wrap justify-end gap-1 pt-4">
                      {!w.is_default && (
                        <Button
                          variant="ghost"
                          size="sm"
                          disabled={makeDefault.isPending}
                          onClick={() =>
                            makeDefault.mutate(w.id, {
                              onSuccess: () => toast.success(`${w.name} is now the default depot.`),
                              onError: (e) => toast.error(errorMessage(e)),
                            })
                          }
                        >
                          <Star aria-hidden="true" />
                          Make default
                        </Button>
                      )}
                      <Button variant="ghost" size="sm" aria-label={`Edit ${w.name}`} onClick={() => setEditing(w)}>
                        Edit
                      </Button>
                      <Button variant="ghost" size="sm" aria-label={`Delete ${w.name}`} onClick={() => setDeleting(w)}>
                        Delete
                      </Button>
                    </div>
                  )}
                </article>
              </li>
            ))}
          </ul>
        </>
      )}

      <DepotSheet
        key={editing === 'new' ? 'new' : (editing?.id ?? 'closed')}
        depot={editing}
        onClose={() => setEditing(null)}
      />
      <ConfirmDialog
        open={deleting !== null}
        onOpenChange={(open) => !open && setDeleting(null)}
        title={`Delete ${deleting?.name ?? 'depot'}?`}
        description={
          deleting?.is_default
            ? 'This is your default depot. Pick another default afterwards.'
            : "It won't be offered for new route plans."
        }
        confirmLabel="Delete depot"
        pending={remove.isPending}
        error={remove.error}
        onConfirm={() =>
          deleting &&
          remove.mutate(deleting.id, {
            onSuccess: () => {
              toast.success(`${deleting.name} was deleted.`)
              setDeleting(null)
            },
          })
        }
      />
    </>
  )
}

const schema = z.object({
  name: z.string().trim().min(1, 'Give the depot a name.').max(120),
  address: z.string().trim().min(1, 'Enter the depot’s address.').max(300),
})
type Values = z.infer<typeof schema>

function DepotSheet({ depot, onClose }: { depot: Warehouse | 'new' | null; onClose: () => void }) {
  const workspace = useCurrentWorkspace()
  const existing = depot === 'new' ? null : depot
  const [location, setLocation] = useState<PickedLocation | null>(
    existing && existing.lat !== null && existing.lng !== null
      ? { lat: existing.lat, lng: existing.lng, label: null, source: existing.geocode_source ?? 'manual' }
      : null,
  )
  const form = useForm<Values>({
    resolver: zodResolver(schema),
    defaultValues: { name: existing?.name ?? '', address: existing?.address ?? '' },
  })
  const { errors } = form.formState
  const save = useFleetMutation(workspace.id, 'warehouses', (values: Values) => {
    const payload = { ...values, lat: location?.lat ?? null, lng: location?.lng ?? null }
    return existing
      ? warehousesApi.update(workspace.id, existing.id, payload)
      : warehousesApi.create(workspace.id, payload)
  })

  const onSubmit = form.handleSubmit(async (values) => {
    try {
      await save.mutateAsync(values)
      toast.success(existing ? 'Depot updated.' : 'Depot added.')
      onClose()
    } catch {
      // Shown below.
    }
  })

  return (
    <Sheet open={depot !== null} onOpenChange={(open) => !open && onClose()}>
      <SheetContent className="w-full overflow-y-auto sm:max-w-lg">
        <form onSubmit={onSubmit} noValidate className="flex min-h-full flex-col">
          <SheetHeader>
            <SheetTitle>{existing ? `Edit ${existing.name}` : 'Add a depot'}</SheetTitle>
            <SheetDescription>Routes start here, so set the location precisely.</SheetDescription>
          </SheetHeader>
          <div className="grid gap-4 px-4">
            {save.isError && <FormAlert>{errorMessage(save.error)}</FormAlert>}
            <FormField label="Name" error={errors.name?.message} {...form.register('name')} />
            <FormField label="Address" error={errors.address?.message} {...form.register('address')} />
            <LocationPicker
              workspaceId={workspace.id}
              value={location}
              onChange={setLocation}
              initialQuery={existing?.address ?? ''}
            />
          </div>
          <SheetFooter className="mt-auto">
            <Button type="submit" disabled={save.isPending}>
              {save.isPending ? 'Saving…' : 'Save depot'}
            </Button>
          </SheetFooter>
        </form>
      </SheetContent>
    </Sheet>
  )
}
