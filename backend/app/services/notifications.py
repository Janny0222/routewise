"""In-app notifications (spec §notifications).

`notify` only adds rows to the caller's session: they are committed with the event
that caused them, so a rolled-back event never leaves a notification behind.
"""

from collections.abc import Iterable
from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import not_found
from app.domain import NotificationType
from app.models import Notification
from app.services.context import WorkspaceContext

LIST_LIMIT = 50


def notify(
    db: AsyncSession,
    workspace_id: UUID,
    user_ids: Iterable[UUID | None],
    type: NotificationType,
    payload: dict[str, Any],
    actor_id: UUID | None = None,
) -> None:
    """Queue one notification per recipient; never to nobody, never to the actor."""
    for user_id in dict.fromkeys(user_ids):
        if user_id is None or user_id == actor_id:
            continue
        db.add(Notification(workspace_id=workspace_id, user_id=user_id, type=type, payload=payload))


def _mine(ctx: WorkspaceContext) -> Any:
    return (Notification.workspace_id == ctx.workspace.id) & (Notification.user_id == ctx.user.id)


async def list_for(
    db: AsyncSession, ctx: WorkspaceContext, unread_only: bool
) -> tuple[list[Notification], int]:
    stmt = select(Notification).where(_mine(ctx))
    if unread_only:
        stmt = stmt.where(Notification.read_at.is_(None))
    items = await db.scalars(
        stmt.order_by(Notification.created_at.desc(), Notification.id.desc()).limit(LIST_LIMIT)
    )
    unread = await db.scalar(
        select(func.count())
        .select_from(Notification)
        .where(_mine(ctx), Notification.read_at.is_(None))
    )
    return list(items), int(unread or 0)


async def mark_read(db: AsyncSession, ctx: WorkspaceContext, notification_id: UUID) -> Notification:
    item = await db.scalar(
        select(Notification).where(_mine(ctx), Notification.id == notification_id)
    )
    if item is None:
        raise not_found("Notification")
    if item.read_at is None:
        item.read_at = datetime.now(UTC)
        await db.commit()
        await db.refresh(item)
    return item


async def mark_all_read(db: AsyncSession, ctx: WorkspaceContext) -> int:
    updated = await db.scalars(
        update(Notification)
        .where(_mine(ctx), Notification.read_at.is_(None))
        .values(read_at=datetime.now(UTC))
        .returning(Notification.id)
    )
    count = len(list(updated))
    await db.commit()
    return count
