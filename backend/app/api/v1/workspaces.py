from typing import Annotated

from fastapi import APIRouter, Depends, Response, status

from app.api.deps import CurrentUser, DbDep, NoGuest, PageDep, WorkspaceCtx, require
from app.core.errors import AppError
from app.models import Workspace
from app.permissions import Permission, Role
from app.repositories import workspaces as ws_repo
from app.schemas.common import Page
from app.schemas.workspace import (
    WorkspaceCreate,
    WorkspaceOut,
    WorkspaceSettingsOut,
    WorkspaceSettingsUpdate,
    WorkspaceUpdate,
)
from app.services import workspaces as ws_service
from app.services.context import WorkspaceContext

router = APIRouter(prefix="/workspaces", tags=["workspaces"])


def workspace_out(workspace: Workspace, role: Role) -> WorkspaceOut:
    return WorkspaceOut(
        id=workspace.id,
        name=workspace.name,
        slug=workspace.slug,
        timezone=workspace.timezone,
        currency=workspace.currency,
        distance_unit=workspace.distance_unit,
        role=role,
        created_at=workspace.created_at,
        demo_expires_at=workspace.demo_expires_at,
    )


@router.post(
    "", status_code=status.HTTP_201_CREATED, response_model=WorkspaceOut, dependencies=[NoGuest]
)
async def create_workspace(data: WorkspaceCreate, user: CurrentUser, db: DbDep) -> WorkspaceOut:
    workspace = await ws_service.create_workspace(db, user, data)
    return workspace_out(workspace, Role.OWNER)


@router.get("", response_model=Page[WorkspaceOut])
async def list_workspaces(user: CurrentUser, db: DbDep, paging: PageDep) -> Page[WorkspaceOut]:
    rows, total = await ws_repo.list_for_user(db, user.id, paging.offset, paging.page_size)
    return Page(
        items=[workspace_out(ws, role) for ws, role in rows],
        page=paging.page,
        page_size=paging.page_size,
        total=total,
    )


@router.get("/{workspace_id}", response_model=WorkspaceOut)
async def get_workspace(ctx: WorkspaceCtx) -> WorkspaceOut:
    return workspace_out(ctx.workspace, ctx.role)


@router.patch("/{workspace_id}", response_model=WorkspaceOut, dependencies=[NoGuest])
async def update_workspace(
    data: WorkspaceUpdate,
    ctx: Annotated[WorkspaceContext, Depends(require(Permission.WORKSPACE_SETTINGS))],
    db: DbDep,
) -> WorkspaceOut:
    workspace = await ws_service.update_workspace(db, ctx.workspace, ctx.user, data)
    return workspace_out(workspace, ctx.role)


@router.delete("/{workspace_id}", status_code=status.HTTP_204_NO_CONTENT, dependencies=[NoGuest])
async def delete_workspace(
    ctx: Annotated[WorkspaceContext, Depends(require(Permission.WORKSPACE_MANAGE))],
    db: DbDep,
) -> Response:
    await ws_service.delete_workspace(db, ctx.workspace, ctx.user)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/{workspace_id}/settings", response_model=WorkspaceSettingsOut)
async def get_settings(
    ctx: Annotated[WorkspaceContext, Depends(require(Permission.RESOURCES_READ))],
    db: DbDep,
) -> WorkspaceSettingsOut:
    settings = await ws_repo.get_settings(db, ctx.workspace.id)
    if settings is None:
        raise AppError(500, "SETTINGS_MISSING", "Workspace settings are missing.")
    return WorkspaceSettingsOut.model_validate(settings)


@router.patch("/{workspace_id}/settings", response_model=WorkspaceSettingsOut)
async def update_settings(
    data: WorkspaceSettingsUpdate,
    ctx: Annotated[WorkspaceContext, Depends(require(Permission.WORKSPACE_SETTINGS))],
    db: DbDep,
) -> WorkspaceSettingsOut:
    settings = await ws_service.update_settings(db, ctx.workspace, ctx.user, data)
    return WorkspaceSettingsOut.model_validate(settings)
