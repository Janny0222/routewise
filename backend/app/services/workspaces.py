import re
import secrets
from datetime import UTC, datetime

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppError
from app.db.base import new_id
from app.models import User, Workspace, WorkspaceMember, WorkspaceSettings
from app.permissions import Role
from app.repositories import activity
from app.repositories import workspaces as ws_repo
from app.schemas.workspace import WorkspaceCreate, WorkspaceSettingsUpdate, WorkspaceUpdate


def slugify(name: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")
    return slug[:80] or "workspace"


async def _unique_slug(db: AsyncSession, name: str) -> str:
    base = slugify(name)
    if not await ws_repo.slug_exists(db, base):
        return base
    for _ in range(5):
        candidate = f"{base}-{secrets.token_hex(3)}"
        if not await ws_repo.slug_exists(db, candidate):
            return candidate
    raise AppError(409, "SLUG_UNAVAILABLE", "Couldn't create a unique address. Try another name.")


async def create_workspace(db: AsyncSession, user: User, data: WorkspaceCreate) -> Workspace:
    workspace = Workspace(
        id=new_id(),
        name=data.name,
        slug=await _unique_slug(db, data.name),
        timezone=data.timezone,
        currency=data.currency,
        distance_unit=data.distance_unit,
        created_by=user.id,
    )
    db.add(workspace)
    await db.flush()
    db.add(WorkspaceMember(workspace_id=workspace.id, user_id=user.id, role=Role.OWNER))
    db.add(WorkspaceSettings(workspace_id=workspace.id))
    activity.record(
        db,
        workspace_id=workspace.id,
        actor_user_id=user.id,
        action="workspace.created",
        resource_type="workspace",
        resource_id=workspace.id,
    )
    await db.commit()
    return workspace


async def update_workspace(
    db: AsyncSession, workspace: Workspace, actor: User, data: WorkspaceUpdate
) -> Workspace:
    changes = data.model_dump(exclude_unset=True, exclude_none=True)
    for field, value in changes.items():
        setattr(workspace, field, value)
    if changes:
        activity.record(
            db,
            workspace_id=workspace.id,
            actor_user_id=actor.id,
            action="workspace.updated",
            resource_type="workspace",
            resource_id=workspace.id,
            details={"fields": sorted(changes)},
        )
        await db.commit()
        await db.refresh(workspace)
    return workspace


async def delete_workspace(db: AsyncSession, workspace: Workspace, actor: User) -> None:
    """Soft delete: the row stays for a purge job; every query ignores it from now on."""
    workspace.deleted_at = datetime.now(UTC)
    activity.record(
        db,
        workspace_id=workspace.id,
        actor_user_id=actor.id,
        action="workspace.deleted",
        resource_type="workspace",
        resource_id=workspace.id,
    )
    await db.commit()


async def update_settings(
    db: AsyncSession, workspace: Workspace, actor: User, data: WorkspaceSettingsUpdate
) -> WorkspaceSettings:
    settings = await ws_repo.get_settings(db, workspace.id)
    if settings is None:  # created with the workspace; missing means data corruption
        raise AppError(500, "SETTINGS_MISSING", "Workspace settings are missing.")
    changes = data.model_dump(exclude_unset=True, exclude_none=True)
    for field, value in changes.items():
        setattr(settings, field, value)
    if changes:
        activity.record(
            db,
            workspace_id=workspace.id,
            actor_user_id=actor.id,
            action="settings.updated",
            resource_type="workspace_settings",
            resource_id=workspace.id,
            details={"fields": sorted(changes)},
        )
        await db.commit()
        await db.refresh(settings)
    return settings
