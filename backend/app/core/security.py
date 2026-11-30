"""Password hashing, access tokens and opaque tokens.

- Passwords: Argon2id (memory-hard, the current OWASP recommendation) via pwdlib.
  passlib is unmaintained, so we don't use it.
- Access tokens: short-lived JWT (HS256) carrying the user id and `session_version`.
  They live only in an HttpOnly cookie, never in localStorage.
- Refresh / reset / invitation tokens: random opaque strings. Only their SHA-256 hash
  is stored, so a database leak does not leak usable tokens. (A fast hash is fine
  here because the tokens have 256 bits of entropy — unlike passwords.)
"""

import hashlib
import secrets
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import anyio
import anyio.to_thread
import jwt
from pwdlib import PasswordHash

from app.core.config import Settings
from app.core.errors import AppError

_password_hash = PasswordHash.recommended()  # Argon2id with sane defaults
_DUMMY_HASH = _password_hash.hash("dummy-password-for-timing")
_ALGORITHM = "HS256"


def hash_password(password: str) -> str:
    return _password_hash.hash(password)


def verify_password(password: str, password_hash: str) -> bool:
    return _password_hash.verify(password, password_hash)


def verify_dummy() -> None:
    """Spend the same time as a real verification, so login response time doesn't
    reveal whether an email is registered."""
    _password_hash.verify("not-the-password", _DUMMY_HASH)


@dataclass(frozen=True)
class AccessClaims:
    user_id: UUID
    session_version: int


def create_access_token(
    user_id: UUID,
    session_version: int,
    settings: Settings,
    lifetime: timedelta | None = None,
) -> str:
    now = datetime.now(UTC)
    exp = now + (
        lifetime if lifetime is not None else timedelta(minutes=settings.access_token_ttl_min)
    )
    payload = {
        "sub": str(user_id),
        "ver": session_version,
        "type": "access",
        "iat": now,
        "exp": exp,
        "jti": uuid4().hex,
    }
    return jwt.encode(payload, settings.jwt_secret.get_secret_value(), algorithm=_ALGORITHM)


def decode_access_token(token: str, settings: Settings) -> AccessClaims:
    try:
        payload = jwt.decode(
            token,
            settings.jwt_secret.get_secret_value(),
            algorithms=[_ALGORITHM],  # pin the algorithm: never trust the token's header
            options={"require": ["sub", "exp", "type", "ver"]},
        )
    except jwt.ExpiredSignatureError as exc:
        raise AppError(401, "TOKEN_EXPIRED", "Your session expired. Sign in again.") from exc
    except jwt.InvalidTokenError as exc:
        raise AppError(401, "TOKEN_INVALID", "Your session is invalid. Sign in again.") from exc

    if payload.get("type") != "access":
        raise AppError(401, "TOKEN_INVALID", "Your session is invalid. Sign in again.")
    try:
        return AccessClaims(user_id=UUID(payload["sub"]), session_version=int(payload["ver"]))
    except (ValueError, TypeError) as exc:
        raise AppError(401, "TOKEN_INVALID", "Your session is invalid. Sign in again.") from exc


def new_opaque_token() -> str:
    return secrets.token_urlsafe(32)


def sha256_hex(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


# Argon2 is deliberately slow (~90 ms here, several hundred on a 0.1-CPU host) and uses
# 64 MiB per hash. Running it on the event loop would freeze every other request, so
# it runs in worker threads, at most two at a time to cap memory on a 512 MB instance.
_HASH_LIMITER = anyio.CapacityLimiter(2)


async def hash_password_async(password: str) -> str:
    return await anyio.to_thread.run_sync(hash_password, password, limiter=_HASH_LIMITER)


async def verify_password_async(password: str, password_hash: str) -> bool:
    return await anyio.to_thread.run_sync(
        verify_password, password, password_hash, limiter=_HASH_LIMITER
    )


async def verify_dummy_async() -> None:
    await anyio.to_thread.run_sync(verify_dummy, limiter=_HASH_LIMITER)
