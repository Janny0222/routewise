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
  WINDOW_NOT_ON_PLAN_DATE: 'Its delivery window is on another day.',
  WINDOW_UNREACHABLE: 'Can’t reach it within its delivery window.',
  DROPPED_TIME_WINDOW: 'Its delivery window couldn’t fit with the others.',
}

export const objectiveLabels: Record<string, string> = {
  distance: 'Shortest distance',
  time: 'Fastest time',
  vehicles: 'Fewest vehicles',
  balance: 'Balanced workload',
  cost: 'Lowest cost',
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

/** A signed change: "−3.0 km", "+1.0 km", or "0 m" (true minus sign, never spun). */
export function formatDelta(delta: number, format: (abs: number) => string): string {
  if (delta === 0) return format(0)
  return `${delta < 0 ? '−' : '+'}${format(Math.abs(delta))}`
}

/** Today's date (YYYY-MM-DD) in a workspace's time zone. */
export function todayIn(timeZone: string): string {
  return new Intl.DateTimeFormat('en-CA', { timeZone, year: 'numeric', month: '2-digit', day: '2-digit' }).format(new Date())
}

/** "2026-12-02" → "Wed, Dec 2" (a calendar date: no time zone shift). */
export function formatPlanDate(isoDate: string): string {
  const [y, m, d] = isoDate.split('-').map(Number)
  return new Intl.DateTimeFormat('en-US', { weekday: 'short', month: 'short', day: 'numeric', timeZone: 'UTC' }).format(
    new Date(Date.UTC(y, m - 1, d)),
  )
}

/** A clock time in the workspace's zone ("09:12"): planned times and tap times. */
export function formatClock(iso: string, timeZone: string): string {
  return formatTapTime(iso, timeZone)
}

/** When a stop was tapped, as a clock time in the workspace's zone ("10:42"). */
export function formatTapTime(iso: string, timeZone: string): string {
  return new Intl.DateTimeFormat('en-GB', { hour: '2-digit', minute: '2-digit', timeZone }).format(new Date(iso))
}

export const stopStatusLabels: Record<string, string> = {
  pending: 'Pending',
  delivered: 'Delivered',
  failed: 'Failed',
}

export const routeStatusLabels: Record<string, string> = {
  not_started: 'Not started',
  in_progress: 'On the road',
  completed: 'Done',
}

export const failureReasonLabels: Record<string, string> = {
  customer_absent: 'Customer not available',
  address_issue: 'Address problem',
  refused: 'Refused',
  damaged: 'Damaged',
  other: 'Other',
}

export const DISPATCHED_PLAN_STATUSES = ['published', 'in_progress', 'completed'] as const

export function planBanner(status: string, planDate: string | null): string | null {
  if (status === 'published') return planDate ? `Published for ${formatPlanDate(planDate)}` : 'Published'
  if (status === 'in_progress') return 'In progress'
  if (status === 'completed') return 'Completed'
  return null
}
