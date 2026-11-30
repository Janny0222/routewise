"""Double-submit CSRF protection.

Cookies are sent automatically by the browser, so a malicious site could make a
logged-in user's browser POST to us. SameSite=Lax already blocks most of that; this
is defense in depth. Rule: any state-changing request that carries a session cookie
must also carry `X-CSRF-Token` equal to the `csrf_token` cookie. Requests without a
session cookie (register, login, forgot-password) have nothing to protect.
"""

import hmac

from starlette.requests import Request, cookie_parser
from starlette.types import ASGIApp, Receive, Scope, Send

from app.core.cookies import ACCESS_COOKIE, CSRF_COOKIE, REFRESH_COOKIE
from app.core.errors import error_response

_SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}


def _cookies(scope: Scope) -> dict[str, str]:
    # Same lenient parser Starlette uses for request.cookies, so the CSRF check and
    # authentication always see the same cookies (a malformed foreign cookie can
    # neither hide the session cookie from this check nor hide csrf_token).
    header = next((v.decode("latin-1") for k, v in scope["headers"] if k == b"cookie"), "")
    return cookie_parser(header)


class CSRFMiddleware:
    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or scope["method"] in _SAFE_METHODS:
            await self.app(scope, receive, send)
            return

        cookies = _cookies(scope)
        if ACCESS_COOKIE in cookies or REFRESH_COOKIE in cookies:
            header = next(
                (v.decode("latin-1") for k, v in scope["headers"] if k == b"x-csrf-token"), ""
            )
            expected = cookies.get(CSRF_COOKIE, "")
            if not expected or not hmac.compare_digest(header, expected):
                response = error_response(
                    Request(scope),
                    403,
                    "CSRF_FAILED",
                    "Security check failed. Refresh the page and try again.",
                )
                await response(scope, receive, send)
                return

        await self.app(scope, receive, send)
