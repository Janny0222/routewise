import { Navigate } from 'react-router'
import { useMe } from '@/features/auth/queries'
import { homeSegment } from '@/layouts/nav-items'
import { useUiStore } from '@/stores/ui'

/** `/`: open the last-used workspace if still a member, else the first, else onboarding. */
export function WorkspaceHome() {
  const me = useMe()
  const lastWorkspaceId = useUiStore((s) => s.lastWorkspaceId)

  if (!me.data) return null
  const memberships = me.data.memberships
  if (memberships.length === 0) return <Navigate to="/onboarding" replace />

  const target =
    memberships.find((m) => m.workspace_id === lastWorkspaceId) ?? memberships[0]
  return <Navigate to={`/w/${target.workspace_id}/${homeSegment(target.role)}`} replace />
}
