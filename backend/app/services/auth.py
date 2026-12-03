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
    hash_password_async,
    new_opaque_token,
    sha256_hex,
    verify_dummy_async,
    verify_password_async,
)
from app.db.base import new_id
from app.models import PasswordResetToken, RefreshToken, User
from app.repositories import tokens as token_repo
from app.repositories import users as user_repo
from app.schemas.auth import LoginIn, RegisterIn, ResetPasswordIn
from app.services.mail import Mail, MailProvider

#: Stored for demo guests: no real hash can equal it, and the verifier refuses it
#: without hashing, so a guest can never sign in with a password.
UNUSABLE_PASSWORD = "!guest"  # noqa: S105 (a marker, not a credential)


def guest_email(user_id: UUID) -> str:
    return f"guest-{user_id}@demo.routewise.invalid"


def _invalid_credentials() -> AppError:
    return AppError(401, "INVALID_CREDENTIALS", "Email or password is incorrect.")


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


async def issue_session(
    db: AsyncSession, user: User, settings: Settings, user_agent: str | None = None
) -> SessionTokens:
    """A fresh session (new refresh family) for a user signed in without a password —
    the demo start and the demo's switch between owner and driver. Caller commits."""
    tokens, _ = await _issue_session(db, user, settings, user_agent=user_agent)
    return tokens


async def register(
    db: AsyncSession, data: RegisterIn, settings: Settings, user_agent: str | None
) -> tuple[User, SessionTokens]:
    if await user_repo.get_by_email(db, data.email):
        raise conflict("EMAIL_TAKEN", "An account with this email already exists.")
    user = User(
        id=new_id(),
        email=data.email,
        full_name=data.full_name,
        password_hash=await hash_password_async(data.password),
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
        await verify_dummy_async()
        raise _invalid_credentials()
    if user.is_guest or user.password_hash == UNUSABLE_PASSWORD:
        await verify_dummy_async()
        raise _invalid_credentials()
    if not await verify_password_async(data.password, user.password_hash):
        raise _invalid_credentials()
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
        rotated_recently = (
            current.revoked_at is not None
            and (now - current.revoked_at).total_seconds() <= settings.refresh_reuse_grace_s
        )
        if rotated_recently and await token_repo.family_is_active(db, current.family_id, now):
            # Two tabs refreshed at the same moment with the same cookie. The loser
            # gets its own fresh token in the same family instead of a theft alarm.
            user = await user_repo.get_by_id(db, current.user_id)
            if user is None:
                raise invalid
            tokens, _ = await _issue_session(
                db, user, settings, family_id=current.family_id, user_agent=user_agent
            )
            await db.commit()
            return user, tokens
        # A rotated token presented again later: assume theft and kill every
        # session descended from that login.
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


async def request_password_reset(
    db: AsyncSession, email: str, settings: Settings, mailer: MailProvider
) -> None:
    """Always succeeds from the caller's view, so it can't be used to discover
    which emails have accounts."""
    user = await user_repo.get_by_email(db, email)
    if user is None or user.is_guest:
        return
    now = _now()
    # Only the newest link works.
    await token_repo.invalidate_reset_tokens(db, user.id, now)
    raw = new_opaque_token()
    db.add(
        PasswordResetToken(
            id=new_id(),
            user_id=user.id,
            token_hash=sha256_hex(raw),
            expires_at=now + timedelta(minutes=settings.password_reset_ttl_min),
        )
    )
    await db.commit()
    link = f"{settings.frontend_url.rstrip('/')}/reset-password?token={raw}"
    await mailer.send(
        Mail(
            to=user.email,
            subject="Reset your RouteWise password",
            body=(
                f"Hi {user.full_name},\n\n"
                f"Use this link to choose a new password. It expires in "
                f"{settings.password_reset_ttl_min} minutes and works once:\n\n{link}\n\n"
                "If you didn't ask for this, you can ignore this email."
            ),
        )
    )


async def reset_password(db: AsyncSession, data: ResetPasswordIn) -> None:
    invalid = AppError(
        400, "RESET_TOKEN_INVALID", "This reset link is invalid or expired. Request a new one."
    )
    token = await token_repo.get_reset_token_for_update(db, sha256_hex(data.token))
    now = _now()
    if token is None or token.used_at is not None or token.expires_at <= now:
        raise invalid
    user = await user_repo.get_by_id(db, token.user_id)
    if user is None:
        raise invalid
    if data.password.strip().lower() == user.email:
        raise AppError(422, "PASSWORD_INVALID", "Password can't be the same as your email.")

    user.password_hash = await hash_password_async(data.password)
    # Kill every existing session: access tokens via session_version, refresh tokens
    # by revocation.
    user.session_version += 1
    token.used_at = now
    await token_repo.revoke_all_for_user(db, user.id, now)
    await db.commit()
