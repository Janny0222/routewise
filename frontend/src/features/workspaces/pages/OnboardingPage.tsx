import { zodResolver } from '@hookform/resolvers/zod'
import { useMemo } from 'react'
import { useForm } from 'react-hook-form'
import { useNavigate } from 'react-router'
import { z } from 'zod'
import { FormField } from '@/components/FormField'
import { NativeSelect } from '@/components/NativeSelect'
import { Button } from '@/components/ui/button'
import { AuthLayout } from '@/features/auth/AuthLayout'
import { FormAlert } from '@/features/auth/FormAlert'
import { useMe } from '@/features/auth/queries'
import { errorMessage } from '@/lib/api/errors'
import { useCreateWorkspace } from '../queries'
import { currencyOptions, timeZoneOptions } from '../timezones'

const schema = z.object({
  name: z.string().trim().min(1, 'Give your workspace a name.').max(80, 'Use at most 80 characters.'),
  timezone: z.string().min(1),
  currency: z.string().regex(/^[A-Z]{3}$/),
})
type Values = z.infer<typeof schema>

export function OnboardingPage() {
  const navigate = useNavigate()
  const me = useMe()
  const create = useCreateWorkspace()
  const zones = useMemo(() => timeZoneOptions(), [])
  const form = useForm<Values>({
    resolver: zodResolver(schema),
    defaultValues: { name: '', timezone: 'Asia/Manila', currency: 'PHP' },
  })
  const firstName = me.data?.user.full_name.split(' ')[0]
  const isFirst = (me.data?.memberships.length ?? 0) === 0

  const onSubmit = form.handleSubmit(async (values) => {
    try {
      const workspace = await create.mutateAsync(values)
      navigate(`/w/${workspace.id}/overview`, { replace: true })
    } catch {
      // Shown below.
    }
  })

  return (
    <AuthLayout
      title={isFirst ? `Welcome${firstName ? `, ${firstName}` : ''}` : 'Create a workspace'}
      description="A workspace holds one company's depots, vehicles, drivers and deliveries. You can invite your team next."
    >
      {create.isError && <FormAlert>{errorMessage(create.error)}</FormAlert>}
      <form onSubmit={onSubmit} noValidate className="grid gap-5">
        <FormField
          label="Workspace name"
          placeholder="e.g. MetroSwift Logistics"
          error={form.formState.errors.name?.message}
          {...form.register('name')}
        />
        <NativeSelect
          label="Time zone"
          hint="Delivery windows and arrival times use this zone."
          {...form.register('timezone')}
        >
          {zones.map((z) => (
            <option key={z} value={z}>
              {z.replaceAll('_', ' ')}
            </option>
          ))}
        </NativeSelect>
        <NativeSelect label="Currency" hint="Used for fuel and operating cost estimates." {...form.register('currency')}>
          {currencyOptions.map((c) => (
            <option key={c.code} value={c.code}>
              {c.label}
            </option>
          ))}
        </NativeSelect>
        <Button type="submit" size="lg" disabled={create.isPending} className="mt-1 h-10">
          {create.isPending ? 'Creating…' : 'Create workspace'}
        </Button>
      </form>
    </AuthLayout>
  )
}
