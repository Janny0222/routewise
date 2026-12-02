import { useMutation, useQueryClient } from '@tanstack/react-query'
import { Send } from 'lucide-react'
import { useState } from 'react'
import { NativeSelect } from '@/components/NativeSelect'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { FormAlert } from '@/features/auth/FormAlert'
import { useDrivers, useVehicles } from '@/features/fleet/queries'
import { errorMessage } from '@/lib/api/errors'
import type { PlanRoute } from '@/lib/api/types'
import { todayIn } from '@/lib/labels'
import { dispatchApi, planKeys } from './api'

/** Pick a date and a driver per route, then publish the plan to its drivers. */
export function PublishPanel({
  workspaceId,
  planId,
  routes,
  timeZone,
}: {
  workspaceId: string
  planId: string
  routes: PlanRoute[]
  timeZone: string
}) {
  const queryClient = useQueryClient()
  const drivers = useDrivers(workspaceId)
  const vehicles = useVehicles(workspaceId)
  const available = (drivers.data ?? []).filter((d) => d.status === 'available')
  const [planDate, setPlanDate] = useState(() => todayIn(timeZone))
  const [picked, setPicked] = useState<Record<string, string>>({})
  const defaultDriver = (vehicleId: string) => {
    const id = vehicles.data?.find((v) => v.id === vehicleId)?.driver_id
    return id && available.some((d) => d.id === id) ? id : ''
  }
  const driverFor = (vehicleId: string) => picked[vehicleId] ?? defaultDriver(vehicleId)
  const complete = routes.every((r) => driverFor(r.vehicle_id))

  const publish = useMutation({
    mutationFn: () =>
      dispatchApi.publish(workspaceId, planId, {
        plan_date: planDate,
        assignments: routes.map((r) => ({ vehicle_id: r.vehicle_id, driver_id: driverFor(r.vehicle_id) })),
      }),
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: planKeys.plan(workspaceId, planId) })
      await queryClient.invalidateQueries({ queryKey: planKeys.results(workspaceId, planId) })
    },
  })

  return (
    <section aria-label="Publish to drivers" className="bg-card space-y-3 rounded-lg border p-3">
      <h2 className="text-sm font-bold">Publish to drivers</h2>
      <div className="grid gap-1.5">
        <Label htmlFor="publish-date">Date</Label>
        <Input id="publish-date" type="date" value={planDate} onChange={(e) => setPlanDate(e.target.value)} />
      </div>
      {routes.map((r) => (
        <NativeSelect
          key={r.vehicle_id}
          label={`Driver for ${r.vehicle_name}`}
          value={driverFor(r.vehicle_id)}
          onChange={(e) => setPicked((p) => ({ ...p, [r.vehicle_id]: e.target.value }))}
        >
          <option value="">Choose a driver…</option>
          {available.map((d) => (
            <option key={d.id} value={d.id}>{d.name}</option>
          ))}
        </NativeSelect>
      ))}
      {available.length === 0 && <p className="text-muted-foreground text-xs">No available drivers. Add one in Fleet → Drivers.</p>}
      {publish.isError && <FormAlert>{errorMessage(publish.error)}</FormAlert>}
      <Button className="w-full" disabled={!complete || publish.isPending} onClick={() => publish.mutate()}>
        <Send aria-hidden="true" />
        Publish
      </Button>
    </section>
  )
}
