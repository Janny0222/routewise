import { zodResolver } from '@hookform/resolvers/zod'
import { Bike, Pencil, Plus, Trash2, Truck, Car, Package } from 'lucide-react'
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
import { useCurrentWorkspace } from '@/features/workspaces/context'
import { errorMessage, isApiError } from '@/lib/api/errors'
import type { Driver, Vehicle, VehicleInput, VehicleType } from '@/lib/api/types'
import { formatNumber, fuelLabels, vehicleStatusLabels, vehicleTypeLabels } from '@/lib/labels'
import { canWriteResources } from '@/lib/permissions'
import { vehiclesApi } from './api'
import { EmptyPanel } from './FleetPage'
import { useDrivers, useFleetMutation, useVehicles } from './queries'

const typeIcons: Record<VehicleType, typeof Truck> = { motorcycle: Bike, van: Car, truck: Truck, custom: Package }

export function VehiclesTab() {
  const workspace = useCurrentWorkspace()
  const vehicles = useVehicles(workspace.id)
  const drivers = useDrivers(workspace.id)
  const canWrite = canWriteResources(workspace.role)
  const [editing, setEditing] = useState<Vehicle | 'new' | null>(null)
  const [deleting, setDeleting] = useState<Vehicle | null>(null)
  const remove = useFleetMutation(workspace.id, 'vehicles', (id: string) => vehiclesApi.remove(workspace.id, id))
  const driverName = (id: string | null) => drivers.data?.find((d) => d.id === id)?.name

  if (vehicles.isPending) return <Skeleton className="h-48 rounded-2xl" />
  if (vehicles.isError) return <FormAlert>{errorMessage(vehicles.error)}</FormAlert>

  const addButton = canWrite && (
    <Button onClick={() => setEditing('new')}>
      <Plus aria-hidden="true" />
      Add vehicle
    </Button>
  )

  return (
    <>
      {vehicles.data.length === 0 ? (
        <EmptyPanel
          title="No vehicles yet"
          description="Add each van, truck or motorcycle with its load capacity and fuel efficiency. Routes are planned around these numbers."
          action={addButton}
        />
      ) : (
        <>
          <div className="mb-4 flex justify-end">{addButton}</div>
          <ul className="grid gap-4 sm:grid-cols-2 xl:grid-cols-3">
            {vehicles.data.map((v) => {
              const Icon = typeIcons[v.type]
              return (
                <li key={v.id}>
                  <article aria-label={v.name} className="bg-card flex h-full flex-col rounded-2xl border p-5">
                    <div className="flex items-start gap-3">
                      <span className="bg-accent text-accent-foreground grid size-10 shrink-0 place-items-center rounded-xl">
                        <Icon aria-hidden="true" className="size-5" />
                      </span>
                      <div className="min-w-0 flex-1">
                        <h3 className="truncate font-bold">{v.name}</h3>
                        <p className="text-muted-foreground text-sm">
                          <span className="font-mono">{v.code}</span>
                          {v.plate_number ? `, plate ${v.plate_number}` : ''}
                        </p>
                      </div>
                      <Badge variant={v.status === 'available' ? 'secondary' : 'outline'}>
                        {vehicleStatusLabels[v.status]}
                      </Badge>
                    </div>
                    <dl className="mt-4 grid grid-cols-2 gap-x-4 gap-y-2 text-sm">
                      <dt className="text-muted-foreground">Capacity</dt>
                      <dd className="tabular">{formatNumber(v.capacity_kg)} kg</dd>
                      <dt className="text-muted-foreground">Efficiency</dt>
                      <dd className="tabular">
                        {formatNumber(v.km_per_liter)} km/L, {fuelLabels[v.fuel_type].toLowerCase()}
                      </dd>
                      <dt className="text-muted-foreground">Driver</dt>
                      <dd>{driverName(v.driver_id) ?? <span className="text-muted-foreground">Unassigned</span>}</dd>
                    </dl>
                    {canWrite && (
                      <div className="mt-auto flex justify-end gap-1 pt-4">
                        <Button variant="ghost" size="sm" aria-label={`Edit ${v.name}`} onClick={() => setEditing(v)}>
                          <Pencil aria-hidden="true" />
                          Edit
                        </Button>
                        <Button variant="ghost" size="sm" aria-label={`Delete ${v.name}`} onClick={() => setDeleting(v)}>
                          <Trash2 aria-hidden="true" />
                          Delete
                        </Button>
                      </div>
                    )}
                  </article>
                </li>
              )
            })}
          </ul>
        </>
      )}

      <VehicleSheet
        key={editing === 'new' ? 'new' : (editing?.id ?? 'closed')}
        vehicle={editing}
        drivers={drivers.data ?? []}
        onClose={() => setEditing(null)}
      />
      <ConfirmDialog
        open={deleting !== null}
        onOpenChange={(open) => !open && setDeleting(null)}
        title={`Delete ${deleting?.name ?? 'vehicle'}?`}
        description="It won't be offered for new route plans. Past plans keep their record of it."
        confirmLabel="Delete vehicle"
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

const decimal = (label: string, required: boolean) => {
  const base = z.string().trim()
  const shaped = base.refine((v) => v === '' || (/^\d+(\.\d{1,2})?$/.test(v) && Number(v) > 0), {
    message: `Use a number above 0 with up to 2 decimals.`,
  })
  return required ? shaped.refine((v) => v !== '', { message: label }) : shaped
}

const schema = z.object({
  name: z.string().trim().min(1, 'Give the vehicle a name.').max(120),
  code: z.string().trim().min(1, 'Give it a short code, like VAN-01.').max(32),
  plate_number: z.string().trim().max(20),
  type: z.enum(['motorcycle', 'van', 'truck', 'custom']),
  capacity_kg: decimal('Enter the capacity in kilograms.', true),
  km_per_liter: decimal('Enter how many kilometers it does per liter.', true),
  fuel_type: z.enum(['gasoline', 'diesel', 'electric', 'other']),
  status: z.enum(['available', 'assigned', 'unavailable', 'maintenance']),
  driver_id: z.string(),
})
type Values = z.infer<typeof schema>

function toValues(v: Vehicle | null): Values {
  return {
    name: v?.name ?? '',
    code: v?.code ?? '',
    plate_number: v?.plate_number ?? '',
    type: v?.type ?? 'van',
    capacity_kg: v ? formatNumber(v.capacity_kg).replaceAll(',', '') : '',
    km_per_liter: v ? formatNumber(v.km_per_liter).replaceAll(',', '') : '',
    fuel_type: v?.fuel_type ?? 'gasoline',
    status: v?.status ?? 'available',
    driver_id: v?.driver_id ?? '',
  }
}

function toPayload(values: Values): VehicleInput {
  const payload: VehicleInput = {
    name: values.name,
    code: values.code,
    type: values.type,
    capacity_kg: values.capacity_kg,
    km_per_liter: values.km_per_liter,
    fuel_type: values.fuel_type,
    status: values.status,
  }
  if (values.plate_number) payload.plate_number = values.plate_number
  if (values.driver_id) payload.driver_id = values.driver_id
  return payload
}

function VehicleSheet({
  vehicle,
  drivers,
  onClose,
}: {
  vehicle: Vehicle | 'new' | null
  drivers: Driver[]
  onClose: () => void
}) {
  const workspace = useCurrentWorkspace()
  const existing = vehicle === 'new' ? null : vehicle
  const form = useForm<Values>({ resolver: zodResolver(schema), defaultValues: toValues(existing) })
  const { errors } = form.formState
  const save = useFleetMutation(workspace.id, 'vehicles', (values: Values) => {
    const payload = toPayload(values)
    if (!existing) return vehiclesApi.create(workspace.id, payload)
    return vehiclesApi.update(workspace.id, existing.id, { ...payload, driver_id: values.driver_id || null })
  })

  const onSubmit = form.handleSubmit(async (values) => {
    try {
      await save.mutateAsync(values)
      toast.success(existing ? 'Vehicle updated.' : 'Vehicle added.')
      onClose()
    } catch (error) {
      if (isApiError(error) && error.code === 'VEHICLE_CODE_TAKEN') {
        form.setError('code', { message: error.message })
      }
    }
  })

  return (
    <Sheet open={vehicle !== null} onOpenChange={(open) => !open && onClose()}>
      <SheetContent className="w-full overflow-y-auto sm:max-w-md">
        <form onSubmit={onSubmit} noValidate className="flex min-h-full flex-col">
          <SheetHeader>
            <SheetTitle>{existing ? `Edit ${existing.name}` : 'Add a vehicle'}</SheetTitle>
            <SheetDescription>Capacity and fuel efficiency drive route plans and cost estimates.</SheetDescription>
          </SheetHeader>
          <div className="grid gap-4 px-4">
            {save.isError && !errors.code && <FormAlert>{errorMessage(save.error)}</FormAlert>}
            <FormField label="Name" error={errors.name?.message} {...form.register('name')} />
            <div className="grid grid-cols-2 gap-3">
              <FormField label="Code" error={errors.code?.message} {...form.register('code')} />
              <FormField label="Plate number" error={errors.plate_number?.message} {...form.register('plate_number')} />
            </div>
            <div className="grid grid-cols-2 gap-3">
              <NativeSelect label="Type" {...form.register('type')}>
                {Object.entries(vehicleTypeLabels).map(([value, label]) => (
                  <option key={value} value={value}>{label}</option>
                ))}
              </NativeSelect>
              <NativeSelect label="Status" {...form.register('status')}>
                {Object.entries(vehicleStatusLabels).map(([value, label]) => (
                  <option key={value} value={value}>{label}</option>
                ))}
              </NativeSelect>
            </div>
            <div className="grid grid-cols-2 gap-3">
              <FormField label="Capacity (kg)" inputMode="decimal" error={errors.capacity_kg?.message} {...form.register('capacity_kg')} />
              <FormField label="Fuel efficiency (km/L)" inputMode="decimal" error={errors.km_per_liter?.message} {...form.register('km_per_liter')} />
            </div>
            <NativeSelect label="Fuel" {...form.register('fuel_type')}>
              {Object.entries(fuelLabels).map(([value, label]) => (
                <option key={value} value={value}>{label}</option>
              ))}
            </NativeSelect>
            <NativeSelect
              label="Driver"
              hint={drivers.length === 0 ? 'Add drivers in the Drivers tab to assign one.' : undefined}
              {...form.register('driver_id')}
            >
              <option value="">Unassigned</option>
              {drivers.map((d) => (
                <option key={d.id} value={d.id}>{d.name}</option>
              ))}
            </NativeSelect>
          </div>
          <SheetFooter className="mt-auto">
            <Button type="submit" disabled={save.isPending}>
              {save.isPending ? 'Saving…' : 'Save vehicle'}
            </Button>
          </SheetFooter>
        </form>
      </SheetContent>
    </Sheet>
  )
}
