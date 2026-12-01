import { api } from '@/lib/api/client'
import type {
  Driver,
  DriverInput,
  DriverUpdate,
  Vehicle,
  VehicleInput,
  VehicleUpdate,
  Warehouse,
  WarehouseInput,
  WarehouseUpdate,
} from '@/lib/api/types'

const base = (ws: string) => `/workspaces/${ws}`

async function list<T>(ws: string, kind: string): Promise<T[]> {
  const { data } = await api.get<T[]>(`${base(ws)}/${kind}`)
  return data
}

async function create<T, I>(ws: string, kind: string, input: I): Promise<T> {
  const { data } = await api.post<T>(`${base(ws)}/${kind}`, input)
  return data
}

async function update<T, I>(ws: string, kind: string, id: string, input: I): Promise<T> {
  const { data } = await api.patch<T>(`${base(ws)}/${kind}/${id}`, input)
  return data
}

async function remove(ws: string, kind: string, id: string): Promise<void> {
  await api.delete(`${base(ws)}/${kind}/${id}`)
}

export const vehiclesApi = {
  list: (ws: string) => list<Vehicle>(ws, 'vehicles'),
  create: (ws: string, input: VehicleInput) => create<Vehicle, VehicleInput>(ws, 'vehicles', input),
  update: (ws: string, id: string, input: VehicleUpdate) =>
    update<Vehicle, VehicleUpdate>(ws, 'vehicles', id, input),
  remove: (ws: string, id: string) => remove(ws, 'vehicles', id),
}

export const driversApi = {
  list: (ws: string) => list<Driver>(ws, 'drivers'),
  create: (ws: string, input: DriverInput) => create<Driver, DriverInput>(ws, 'drivers', input),
  update: (ws: string, id: string, input: DriverUpdate) =>
    update<Driver, DriverUpdate>(ws, 'drivers', id, input),
  remove: (ws: string, id: string) => remove(ws, 'drivers', id),
}

export const warehousesApi = {
  list: (ws: string) => list<Warehouse>(ws, 'warehouses'),
  create: (ws: string, input: WarehouseInput) =>
    create<Warehouse, WarehouseInput>(ws, 'warehouses', input),
  update: (ws: string, id: string, input: WarehouseUpdate) =>
    update<Warehouse, WarehouseUpdate>(ws, 'warehouses', id, input),
  remove: (ws: string, id: string) => remove(ws, 'warehouses', id),
  setDefault: async (ws: string, id: string): Promise<Warehouse> => {
    const { data } = await api.post<Warehouse>(`${base(ws)}/warehouses/${id}/set-default`)
    return data
  },
}
