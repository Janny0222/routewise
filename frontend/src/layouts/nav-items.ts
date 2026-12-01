import { BarChart3, LayoutGrid, Package, Route, Truck, type LucideIcon } from 'lucide-react'

export type NavItem = { label: string; short: string; segment: string; icon: LucideIcon }

/** Main navigation (spec §G). `segment` is the path under /w/:workspaceId/. */
export const navItems: NavItem[] = [
  { label: 'Overview', short: 'Overview', segment: 'overview', icon: LayoutGrid },
  { label: 'Route Planner', short: 'Planner', segment: 'planner', icon: Route },
  { label: 'Deliveries', short: 'Deliveries', segment: 'deliveries', icon: Package },
  { label: 'Fleet', short: 'Fleet', segment: 'fleet', icon: Truck },
  { label: 'Reports', short: 'Reports', segment: 'reports', icon: BarChart3 },
]

export const workspacePath = (workspaceId: string, segment = 'overview') =>
  `/w/${workspaceId}/${segment}`
