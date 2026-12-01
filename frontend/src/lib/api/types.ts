/**
 * Friendly names for the API types generated from the backend's OpenAPI schema
 * (`npm run gen:api` regenerates schema.d.ts — never edit that file by hand).
 */
import type { components } from './schema'

type Schemas = components['schemas']

export type Role = Schemas['Role']
export type User = Schemas['UserOut']
export type Me = Schemas['MeOut']
export type Membership = Schemas['MembershipOut']
export type Workspace = Schemas['WorkspaceOut']
export type WorkspacePage = Schemas['Page_WorkspaceOut_']
export type WorkspaceCreate = Schemas['WorkspaceCreate']
export type WorkspaceUpdate = Schemas['WorkspaceUpdate']
export type WorkspaceSettings = Schemas['WorkspaceSettingsOut']
export type WorkspaceSettingsUpdate = Schemas['WorkspaceSettingsUpdate']
export type Member = Schemas['MemberOut']
export type Invitation = Schemas['InvitationOut']
export type InvitationCreate = Schemas['InvitationCreate']
export type InvitationCreated = Schemas['InvitationCreated']
export type LoginInput = Schemas['LoginIn']
export type RegisterInput = Schemas['RegisterIn']
export type ResetPasswordInput = Schemas['ResetPasswordIn']
