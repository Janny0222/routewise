"""Auth cookies.

- access_token: HttpOnly so JavaScript (and XSS) can't read it. SameSite=Lax blocks
  it on cross-site POSTs. Path=/api so it isn't sent for static assets.
- refresh_token: HttpOnly, SameSite=Strict, and scoped to /api/v1/auth so it only
  travels to the refresh/logout endpoints.
- csrf_token: deliberately readable by JS. The SPA copies it into the X-CSRF-Token
  header; a cross-site attacker can't read it, so can't forge that header.
"""

from dataclasses import dataclass

from fastapi import Response

from app.core.config import Settings

ACCESS_COOKIE = "access_token"
REFRESH_COOKIE = "refresh_token"
CSRF_COOKIE = "csrf_token"
ACCESS_PATH = "/api"
REFRESH_PATH = "/api/v1/auth"


@dataclass(frozen=True)
class SessionTokens:
    access_token: str
    refresh_token: str
    csrf_token: str


def set_auth_cookies(response: Response, tokens: SessionTokens, settings: Settings) -> None:
    refresh_max_age = settings.refresh_token_ttl_days * 24 * 3600
    response.set_cookie(
        ACCESS_COOKIE,
        tokens.access_token,
        max_age=settings.access_token_ttl_min * 60,
        path=ACCESS_PATH,
        httponly=True,
        secure=settings.cookie_secure,
        samesite="lax",
    )
    response.set_cookie(
        REFRESH_COOKIE,
        tokens.refresh_token,
        max_age=refresh_max_age,
        path=REFRESH_PATH,
        httponly=True,
        secure=settings.cookie_secure,
        samesite="strict",
    )
    response.set_cookie(
        CSRF_COOKIE,
        tokens.csrf_token,
        max_age=refresh_max_age,
        path="/",
        httponly=False,
        secure=settings.cookie_secure,
        samesite="lax",
    )


def clear_auth_cookies(response: Response, settings: Settings) -> None:
    for name, path in (
        (ACCESS_COOKIE, ACCESS_PATH),
        (REFRESH_COOKIE, REFRESH_PATH),
        (CSRF_COOKIE, "/"),
    ):
        response.delete_cookie(
            name, path=path, secure=settings.cookie_secure, httponly=name != CSRF_COOKIE
        )
