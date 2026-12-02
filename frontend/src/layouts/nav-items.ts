import { BarChart3, LayoutGrid, Navigation, Package, Route, Truck, type LucideIcon } from 'lucide-react'
import type { Role } from '@/lib/api/types'

export type NavItem = { label: string; short: string; segment: string; icon: LucideIcon }

/** Main navigation (spec §G). `segment` is the path under /w/:workspaceId/. */
export const navItems: NavItem[] = [
  { label: 'Overview', short: 'Overview', segment: 'overview', icon: LayoutGrid },
  { label: 'Route Planner', short: 'Planner', segment: 'planner', icon: Route },
  { label: 'Deliveries', short: 'Deliveries', segment: 'deliveries', icon: Package },
  { label: 'Fleet', short: 'Fleet', segment: 'fleet', icon: Truck },
  { label: 'Reports', short: 'Reports', segment: 'reports', icon: BarChart3 },
]

/** Drivers see only their own route (spec §C: no other deliveries or addresses). */
const driverItems: NavItem[] = [{ label: 'My route', short: 'My route', segment: 'my-route', icon: Navigation }]

export function navItemsFor(role: Role): NavItem[] {
  return role === 'driver' ? driverItems : navItems
}

/** Where a member lands in a workspace. */
export function homeSegment(role: Role): string {
  return role === 'driver' ? 'my-route' : 'overview'
}

/** A page in a workspace; with no segment, the workspace's index, which sends each
 * member to their own home (drivers: My route, staff: Overview). */
export const workspacePath = (workspaceId: string, segment = '') =>
  segment ? `/w/${workspaceId}/${segment}` : `/w/${workspaceId}`
