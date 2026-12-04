import { zodResolver } from '@hookform/resolvers/zod'
import { useMemo, useState } from 'react'
import { useForm } from 'react-hook-form'
import { useNavigate } from 'react-router'
import { toast } from 'sonner'
import { z } from 'zod'
import { FormField } from '@/components/FormField'
import { NativeSelect } from '@/components/NativeSelect'
import { Button } from '@/components/ui/button'
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
  DialogTrigger,
} from '@/components/ui/dialog'
import { FormAlert } from '@/features/auth/FormAlert'
import { useIsGuest } from '@/features/auth/queries'
import { useCurrentWorkspace } from '@/features/workspaces/context'
import { useDeleteWorkspace, useUpdateWorkspace } from '@/features/workspaces/queries'
import { currencyOptions, timeZoneOptions } from '@/features/workspaces/timezones'
import { errorMessage } from '@/lib/api/errors'
import { canDeleteWorkspace, canEditWorkspace } from '@/lib/permissions'
import { SettingsSection } from './SettingsPage'

const schema = z.object({
  name: z.string().trim().min(1, 'Give your workspace a name.').max(80, 'Use at most 80 characters.'),
  timezone: z.string().min(1),
  currency: z.string().regex(/^[A-Z]{3}$/),
  distance_unit: z.enum(['km', 'mi']),
})
type Values = z.infer<typeof schema>

export function GeneralTab() {
  const workspace = useCurrentWorkspace()
  const guest = useIsGuest()
  const editable = canEditWorkspace(workspace.role) && !guest
  const update = useUpdateWorkspace(workspace.id)
  const zones = useMemo(() => timeZoneOptions(), [])
  const form = useForm<Values>({
    resolver: zodResolver(schema),
    values: {
      name: workspace.name,
      timezone: workspace.timezone,
      currency: workspace.currency,
      distance_unit: workspace.distance_unit === 'mi' ? 'mi' : 'km',
    },
  })

  const onSubmit = form.handleSubmit(async (values) => {
    try {
      await update.mutateAsync(values)
      toast.success('Workspace updated.')
    } catch {
      // Shown below.
    }
  })

  return (
    <div className="grid gap-6">
      <SettingsSection
        title="General"
        description={editable ? undefined : 'Only owners and admins can change these settings.'}
      >
        {update.isError && <FormAlert>{errorMessage(update.error)}</FormAlert>}
        <form onSubmit={onSubmit} noValidate className="grid gap-5">
          <fieldset disabled={!editable} className="grid gap-5 disabled:opacity-90">
            <FormField
              label="Workspace name"
              error={form.formState.errors.name?.message}
              {...form.register('name')}
            />
            <div className="grid gap-5 sm:grid-cols-2">
              <NativeSelect label="Time zone" {...form.register('timezone')}>
                {zones.map((z) => (
                  <option key={z} value={z}>
                    {z.replaceAll('_', ' ')}
                  </option>
                ))}
              </NativeSelect>
              <NativeSelect label="Currency" {...form.register('currency')}>
                {currencyOptions.map((c) => (
                  <option key={c.code} value={c.code}>
                    {c.label}
                  </option>
                ))}
              </NativeSelect>
            </div>
            <NativeSelect label="Distance unit" className="sm:max-w-xs" {...form.register('distance_unit')}>
              <option value="km">Kilometers</option>
              <option value="mi">Miles</option>
            </NativeSelect>
          </fieldset>
          {editable && (
            <div>
              <Button type="submit" disabled={update.isPending || !form.formState.isDirty}>
                {update.isPending ? 'Saving…' : 'Save changes'}
              </Button>
            </div>
          )}
        </form>
      </SettingsSection>
      {canDeleteWorkspace(workspace.role) && !guest && <DangerZone />}
    </div>
  )
}

function DangerZone() {
  const workspace = useCurrentWorkspace()
  const remove = useDeleteWorkspace(workspace.id)
  const navigate = useNavigate()
  const [typed, setTyped] = useState('')
  const matches = typed.trim() === workspace.name

  const onDelete = async () => {
    try {
      await remove.mutateAsync()
      toast.success(`${workspace.name} was deleted.`)
      navigate('/', { replace: true })
    } catch {
      // Shown in the dialog.
    }
  }

  return (
    <section className="border-destructive/40 bg-card rounded-2xl border p-6">
      <h2 className="text-lg font-bold tracking-tight">Delete workspace</h2>
      <p className="text-muted-foreground mt-1 text-sm">
        Removes {workspace.name} for every member. Its data is kept for 30 days, then purged.
      </p>
      <Dialog onOpenChange={() => setTyped('')}>
        <DialogTrigger asChild>
          <Button variant="destructive" className="mt-5">
            Delete workspace
          </Button>
        </DialogTrigger>
        <DialogContent>
          <DialogHeader>
            <DialogTitle>Delete {workspace.name}?</DialogTitle>
            <DialogDescription>
              Every member loses access right away. Type the workspace name to confirm.
            </DialogDescription>
          </DialogHeader>
          {remove.isError && <FormAlert>{errorMessage(remove.error)}</FormAlert>}
          <FormField
            label="Workspace name"
            autoComplete="off"
            value={typed}
            onChange={(e) => setTyped(e.target.value)}
          />
          <DialogFooter>
            <Button variant="destructive" disabled={!matches || remove.isPending} onClick={onDelete}>
              {remove.isPending ? 'Deleting…' : 'Delete workspace'}
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </section>
  )
}
