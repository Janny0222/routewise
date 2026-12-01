import { zodResolver } from '@hookform/resolvers/zod'
import { Controller, useForm } from 'react-hook-form'
import { toast } from 'sonner'
import { z } from 'zod'
import { FormField } from '@/components/FormField'
import { Button } from '@/components/ui/button'
import { Label } from '@/components/ui/label'
import { Skeleton } from '@/components/ui/skeleton'
import { Switch } from '@/components/ui/switch'
import { FormAlert } from '@/features/auth/FormAlert'
import { useCurrentWorkspace } from '@/features/workspaces/context'
import { useUpdateSettings, useWorkspaceSettings } from '@/features/workspaces/queries'
import { errorMessage } from '@/lib/api/errors'
import { canEditWorkspace } from '@/lib/permissions'
import { SettingsSection } from './SettingsPage'

const money = z
  .string()
  .trim()
  .regex(/^\d{1,8}(\.\d{1,2})?$/, 'Use a number with up to 2 decimals, like 62.50.')

const schema = z.object({
  fuel_price_per_l: money,
  driver_hourly_cost: money,
  maint_cost_per_km: money,
  solver_time_limit_s: z
    .number({ error: 'Use 1 to 60 seconds.' })
    .int('Use whole seconds.')
    .min(1, 'Use 1 to 60 seconds.')
    .max(60, 'Use 1 to 60 seconds.'),
  allow_drops_default: z.boolean(),
})
type Values = z.infer<typeof schema>

export function CostsTab() {
  const workspace = useCurrentWorkspace()
  const settings = useWorkspaceSettings(workspace.id)

  if (settings.isPending) return <Skeleton className="h-96 rounded-2xl" />
  if (settings.isError) return <FormAlert>{errorMessage(settings.error)}</FormAlert>
  return <CostsForm initial={settings.data} />
}

function CostsForm({ initial }: { initial: Values }) {
  const workspace = useCurrentWorkspace()
  const editable = canEditWorkspace(workspace.role)
  const update = useUpdateSettings(workspace.id)
  const form = useForm<Values>({ resolver: zodResolver(schema), defaultValues: initial })
  const { errors } = form.formState
  const cur = workspace.currency

  const onSubmit = form.handleSubmit(async (values) => {
    try {
      const saved = await update.mutateAsync(values)
      form.reset(saved)
      toast.success('Cost settings saved.')
    } catch {
      // Shown below.
    }
  })

  return (
    <SettingsSection
      title="Cost estimates"
      description="Used to estimate fuel and operating cost per route. These are estimates, not recorded expenses."
    >
      {update.isError && <FormAlert>{errorMessage(update.error)}</FormAlert>}
      <form onSubmit={onSubmit} noValidate className="grid gap-5">
        <fieldset disabled={!editable} className="grid gap-5 sm:grid-cols-2">
          <FormField
            label="Fuel price per liter"
            inputMode="decimal"
            hint={`${cur} per liter. Update it when pump prices change.`}
            error={errors.fuel_price_per_l?.message}
            className="tabular"
            {...form.register('fuel_price_per_l')}
          />
          <FormField
            label="Driver cost per hour"
            inputMode="decimal"
            hint={`${cur} per hour of route time.`}
            error={errors.driver_hourly_cost?.message}
            {...form.register('driver_hourly_cost')}
          />
          <FormField
            label="Maintenance per kilometer"
            inputMode="decimal"
            hint={`${cur} per km. Leave at 0 to ignore.`}
            error={errors.maint_cost_per_km?.message}
            {...form.register('maint_cost_per_km')}
          />
          <FormField
            label="Solver time limit"
            type="number"
            min={1}
            max={60}
            hint="Seconds the optimizer may search for a better plan (1–60)."
            error={errors.solver_time_limit_s?.message}
            {...form.register('solver_time_limit_s', { valueAsNumber: true })}
          />
          <div className="flex items-start justify-between gap-4 rounded-lg border p-4 sm:col-span-2">
            <div>
              <Label htmlFor="allow-drops">Allow unassigned deliveries by default</Label>
              <p className="text-muted-foreground mt-1 text-sm">
                When vehicles can't fit every delivery, plan the rest and list what was left out
                with the reason.
              </p>
            </div>
            <Controller
              control={form.control}
              name="allow_drops_default"
              render={({ field }) => (
                <Switch id="allow-drops" checked={field.value} onCheckedChange={field.onChange} />
              )}
            />
          </div>
        </fieldset>
        {editable && (
          <div>
            <Button type="submit" disabled={update.isPending}>
              {update.isPending ? 'Saving…' : 'Save changes'}
            </Button>
          </div>
        )}
      </form>
    </SettingsSection>
  )
}
