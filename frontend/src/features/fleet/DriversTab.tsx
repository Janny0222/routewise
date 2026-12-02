import { zodResolver } from '@hookform/resolvers/zod'
import { Plus } from 'lucide-react'
import { useState } from 'react'
import { useForm } from 'react-hook-form'
import { toast } from 'sonner'
import { z } from 'zod'
import { ConfirmDialog } from '@/components/ConfirmDialog'
import { FormField } from '@/components/FormField'
import { NativeSelect } from '@/components/NativeSelect'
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
import { useMembers } from '@/features/settings/queries'
import { useCurrentWorkspace } from '@/features/workspaces/context'
import { errorMessage } from '@/lib/api/errors'
import type { Driver, DriverInput } from '@/lib/api/types'
import { driverStatusLabels } from '@/lib/labels'
import { canWriteResources } from '@/lib/permissions'
import { driversApi } from './api'
import { EmptyPanel } from './FleetPage'
import { useDrivers, useFleetMutation, useVehicles } from './queries'

export function DriversTab() {
  const workspace = useCurrentWorkspace()
  const drivers = useDrivers(workspace.id)
  const vehicles = useVehicles(workspace.id)
  const members = useMembers(workspace.id)
  const emailOf = (userId: string | null) => members.data?.find((m) => m.user_id === userId)?.email
  const canWrite = canWriteResources(workspace.role)
  const [editing, setEditing] = useState<Driver | 'new' | null>(null)
  const [deleting, setDeleting] = useState<Driver | null>(null)
  const remove = useFleetMutation(workspace.id, 'drivers', (id: string) => driversApi.remove(workspace.id, id))
  const vehicleOf = (driverId: string) => vehicles.data?.find((v) => v.driver_id === driverId)

  if (drivers.isPending) return <Skeleton className="h-48 rounded-2xl" />
  if (drivers.isError) return <FormAlert>{errorMessage(drivers.error)}</FormAlert>

  const addButton = canWrite && (
    <Button onClick={() => setEditing('new')}>
      <Plus aria-hidden="true" />
      Add driver
    </Button>
  )

  return (
    <>
      {drivers.data.length === 0 ? (
        <EmptyPanel
          title="No drivers yet"
          description="Add the people who drive your routes, then assign each one a vehicle."
          action={addButton}
        />
      ) : (
        <>
          <div className="mb-4 flex justify-end">{addButton}</div>
          <ul className="bg-card divide-y rounded-2xl border">
            {drivers.data.map((d) => (
              <li key={d.id}>
                <article aria-label={d.name} className="flex flex-wrap items-center gap-3 p-4">
                  <div className="min-w-0 flex-1">
                    <h3 className="font-semibold">{d.name}</h3>
                    <p className="text-muted-foreground text-sm">
                      {d.phone ?? 'No phone'}
                      {vehicleOf(d.id) ? `, drives ${vehicleOf(d.id)?.name}` : ''}
                    </p>
                    <p className="text-muted-foreground text-xs">
                      {d.user_id
                        ? emailOf(d.user_id)
                          ? `Signs in as ${emailOf(d.user_id)}`
                          : 'Linked to an account'
                        : 'No app access yet — link an account with the Driver role'}
                    </p>
                  </div>
                  <Badge variant={d.status === 'available' ? 'secondary' : 'outline'}>
                    {driverStatusLabels[d.status]}
                  </Badge>
                  {canWrite && (
                    <div className="flex gap-1">
                      <Button variant="ghost" size="sm" aria-label={`Edit ${d.name}`} onClick={() => setEditing(d)}>
                        Edit
                      </Button>
                      <Button variant="ghost" size="sm" aria-label={`Delete ${d.name}`} onClick={() => setDeleting(d)}>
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

      <DriverSheet
        key={editing === 'new' ? 'new' : (editing?.id ?? 'closed')}
        driver={editing}
        onClose={() => setEditing(null)}
      />
      <ConfirmDialog
        open={deleting !== null}
        onOpenChange={(open) => !open && setDeleting(null)}
        title={`Delete ${deleting?.name ?? 'driver'}?`}
        description="They'll be removed from any vehicle they're assigned to."
        confirmLabel="Delete driver"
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
  name: z.string().trim().min(1, 'Enter the driver’s name.').max(120),
  phone: z.string().trim().max(32),
  status: z.enum(['available', 'unavailable']),
  user_id: z.string(),
})
type Values = z.infer<typeof schema>

function DriverSheet({ driver, onClose }: { driver: Driver | 'new' | null; onClose: () => void }) {
  const workspace = useCurrentWorkspace()
  const existing = driver === 'new' ? null : driver
  const form = useForm<Values>({
    resolver: zodResolver(schema),
    defaultValues: {
      name: existing?.name ?? '',
      phone: existing?.phone ?? '',
      status: existing?.status ?? 'available',
      user_id: existing?.user_id ?? '',
    },
  })
  const members = useMembers(workspace.id)
  const driverAccounts = (members.data ?? []).filter((m) => m.role === 'driver')
  const { errors } = form.formState
  const save = useFleetMutation(workspace.id, 'drivers', (values: Values) => {
    const payload: DriverInput = { name: values.name, status: values.status }
    if (values.phone) payload.phone = values.phone
    if (values.user_id) payload.user_id = values.user_id
    return existing
      ? driversApi.update(workspace.id, existing.id, {
          ...payload,
          phone: values.phone || null,
          user_id: values.user_id || null,
        })
      : driversApi.create(workspace.id, payload)
  })

  const onSubmit = form.handleSubmit(async (values) => {
    try {
      await save.mutateAsync(values)
      toast.success(existing ? 'Driver updated.' : 'Driver added.')
      onClose()
    } catch {
      // Shown below.
    }
  })

  return (
    <Sheet open={driver !== null} onOpenChange={(open) => !open && onClose()}>
      <SheetContent className="w-full sm:max-w-md">
        <form onSubmit={onSubmit} noValidate className="flex min-h-full flex-col">
          <SheetHeader>
            <SheetTitle>{existing ? `Edit ${existing.name}` : 'Add a driver'}</SheetTitle>
            <SheetDescription>Drivers can be assigned to a vehicle in the Vehicles tab.</SheetDescription>
          </SheetHeader>
          <div className="grid gap-4 px-4">
            {save.isError && <FormAlert>{errorMessage(save.error)}</FormAlert>}
            <FormField label="Name" error={errors.name?.message} {...form.register('name')} />
            <FormField label="Phone" type="tel" autoComplete="off" error={errors.phone?.message} {...form.register('phone')} />
            <NativeSelect
              label="Linked account"
              hint="The member (Driver role) who sees this driver’s routes on their phone."
              {...form.register('user_id')}
            >
              <option value="">Not linked</option>
              {driverAccounts.map((m) => (
                <option key={m.user_id} value={m.user_id}>{`${m.full_name} (${m.email})`}</option>
              ))}
            </NativeSelect>
            <NativeSelect label="Availability" {...form.register('status')}>
              {Object.entries(driverStatusLabels).map(([value, label]) => (
                <option key={value} value={value}>{label}</option>
              ))}
            </NativeSelect>
          </div>
          <SheetFooter className="mt-auto">
            <Button type="submit" disabled={save.isPending}>
              {save.isPending ? 'Saving…' : 'Save driver'}
            </Button>
          </SheetFooter>
        </form>
      </SheetContent>
    </Sheet>
  )
}
