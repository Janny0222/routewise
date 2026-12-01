import { api } from '@/lib/api/client'
import type {
  Invitation,
  InvitationCreate,
  InvitationCreated,
  Member,
  Role,
  Workspace,
} from '@/lib/api/types'

const base = (workspaceId: string) => `/workspaces/${workspaceId}`

export async function listMembers(workspaceId: string): Promise<Member[]> {
  const { data } = await api.get<Member[]>(`${base(workspaceId)}/members`)
  return data
}

export async function changeRole(workspaceId: string, userId: string, role: Role): Promise<Member> {
  const { data } = await api.patch<Member>(`${base(workspaceId)}/members/${userId}`, { role })
  return data
}

export async function removeMember(workspaceId: string, userId: string): Promise<void> {
  await api.delete(`${base(workspaceId)}/members/${userId}`)
}

export async function listInvitations(workspaceId: string): Promise<Invitation[]> {
  const { data } = await api.get<Invitation[]>(`${base(workspaceId)}/invitations`)
  return data
}

export async function createInvitation(
  workspaceId: string,
  input: InvitationCreate,
): Promise<InvitationCreated> {
  const { data } = await api.post<InvitationCreated>(`${base(workspaceId)}/invitations`, input)
  return data
}

export async function revokeInvitation(workspaceId: string, invitationId: string): Promise<void> {
  await api.delete(`${base(workspaceId)}/invitations/${invitationId}`)
}

export async function acceptInvitation(token: string): Promise<Workspace> {
  const { data } = await api.post<Workspace>(`/invitations/${encodeURIComponent(token)}/accept`)
  return data
}
