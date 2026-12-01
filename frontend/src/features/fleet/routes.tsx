import { Navigate, type RouteObject } from 'react-router'
import { DepotsTab } from './DepotsTab'
import { DriversTab } from './DriversTab'
import { FleetPage } from './FleetPage'
import { VehiclesTab } from './VehiclesTab'

/** `/w/:workspaceId/fleet/*` (used directly by tests; the app router lazy-loads the page). */
export const fleetRoutes: RouteObject = {
  path: 'fleet',
  element: <FleetPage />,
  children: [
    { index: true, element: <Navigate to="vehicles" replace /> },
    { path: 'vehicles', element: <VehiclesTab /> },
    { path: 'drivers', element: <DriversTab /> },
    { path: 'depots', element: <DepotsTab /> },
  ],
}
