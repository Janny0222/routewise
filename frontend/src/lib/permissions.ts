/**
 * UI mirror of backend/app/permissions.py. It only decides what to *show*; the API
 * enforces every rule, so a mismatch can hide a button but never grant access.
 */
import type { Role } from '@/lib/api/types'

export const roleLabels: Record<Role, string> = {
  owner: 'Owner',
  admin: 'Admin',
  dispatcher: 'Dispatcher',
  driver: 'Driver',
  viewer: 'Viewer',
}

export const roleDescriptions: Record<Role, string> = {
  owner: 'Everything, including deleting the workspace.',
  admin: 'Manage members, settings and all logistics data.',
  dispatcher: 'Manage depots, fleet and deliveries; plan and publish routes.',
  driver: 'See and update only their own assigned routes.',
  viewer: 'Read-only access to data and reports.',
}

export const canManageMembers = (role: Role) => role === 'owner' || role === 'admin'
export const canEditWorkspace = (role: Role) => role === 'owner' || role === 'admin'
export const canDeleteWorkspace = (role: Role) => role === 'owner'

/** Roles `actor` may grant or take away (never `owner`; admins can't touch admins). */
export function assignableRoles(actor: Role): Role[] {
  if (actor === 'owner') return ['admin', 'dispatcher', 'driver', 'viewer']
  if (actor === 'admin') return ['dispatcher', 'driver', 'viewer']
  return []
}

/** Create and edit depots, fleet and deliveries (owner, admin, dispatcher). */
export const canWriteResources = (role: Role) =>
  role === 'owner' || role === 'admin' || role === 'dispatcher'

/** Reports: everyone but drivers (backend `reports.read`). */
export const canReadReports = (role: Role) => role !== 'driver'

/** Provider API usage: owner, admin, dispatcher (backend `usage.read`). */
export const canReadUsage = (role: Role) => role === 'owner' || role === 'admin' || role === 'dispatcher'
