"""Shared request dependencies: settings, DB session, current user, tenant guard."""

from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Annotated
from uuid import UUID

from fastapi import Depends, Query, Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.cookies import ACCESS_COOKIE
from app.core.errors import AppError, forbidden, not_found, unauthorized
from app.core.security import decode_access_token
from app.db.session import get_db
from app.models import User
from app.permissions import Permission, has_permission
from app.repositories import users as user_repo
from app.repositories import workspaces as ws_repo
from app.services.context import WorkspaceContext
from app.services.mail import MailProvider


def get_app_settings(request: Request) -> Settings:
    settings: Settings = request.app.state.settings
    return settings


SettingsDep = Annotated[Settings, Depends(get_app_settings)]
DbDep = Annotated[AsyncSession, Depends(get_db)]


async def get_current_user(request: Request, db: DbDep, settings: SettingsDep) -> User:
    token = request.cookies.get(ACCESS_COOKIE)
    if not token:
        raise unauthorized()
    claims = decode_access_token(token, settings)
    user = await user_repo.get_by_id(db, claims.user_id)
    # A password reset bumps session_version, invalidating older access tokens at once.
    if user is None or user.session_version != claims.session_version:
        raise unauthorized("SESSION_REVOKED", "Your session ended. Sign in again.")
    return user


CurrentUser = Annotated[User, Depends(get_current_user)]


async def forbid_guest(user: CurrentUser) -> None:
    """Account-level actions a demo guest can't take (their sandbox is theirs to use,
    but it must stay a sandbox: no new workspaces, members or invitations)."""
    if user.is_guest:
        raise AppError(403, "GUEST_NOT_ALLOWED", "Not available in the demo.")


NoGuest = Depends(forbid_guest)


async def get_workspace_context(
    workspace_id: UUID, user: CurrentUser, db: DbDep
) -> WorkspaceContext:
    """The tenant guard. Every route under /workspaces/{workspace_id} depends on this.
    Not a member (or the workspace is deleted) → 404, indistinguishable from
    "doesn't exist", so IDs from other tenants reveal nothing."""
    found = await ws_repo.get_membership(db, workspace_id, user.id)
    if found is None:
        raise not_found("Workspace")
    workspace, membership = found
    return WorkspaceContext(workspace=workspace, membership=membership, user=user)


WorkspaceCtx = Annotated[WorkspaceContext, Depends(get_workspace_context)]


def require(permission: Permission) -> Callable[..., Awaitable[WorkspaceContext]]:
    """Dependency factory: membership first (404), then permission (403)."""

    async def dependency(ctx: WorkspaceCtx) -> WorkspaceContext:
        if not has_permission(ctx.role, permission):
            raise forbidden()
        return ctx

    return dependency


@dataclass(frozen=True)
class PageParams:
    page: int
    page_size: int

    @property
    def offset(self) -> int:
        return (self.page - 1) * self.page_size


def get_page_params(
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 20,
) -> PageParams:
    return PageParams(page=page, page_size=page_size)


PageDep = Annotated[PageParams, Depends(get_page_params)]


def get_mail_provider(request: Request) -> MailProvider:
    provider: MailProvider = request.app.state.mail_provider
    return provider


MailerDep = Annotated[MailProvider, Depends(get_mail_provider)]
