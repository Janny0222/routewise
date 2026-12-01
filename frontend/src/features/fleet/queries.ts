import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { driversApi, vehiclesApi, warehousesApi } from './api'

export const fleetKeys = {
  vehicles: (ws: string) => ['workspaces', ws, 'vehicles'] as const,
  drivers: (ws: string) => ['workspaces', ws, 'drivers'] as const,
  warehouses: (ws: string) => ['workspaces', ws, 'warehouses'] as const,
}

export const useVehicles = (ws: string) =>
  useQuery({ queryKey: fleetKeys.vehicles(ws), queryFn: () => vehiclesApi.list(ws) })
export const useDrivers = (ws: string) =>
  useQuery({ queryKey: fleetKeys.drivers(ws), queryFn: () => driversApi.list(ws) })
export const useWarehouses = (ws: string) =>
  useQuery({ queryKey: fleetKeys.warehouses(ws), queryFn: () => warehousesApi.list(ws) })

/** A change to one fleet list. Driver changes also refresh vehicles (they show the driver). */
export function useFleetMutation<TArgs, TResult>(
  ws: string,
  kind: 'vehicles' | 'drivers' | 'warehouses',
  fn: (args: TArgs) => Promise<TResult>,
) {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: fn,
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: ['workspaces', ws, kind] })
      if (kind === 'drivers') {
        await queryClient.invalidateQueries({ queryKey: fleetKeys.vehicles(ws) })
      }
    },
  })
}
