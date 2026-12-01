import { useState } from 'react'
import { toast } from 'sonner'
import { LocationPicker, type PickedLocation } from '@/components/map/LocationPicker'
import { Button } from '@/components/ui/button'
import {
  Sheet,
  SheetContent,
  SheetDescription,
  SheetFooter,
  SheetHeader,
  SheetTitle,
} from '@/components/ui/sheet'
import { FormAlert } from '@/features/auth/FormAlert'
import { useCurrentWorkspace } from '@/features/workspaces/context'
import { errorMessage } from '@/lib/api/errors'
import type { Delivery } from '@/lib/api/types'
import { deliveriesApi, useDeliveryMutation } from './api'

/** A person confirms where a delivery goes: pick a search result or pin the map. */
export function LocationSheet({ delivery, onClose }: { delivery: Delivery | null; onClose: () => void }) {
  const workspace = useCurrentWorkspace()
  const [picked, setPicked] = useState<PickedLocation | null>(
    delivery && delivery.lat !== null && delivery.lng !== null
      ? { lat: delivery.lat, lng: delivery.lng, label: delivery.geocode_label, source: delivery.geocode_source ?? 'manual' }
      : null,
  )
  const save = useDeliveryMutation(workspace.id, (p: PickedLocation) =>
    deliveriesApi.setLocation(workspace.id, (delivery as Delivery).id, {
      lat: p.lat,
      lng: p.lng,
      label: p.label,
      source: p.source,
    }),
  )

  return (
    <Sheet open={delivery !== null} onOpenChange={(open) => !open && onClose()}>
      <SheetContent className="w-full overflow-y-auto sm:max-w-lg">
        {delivery && (
          <>
            <SheetHeader>
              <SheetTitle>Location for {delivery.reference}</SheetTitle>
              <SheetDescription>
                {delivery.customer_name}, {delivery.address}
              </SheetDescription>
            </SheetHeader>
            <div className="grid gap-4 px-4">
              {save.isError && <FormAlert>{errorMessage(save.error)}</FormAlert>}
              <LocationPicker
                workspaceId={workspace.id}
                value={picked}
                onChange={setPicked}
                initialQuery={delivery.address}
              />
            </div>
            <SheetFooter>
              <Button
                disabled={!picked || save.isPending}
                onClick={() =>
                  picked &&
                  save.mutate(picked, {
                    onSuccess: () => {
                      toast.success(`${delivery.reference} is located.`)
                      onClose()
                    },
                  })
                }
              >
                {save.isPending ? 'Saving…' : 'Use this location'}
              </Button>
            </SheetFooter>
          </>
        )}
      </SheetContent>
    </Sheet>
  )
}
