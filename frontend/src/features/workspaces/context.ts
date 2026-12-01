import { createContext, useContext } from 'react'
import type { Workspace } from '@/lib/api/types'

export const CurrentWorkspaceContext = createContext<Workspace | null>(null)

/** The workspace for the current `/w/:workspaceId` route. Only valid inside WorkspaceLayout. */
export function useCurrentWorkspace(): Workspace {
  const workspace = useContext(CurrentWorkspaceContext)
  if (!workspace) throw new Error('useCurrentWorkspace must be used inside WorkspaceLayout')
  return workspace
}
