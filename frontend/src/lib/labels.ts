import type {
  DeliveryStatus,
  DriverStatus,
  FuelType,
  LocationStatus,
  Priority,
  VehicleStatus,
  VehicleType,
} from '@/lib/api/types'

export const vehicleTypeLabels: Record<VehicleType, string> = {
  motorcycle: 'Motorcycle',
  van: 'Van',
  truck: 'Truck',
  custom: 'Other',
}

export const vehicleStatusLabels: Record<VehicleStatus, string> = {
  available: 'Available',
  assigned: 'Assigned',
  unavailable: 'Unavailable',
  maintenance: 'In maintenance',
}

export const fuelLabels: Record<FuelType, string> = {
  gasoline: 'Gasoline',
  diesel: 'Diesel',
  electric: 'Electric',
  other: 'Other',
}

export const driverStatusLabels: Record<DriverStatus, string> = {
  available: 'Available',
  unavailable: 'Unavailable',
}

export const deliveryStatusLabels: Record<DeliveryStatus, string> = {
  pending: 'Pending',
  planned: 'Planned',
  assigned: 'Assigned',
  in_transit: 'In transit',
  delivered: 'Delivered',
  failed: 'Failed',
  cancelled: 'Cancelled',
}

export const priorityLabels: Record<Priority, string> = {
  low: 'Low',
  normal: 'Normal',
  high: 'High',
  urgent: 'Urgent',
}

export const locationStatusLabels: Record<LocationStatus, string> = {
  pending: 'Not located',
  verified: 'Located',
  needs_review: 'Needs review',
  failed: 'Not found',
}

export const precisionLabels = {
  address: 'Exact address',
  street: 'Street',
  area: 'Neighborhood',
  city: 'City only',
} as const

const number = new Intl.NumberFormat('en-PH', { maximumFractionDigits: 2 })

/** API decimals arrive as strings ("600.00"); show them without trailing zeros. */
export function formatNumber(value: string | number | null | undefined): string {
  if (value === null || value === undefined || value === '') return '—'
  return number.format(Number(value))
}
