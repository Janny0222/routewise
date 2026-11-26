"""Shared request dependencies: settings, DB session, current user."""

from typing import Annotated

from fastapi import Depends, Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.cookies import ACCESS_COOKIE
from app.core.errors import unauthorized
from app.core.security import decode_access_token
from app.db.session import get_db
from app.models import User
from app.repositories import users as user_repo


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
