"""Members and invitations.

Role rules (spec §F, approved):
- The owner's membership can't be changed or removed (no ownership transfer in MVP).
- Nobody changes their own role.
- An actor may only grant roles in `assignable_roles(actor)`, and may only modify
  members whose *current* role is also in that set (so admins can't touch admins).
- Any non-owner may leave a workspace by removing themselves.
"""

from datetime import UTC, datetime, timedelta
from uuid import UUID

from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.errors import AppError, conflict, forbidden, not_found
from app.core.security import new_opaque_token, sha256_hex
from app.db.base import new_id
from app.models import User, Workspace, WorkspaceInvitation, WorkspaceMember
from app.permissions import Permission, Role, assignable_roles, has_permission
from app.repositories import activity
from app.schemas.workspace import InvitationCreate
from app.services.context import WorkspaceContext
from app.services.mail import Mail, MailProvider


def _now() -> datetime:
    return datetime.now(UTC)


def _owner_immutable() -> AppError:
    return conflict("OWNER_IMMUTABLE", "The workspace owner's membership can't be changed.")


def _not_assignable() -> AppError:
    return forbidden("ROLE_NOT_ASSIGNABLE", "You can't assign or manage that role.")


async def list_members(db: AsyncSession, workspace_id: UUID) -> list[tuple[WorkspaceMember, User]]:
    rows = await db.execute(
        select(WorkspaceMember, User)
        .join(User, User.id == WorkspaceMember.user_id)
        .where(WorkspaceMember.workspace_id == workspace_id)
        .order_by(WorkspaceMember.joined_at, User.email)
    )
    return [(m, u) for m, u in rows]


async def _get_member(db: AsyncSession, workspace_id: UUID, user_id: UUID) -> WorkspaceMember:
    member = await db.get(WorkspaceMember, (workspace_id, user_id))
    if member is None:
        raise not_found("Member")
    return member


async def change_role(
    db: AsyncSession, ctx: WorkspaceContext, target_user_id: UUID, new_role: Role
) -> tuple[WorkspaceMember, User]:
    target = await _get_member(db, ctx.workspace.id, target_user_id)
    if target.role is Role.OWNER:
        raise _owner_immutable()
    if target_user_id == ctx.user.id:
        raise conflict("CANNOT_MODIFY_SELF", "You can't change your own role.")
    allowed = assignable_roles(ctx.role)
    if new_role not in allowed or target.role not in allowed:
        raise _not_assignable()

    old_role = target.role
    target.role = new_role
    activity.record(
        db,
        workspace_id=ctx.workspace.id,
        actor_user_id=ctx.user.id,
        action="member.role_changed",
        resource_type="member",
        resource_id=target_user_id,
        details={"from": old_role.value, "to": new_role.value},
    )
    await db.commit()
    user = await db.get(User, target_user_id)
    assert user is not None  # noqa: S101 - FK guarantees the user exists
    return target, user


async def remove_member(db: AsyncSession, ctx: WorkspaceContext, target_user_id: UUID) -> None:
    target = await _get_member(db, ctx.workspace.id, target_user_id)
    if target.role is Role.OWNER:
        raise _owner_immutable()
    leaving = target_user_id == ctx.user.id
    if not leaving:
        if not has_permission(ctx.role, Permission.MEMBERS_MANAGE):
            raise forbidden()
        if target.role not in assignable_roles(ctx.role):
            raise _not_assignable()

    await db.delete(target)
    activity.record(
        db,
        workspace_id=ctx.workspace.id,
        actor_user_id=ctx.user.id,
        action="member.left" if leaving else "member.removed",
        resource_type="member",
        resource_id=target_user_id,
    )
    await db.commit()


