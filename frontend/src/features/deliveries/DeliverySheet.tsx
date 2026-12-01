import { zodResolver } from '@hookform/resolvers/zod'
import { useState } from 'react'
import { useForm } from 'react-hook-form'
import { toast } from 'sonner'
import { z } from 'zod'
import { ConfirmDialog } from '@/components/ConfirmDialog'
import { FormField } from '@/components/FormField'
import { NativeSelect } from '@/components/NativeSelect'
import { Button } from '@/components/ui/button'
import { Label } from '@/components/ui/label'
import {
  Sheet,
  SheetContent,
  SheetDescription,
  SheetFooter,
  SheetHeader,
  SheetTitle,
} from '@/components/ui/sheet'
import { Textarea } from '@/components/ui/textarea'
import { FormAlert } from '@/features/auth/FormAlert'
import { useCurrentWorkspace } from '@/features/workspaces/context'
import { errorMessage, isApiError, toFieldErrors } from '@/lib/api/errors'
import type { Delivery, DeliveryInput } from '@/lib/api/types'
import { formatNumber, priorityLabels } from '@/lib/labels'
import { isoToZonedLocal, zonedLocalToIso } from '@/lib/time'
import { deliveriesApi, useDeliveryMutation } from './api'

const decimal = z
  .string()
  .trim()
  .refine((v) => v === '' || /^\d+(\.\d{1,3})?$/.test(v), 'Use a number, like 12.5.')

const schema = z
  .object({
    reference: z.string().trim().min(1, 'Give the delivery a reference, like an order number.').max(64),
    customer_name: z.string().trim().min(1, 'Enter who receives it.').max(120),
    address: z.string().trim().min(1, 'Enter the delivery address.').max(300),
    contact_phone: z.string().trim().max(32),
    weight_kg: decimal,
    priority: z.enum(['low', 'normal', 'high', 'urgent']),
    window_start: z.string(),
    window_end: z.string(),
    service_minutes: z.string().trim().refine((v) => v === '' || (/^\d+$/.test(v) && Number(v) <= 240), 'Use 0 to 240 minutes.'),
    notes: z.string().max(1000),
  })
  .refine((v) => !v.window_start || !v.window_end || v.window_start < v.window_end, {
    path: ['window_end'],
    message: 'The latest arrival must be after the earliest.',
  })
type Values = z.infer<typeof schema>

function toValues(d: Delivery | null, tz: string): Values {
  return {
    reference: d?.reference ?? '',
    customer_name: d?.customer_name ?? '',
    address: d?.address ?? '',
    contact_phone: d?.contact_phone ?? '',
    weight_kg: d ? formatNumber(d.weight_kg).replaceAll(',', '') : '',
    priority: d?.priority ?? 'normal',
    window_start: isoToZonedLocal(d?.window_start, tz),
    window_end: isoToZonedLocal(d?.window_end, tz),
    service_minutes: d ? String(d.service_minutes) : '',
    notes: d?.notes ?? '',
  }
}

function toPayload(v: Values, tz: string): DeliveryInput {
  const payload: DeliveryInput = {
    reference: v.reference,
    customer_name: v.customer_name,
    address: v.address,
    priority: v.priority,
    weight_kg: v.weight_kg || '0',
    window_start: zonedLocalToIso(v.window_start, tz),
    window_end: zonedLocalToIso(v.window_end, tz),
    contact_phone: v.contact_phone || null,
    notes: v.notes || null,
  }
  if (v.service_minutes) payload.service_minutes = Number(v.service_minutes)
  return payload
}

