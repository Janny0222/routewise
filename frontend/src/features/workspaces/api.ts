import { api } from '@/lib/api/client'
import type {
  Workspace,
  WorkspaceCreate,
  WorkspaceSettings,
  WorkspaceSettingsUpdate,
  WorkspaceUpdate,
} from '@/lib/api/types'

export async function getWorkspace(id: string): Promise<Workspace> {
  const { data } = await api.get<Workspace>(`/workspaces/${id}`)
  return data
}

export async function createWorkspace(input: WorkspaceCreate): Promise<Workspace> {
  const { data } = await api.post<Workspace>('/workspaces', input)
  return data
}

export async function updateWorkspace(id: string, input: WorkspaceUpdate): Promise<Workspace> {
  const { data } = await api.patch<Workspace>(`/workspaces/${id}`, input)
  return data
}

export async function deleteWorkspace(id: string): Promise<void> {
  await api.delete(`/workspaces/${id}`)
}

export async function getSettings(id: string): Promise<WorkspaceSettings> {
  const { data } = await api.get<WorkspaceSettings>(`/workspaces/${id}/settings`)
  return data
}

export async function updateSettings(
  id: string,
  input: WorkspaceSettingsUpdate,
): Promise<WorkspaceSettings> {
  const { data } = await api.patch<WorkspaceSettings>(`/workspaces/${id}/settings`, input)
  return data
}
