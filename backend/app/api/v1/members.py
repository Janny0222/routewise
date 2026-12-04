from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Response, status

from app.api.deps import DbDep, MailerDep, NoGuest, SettingsDep, WorkspaceCtx, require
from app.models import User, WorkspaceMember
from app.permissions import Permission
from app.schemas.workspace import (
    InvitationCreate,
    InvitationCreated,
    InvitationOut,
    MemberOut,
    MemberRoleUpdate,
)
from app.services import members as member_service
from app.services.context import WorkspaceContext

router = APIRouter(prefix="/workspaces/{workspace_id}", tags=["members"])

ReadCtx = Annotated[WorkspaceContext, Depends(require(Permission.RESOURCES_READ))]
ManageCtx = Annotated[WorkspaceContext, Depends(require(Permission.MEMBERS_MANAGE))]


def _member_out(member: WorkspaceMember, user: User) -> MemberOut:
    return MemberOut(
        user_id=user.id,
        email=user.email,
        full_name=user.full_name,
        role=member.role,
        joined_at=member.joined_at,
    )


@router.get("/members", response_model=list[MemberOut])
async def list_members(ctx: ReadCtx, db: DbDep) -> list[MemberOut]:
    rows = await member_service.list_members(db, ctx.workspace.id)
    return [_member_out(m, u) for m, u in rows]


@router.patch("/members/{user_id}", response_model=MemberOut, dependencies=[NoGuest])
async def change_member_role(
    user_id: UUID, data: MemberRoleUpdate, ctx: ManageCtx, db: DbDep
) -> MemberOut:
    member, user = await member_service.change_role(db, ctx, user_id, data.role)
    return _member_out(member, user)


@router.delete("/members/{user_id}", status_code=status.HTTP_204_NO_CONTENT, dependencies=[NoGuest])
async def remove_member(user_id: UUID, ctx: WorkspaceCtx, db: DbDep) -> Response:
    # Plain membership guard here: any member may remove *themselves* (leave);
    # removing others is checked against MEMBERS_MANAGE inside the service.
    await member_service.remove_member(db, ctx, user_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post(
    "/invitations",
    status_code=status.HTTP_201_CREATED,
    response_model=InvitationCreated,
    dependencies=[NoGuest],
)
async def create_invitation(
    data: InvitationCreate,
    ctx: ManageCtx,
    db: DbDep,
    settings: SettingsDep,
    mailer: MailerDep,
) -> InvitationCreated:
    invitation, link = await member_service.create_invitation(db, ctx, data, settings, mailer)
    return InvitationCreated(
        **InvitationOut.model_validate(invitation).model_dump(), accept_url=link
    )


@router.get("/invitations", response_model=list[InvitationOut])
async def list_invitations(ctx: ManageCtx, db: DbDep) -> list[InvitationOut]:
    rows = await member_service.list_pending_invitations(db, ctx.workspace.id)
    return [InvitationOut.model_validate(i) for i in rows]


@router.delete(
    "/invitations/{invitation_id}", status_code=status.HTTP_204_NO_CONTENT, dependencies=[NoGuest]
)
async def revoke_invitation(invitation_id: UUID, ctx: ManageCtx, db: DbDep) -> Response:
    await member_service.revoke_invitation(db, ctx, invitation_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
