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

/** 850 → "850 m", 5200 → "5.2 km". */
export function formatDistance(meters: number | null | undefined): string {
  if (meters === null || meters === undefined) return '—'
  if (meters < 1000) return `${Math.round(meters)} m`
  return `${(meters / 1000).toFixed(1)} km`
}

/** 1980 → "33 min", 3900 → "1 h 05 min". */
export function formatDuration(seconds: number | null | undefined): string {
  if (seconds === null || seconds === undefined) return '—'
  const minutes = Math.round(seconds / 60)
  if (minutes < 60) return `${minutes} min`
  return `${Math.floor(minutes / 60)} h ${String(minutes % 60).padStart(2, '0')} min`
}

/** Why a delivery isn't on a route, in plain words (reason codes from the optimizer). */
export const unassignedReasonLabels: Record<string, string> = {
  UNREACHABLE: 'No road reaches this stop. Check its pin.',
  DEMAND_EXCEEDS_ANY_CAPACITY: 'Heavier than any selected vehicle can carry.',
  DROPPED_CAPACITY: 'Not enough vehicle capacity for every delivery.',
  DROPPED_BY_SOLVER: 'Left out to make the other routes possible.',
  DOES_NOT_FIT: 'Didn’t fit in your pick order.',
  NO_LONGER_PLANNABLE: 'Changed or cancelled after you pressed Optimize.',
}

/** Honest progress: the stage the worker is in, never a made-up percentage. */
export function jobStageLabel(status: string, stage: string | null, timeLimitS: number | null): string {
  if (status === 'queued') return 'Waiting for the optimizer…'
  switch (stage) {
    case 'matrix':
      return 'Getting road distances…'
    case 'solving':
      return `Searching for better routes (up to ${timeLimitS ?? 10} s)…`
    case 'geometry':
      return 'Drawing routes on roads…'
    case 'saving':
      return 'Saving results…'
    default:
      return 'Starting…'
  }
}

/** One color per vehicle on the map and in the result cards (teal first: the brand). */
export const VEHICLE_COLORS = ['#0d9488', '#2563eb', '#d97706', '#9333ea', '#db2777'] as const

export function vehicleColor(index: number): string {
  return VEHICLE_COLORS[index % VEHICLE_COLORS.length]
}

/** 45000 centavos → "₱450.00". */
export function formatMoney(centavos: number, currency = 'PHP'): string {
  return new Intl.NumberFormat('en-PH', { style: 'currency', currency }).format(centavos / 100)
}

/** A signed change: "−3.0 km", "+1.0 km", or "No change" (true minus sign, never spun). */
export function formatDelta(delta: number, format: (abs: number) => string): string {
  if (delta === 0) return 'No change'
  return `${delta < 0 ? '−' : '+'}${format(Math.abs(delta))}`
}