async def create_invitation(
    db: AsyncSession,
    ctx: WorkspaceContext,
    data: InvitationCreate,
    settings: Settings,
    mailer: MailProvider,
) -> tuple[WorkspaceInvitation, str]:
    if data.role not in assignable_roles(ctx.role):
        raise _not_assignable()

    existing_member = await db.scalar(
        select(WorkspaceMember.user_id)
        .join(User, User.id == WorkspaceMember.user_id)
        .where(WorkspaceMember.workspace_id == ctx.workspace.id, User.email == data.email)
    )
    if existing_member is not None:
        raise conflict("ALREADY_MEMBER", "That person is already a member of this workspace.")

    # An expired invitation still occupies the "one pending invite per email" slot;
    # retire it so the admin can invite again.
    await db.execute(
        update(WorkspaceInvitation)
        .where(
            WorkspaceInvitation.workspace_id == ctx.workspace.id,
            WorkspaceInvitation.email == data.email,
            WorkspaceInvitation.accepted_at.is_(None),
            WorkspaceInvitation.revoked_at.is_(None),
            WorkspaceInvitation.expires_at <= _now(),
        )
        .values(revoked_at=_now())
    )

    raw = new_opaque_token()
    invitation = WorkspaceInvitation(
        id=new_id(),
        workspace_id=ctx.workspace.id,
        email=data.email,
        role=data.role,
        token_hash=sha256_hex(raw),
        invited_by=ctx.user.id,
        expires_at=_now() + timedelta(days=settings.invitation_ttl_days),
    )
    db.add(invitation)
    try:
        await db.flush()
    except IntegrityError as exc:  # partial unique index: one pending invite per email
        await db.rollback()
        raise conflict(
            "INVITATION_PENDING", "There's already a pending invitation for that email."
        ) from exc

    activity.record(
        db,
        workspace_id=ctx.workspace.id,
        actor_user_id=ctx.user.id,
        action="invitation.created",
        resource_type="invitation",
        resource_id=invitation.id,
        details={"role": data.role.value},
    )
    await db.commit()

    link = f"{settings.frontend_url.rstrip('/')}/invitations/{raw}"
    await mailer.send(
        Mail(
            to=data.email,
            subject=f"You're invited to {ctx.workspace.name} on RouteWise",
            body=(
                f"{ctx.user.full_name} invited you to join {ctx.workspace.name} as "
                f"{data.role.value}.\n\nAccept the invitation (expires in "
                f"{settings.invitation_ttl_days} days):\n\n{link}\n"
            ),
        )
    )
    return invitation, link


async def list_pending_invitations(
    db: AsyncSession, workspace_id: UUID
) -> list[WorkspaceInvitation]:
    rows = await db.scalars(
        select(WorkspaceInvitation)
        .where(
            WorkspaceInvitation.workspace_id == workspace_id,
            WorkspaceInvitation.accepted_at.is_(None),
            WorkspaceInvitation.revoked_at.is_(None),
            WorkspaceInvitation.expires_at > _now(),
        )
        .order_by(WorkspaceInvitation.created_at)
    )
    return list(rows)


async def revoke_invitation(db: AsyncSession, ctx: WorkspaceContext, invitation_id: UUID) -> None:
    invitation = await db.scalar(
        select(WorkspaceInvitation).where(
            WorkspaceInvitation.id == invitation_id,
            WorkspaceInvitation.workspace_id == ctx.workspace.id,  # tenant scope
            WorkspaceInvitation.accepted_at.is_(None),
            WorkspaceInvitation.revoked_at.is_(None),
        )
    )
    if invitation is None:
        raise not_found("Invitation")
    invitation.revoked_at = _now()
    activity.record(
        db,
        workspace_id=ctx.workspace.id,
        actor_user_id=ctx.user.id,
        action="invitation.revoked",
        resource_type="invitation",
        resource_id=invitation.id,
    )
    await db.commit()


async def accept_invitation(db: AsyncSession, user: User, raw_token: str) -> tuple[Workspace, Role]:
    invalid = AppError(
        400, "INVITATION_INVALID", "This invitation is invalid, expired or already used."
    )
    invitation = await db.scalar(
        select(WorkspaceInvitation)
        .where(WorkspaceInvitation.token_hash == sha256_hex(raw_token))
        .with_for_update()
    )
    now = _now()
    if (
        invitation is None
        or invitation.accepted_at is not None
        or invitation.revoked_at is not None
        or invitation.expires_at <= now
    ):
        raise invalid
    workspace = await db.get(Workspace, invitation.workspace_id)
    if workspace is None or workspace.deleted_at is not None:
        raise invalid
    if invitation.email.lower() != user.email.lower():
        raise forbidden(
            "INVITATION_EMAIL_MISMATCH", "This invitation was sent to a different email address."
        )

    existing = await db.get(WorkspaceMember, (workspace.id, user.id))
    if existing is None:
        db.add(WorkspaceMember(workspace_id=workspace.id, user_id=user.id, role=invitation.role))
    invitation.accepted_at = now
    activity.record(
        db,
        workspace_id=workspace.id,
        actor_user_id=user.id,
        action="invitation.accepted",
        resource_type="invitation",
        resource_id=invitation.id,
        details={"role": invitation.role.value},
    )
    await db.commit()
    return workspace, existing.role if existing else invitation.role
