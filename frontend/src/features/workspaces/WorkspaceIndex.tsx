import { Navigate } from 'react-router'
import { homeSegment } from '@/layouts/nav-items'
import { useCurrentWorkspace } from './context'

/** `/w/:workspaceId`: drivers go to their route, everyone else to the overview. */
export function WorkspaceIndex() {
  const workspace = useCurrentWorkspace()
  return <Navigate to={homeSegment(workspace.role)} replace />
}
