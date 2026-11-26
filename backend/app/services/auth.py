"""Authentication use cases.

Services own transactions: each public function commits on success. Routers stay
thin (parse → call service → set cookies → respond).
"""

from datetime import UTC, datetime, timedelta
from uuid import UUID

from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.cookies import SessionTokens
from app.core.errors import AppError, conflict
from app.core.security import (
    create_access_token,
    hash_password,
    new_opaque_token,
    sha256_hex,
    verify_dummy,
    verify_password,
)
from app.db.base import new_id
from app.models import RefreshToken, User
from app.repositories import tokens as token_repo
from app.repositories import users as user_repo
from app.schemas.auth import LoginIn, RegisterIn

_INVALID_CREDENTIALS = AppError(401, "INVALID_CREDENTIALS", "Email or password is incorrect.")


def _now() -> datetime:
    return datetime.now(UTC)


async def _issue_session(
    db: AsyncSession,
    user: User,
    settings: Settings,
    family_id: UUID | None = None,
    user_agent: str | None = None,
) -> tuple[SessionTokens, RefreshToken]:
    raw_refresh = new_opaque_token()
    refresh = RefreshToken(
        id=new_id(),
        user_id=user.id,
        token_hash=sha256_hex(raw_refresh),
        family_id=family_id or new_id(),
        expires_at=_now() + timedelta(days=settings.refresh_token_ttl_days),
        user_agent=(user_agent or "")[:255] or None,
    )
    db.add(refresh)
    tokens = SessionTokens(
        access_token=create_access_token(user.id, user.session_version, settings),
        refresh_token=raw_refresh,
        csrf_token=new_opaque_token(),
    )
    return tokens, refresh


async def register(
    db: AsyncSession, data: RegisterIn, settings: Settings, user_agent: str | None
) -> tuple[User, SessionTokens]:
    if await user_repo.get_by_email(db, data.email):
        raise conflict("EMAIL_TAKEN", "An account with this email already exists.")
    user = User(
        id=new_id(),
        email=data.email,
        full_name=data.full_name,
        password_hash=hash_password(data.password),
        session_version=0,
    )
    db.add(user)
    try:
        await db.flush()  # surfaces a concurrent duplicate as IntegrityError
    except IntegrityError as exc:
        await db.rollback()
        raise conflict("EMAIL_TAKEN", "An account with this email already exists.") from exc
    tokens, _ = await _issue_session(db, user, settings, user_agent=user_agent)
    await db.commit()
    return user, tokens


async def login(
    db: AsyncSession, data: LoginIn, settings: Settings, user_agent: str | None
) -> tuple[User, SessionTokens]:
    user = await user_repo.get_by_email(db, data.email)
    if user is None:
        verify_dummy()
        raise _INVALID_CREDENTIALS
    if not verify_password(data.password, user.password_hash):
        raise _INVALID_CREDENTIALS
    tokens, _ = await _issue_session(db, user, settings, user_agent=user_agent)
    await db.commit()
    return user, tokens


async def refresh_session(
    db: AsyncSession, raw_token: str | None, settings: Settings, user_agent: str | None
) -> tuple[User, SessionTokens]:
    invalid = AppError(401, "REFRESH_INVALID", "Your session ended. Sign in again.")
    if not raw_token:
        raise invalid
    current = await token_repo.get_refresh_for_update(db, sha256_hex(raw_token))
    if current is None:
        raise invalid

    now = _now()
    if current.replaced_by_id is not None:
        # Someone presented a token that was already rotated: assume theft and kill
        # every session descended from that login.
        await token_repo.revoke_family(db, current.family_id, now)
        await db.commit()
        raise AppError(
            401, "REFRESH_REUSED", "Your session ended for security reasons. Sign in again."
        )
    if current.revoked_at is not None or current.expires_at <= now:
        raise invalid

    user = await user_repo.get_by_id(db, current.user_id)
    if user is None:
        raise invalid

    tokens, new_refresh = await _issue_session(
        db, user, settings, family_id=current.family_id, user_agent=user_agent
    )
    await db.flush()
    current.revoked_at = now
    current.replaced_by_id = new_refresh.id
    await db.commit()
    return user, tokens


async def logout(db: AsyncSession, raw_token: str | None) -> None:
    if not raw_token:
        return
    current = await token_repo.get_refresh_for_update(db, sha256_hex(raw_token))
    if current is not None:
        await token_repo.revoke_family(db, current.family_id, _now())
        await db.commit()
