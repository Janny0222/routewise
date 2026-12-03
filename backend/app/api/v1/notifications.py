from uuid import UUID

from fastapi import APIRouter

from app.api.deps import DbDep, WorkspaceCtx
from app.schemas.notifications import NotificationListOut, NotificationOut, ReadAllOut
from app.services import notifications

router = APIRouter(prefix="/workspaces/{workspace_id}/notifications", tags=["notifications"])


@router.get("", response_model=NotificationListOut)
async def list_notifications(
    ctx: WorkspaceCtx, db: DbDep, unread: bool = False
) -> NotificationListOut:
    """The caller's latest 50 notifications in this workspace, newest first."""
    items, unread_count = await notifications.list_for(db, ctx, unread)
    return NotificationListOut(
        items=[NotificationOut.model_validate(i) for i in items], unread_count=unread_count
    )


@router.post("/read-all", response_model=ReadAllOut)
async def read_all(ctx: WorkspaceCtx, db: DbDep) -> ReadAllOut:
    return ReadAllOut(updated=await notifications.mark_all_read(db, ctx))


@router.post("/{notification_id}/read", response_model=NotificationOut)
async def read_one(notification_id: UUID, ctx: WorkspaceCtx, db: DbDep) -> NotificationOut:
    return NotificationOut.model_validate(await notifications.mark_read(db, ctx, notification_id))
