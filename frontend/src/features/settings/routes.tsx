import { Navigate, type RouteObject } from 'react-router'
import { CostsTab } from './CostsTab'
import { GeneralTab } from './GeneralTab'
import { MembersTab } from './MembersTab'
import { SettingsPage } from './SettingsPage'
import { UsageTab } from './UsageTab'

/** `/w/:workspaceId/settings/*` — each tab has its own URL so links can point at it. */
export const settingsRoutes: RouteObject = {
  path: 'settings',
  element: <SettingsPage />,
  children: [
    { index: true, element: <Navigate to="general" replace /> },
    { path: 'general', element: <GeneralTab /> },
    { path: 'costs', element: <CostsTab /> },
    { path: 'members', element: <MembersTab /> },
    { path: 'usage', element: <UsageTab /> },
  ],
}