export function DeliverySheet({
  delivery,
  onClose,
}: {
  delivery: Delivery | 'new' | null
  onClose: () => void
}) {
  const workspace = useCurrentWorkspace()
  const tz = workspace.timezone
  const existing = delivery === 'new' ? null : delivery
  const [confirmDelete, setConfirmDelete] = useState(false)
  const form = useForm<Values>({ resolver: zodResolver(schema), defaultValues: toValues(existing, tz) })
  const { errors } = form.formState
  const save = useDeliveryMutation(workspace.id, (v: Values) =>
    existing
      ? deliveriesApi.update(workspace.id, existing.id, toPayload(v, tz))
      : deliveriesApi.create(workspace.id, toPayload(v, tz)),
  )
  const remove = useDeliveryMutation(workspace.id, (id: string) => deliveriesApi.remove(workspace.id, id))

  const onSubmit = form.handleSubmit(async (values) => {
    try {
      await save.mutateAsync(values)
      toast.success(existing ? 'Delivery updated.' : 'Delivery added.')
      onClose()
    } catch (error) {
      if (!isApiError(error)) return
      if (error.code === 'DELIVERY_REFERENCE_TAKEN') form.setError('reference', { message: error.message })
      for (const [field, message] of Object.entries(toFieldErrors(error))) {
        if (field in values) form.setError(field as keyof Values, { message })
      }
    }
  })

  const showAlert = save.isError && !(isApiError(save.error) && ['DELIVERY_REFERENCE_TAKEN', 'VALIDATION_ERROR'].includes(save.error.code))

  return (
    <Sheet open={delivery !== null} onOpenChange={(open) => !open && onClose()}>
      <SheetContent className="w-full overflow-y-auto sm:max-w-lg">
        <form onSubmit={onSubmit} noValidate className="flex min-h-full flex-col">
          <SheetHeader>
            <SheetTitle>{existing ? `Edit ${existing.reference}` : 'New delivery'}</SheetTitle>
            <SheetDescription>
              Times are in {tz.replaceAll('_', ' ')} time. Changing the address clears its location.
            </SheetDescription>
          </SheetHeader>
          <div className="grid gap-4 px-4">
            {showAlert && <FormAlert>{errorMessage(save.error)}</FormAlert>}
            <div className="grid grid-cols-2 gap-3">
              <FormField label="Reference" error={errors.reference?.message} {...form.register('reference')} />
              <NativeSelect label="Priority" {...form.register('priority')}>
                {Object.entries(priorityLabels).map(([value, label]) => (
                  <option key={value} value={value}>{label}</option>
                ))}
              </NativeSelect>
            </div>
            <FormField label="Customer" error={errors.customer_name?.message} {...form.register('customer_name')} />
            <FormField label="Address" error={errors.address?.message} {...form.register('address')} />
            <div className="grid grid-cols-2 gap-3">
              <FormField label="Weight (kg)" inputMode="decimal" error={errors.weight_kg?.message} {...form.register('weight_kg')} />
              <FormField label="Time at stop (min)" inputMode="numeric" placeholder="5" error={errors.service_minutes?.message} {...form.register('service_minutes')} />
            </div>
            <div className="grid gap-3 sm:grid-cols-2">
              <FormField label="Earliest arrival" type="datetime-local" error={errors.window_start?.message} {...form.register('window_start')} />
              <FormField label="Latest arrival" type="datetime-local" error={errors.window_end?.message} {...form.register('window_end')} />
            </div>
            <FormField label="Contact phone" type="tel" error={errors.contact_phone?.message} {...form.register('contact_phone')} />
            <div className="grid gap-1.5">
              <Label htmlFor="delivery-notes">Notes for the driver</Label>
              <Textarea id="delivery-notes" rows={3} {...form.register('notes')} />
            </div>
          </div>
          <SheetFooter className="mt-auto flex-row justify-between">
            {existing?.status === 'pending' ? (
              <Button type="button" variant="ghost" className="text-destructive" onClick={() => setConfirmDelete(true)}>
                Delete
              </Button>
            ) : (
              <span />
            )}
            <Button type="submit" disabled={save.isPending}>
              {save.isPending ? 'Saving…' : 'Save delivery'}
            </Button>
          </SheetFooter>
        </form>
        {existing && (
          <ConfirmDialog
            open={confirmDelete}
            onOpenChange={setConfirmDelete}
            title={`Delete ${existing.reference}?`}
            description="Use this for mistakes. To keep a record, cancel the delivery instead."
            confirmLabel="Delete delivery"
            pending={remove.isPending}
            error={remove.error}
            onConfirm={() =>
              remove.mutate(existing.id, {
                onSuccess: () => {
                  toast.success(`${existing.reference} was deleted.`)
                  setConfirmDelete(false)
                  onClose()
                },
              })
            }
          />
        )}
      </SheetContent>
    </Sheet>
  )
}
