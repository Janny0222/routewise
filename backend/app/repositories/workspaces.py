"""Workspace queries. Every lookup that serves a request is scoped by membership,
so "does this user belong here?" is answered by the same query that loads the row."""

from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Workspace, WorkspaceMember, WorkspaceSettings
from app.permissions import Role


async def get_membership(
    db: AsyncSession, workspace_id: UUID, user_id: UUID
) -> tuple[Workspace, WorkspaceMember] | None:
    row = (
        await db.execute(
            select(Workspace, WorkspaceMember)
            .join(WorkspaceMember, WorkspaceMember.workspace_id == Workspace.id)
            .where(
                Workspace.id == workspace_id,
                WorkspaceMember.user_id == user_id,
                Workspace.deleted_at.is_(None),
                Workspace.demo_template_version.is_(None),
            )
        )
    ).first()
    return (row[0], row[1]) if row else None


async def list_for_user(
    db: AsyncSession, user_id: UUID, offset: int, limit: int
) -> tuple[list[tuple[Workspace, Role]], int]:
    base = (
        select(Workspace, WorkspaceMember.role)
        .join(WorkspaceMember, WorkspaceMember.workspace_id == Workspace.id)
        .where(
            WorkspaceMember.user_id == user_id,
            Workspace.deleted_at.is_(None),
            Workspace.demo_template_version.is_(None),
        )
    )
    total = await db.scalar(select(func.count()).select_from(base.subquery())) or 0
    rows = await db.execute(base.order_by(Workspace.name, Workspace.id).offset(offset).limit(limit))
    return [(ws, role) for ws, role in rows], total


async def slug_exists(db: AsyncSession, slug: str) -> bool:
    return (await db.scalar(select(Workspace.id).where(Workspace.slug == slug))) is not None


async def get_settings(db: AsyncSession, workspace_id: UUID) -> WorkspaceSettings | None:
    return await db.get(WorkspaceSettings, workspace_id)
