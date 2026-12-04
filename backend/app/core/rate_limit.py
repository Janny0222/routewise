"""In-process fixed-window rate limiting.

Good enough for a single free-tier instance: counters live in memory and reset on
restart. If we ever run more than one instance, swap the store for Postgres or
Redis behind the same `hit()` interface.
"""

import hmac
import ipaddress
import math
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass

from fastapi import Request

from app.core.errors import AppError


@dataclass(frozen=True)
class RateLimitResult:
    allowed: bool
    retry_after_s: int = 0


class FixedWindowLimiter:
    def __init__(
        self, limit: int, window_s: int, clock: Callable[[], float] = time.monotonic
    ) -> None:
        self.limit = limit
        self.window_s = window_s
        self._clock = clock
        self._windows: dict[str, tuple[float, int]] = {}  # key -> (window_start, count)

    def hit(self, key: str) -> RateLimitResult:
        now = self._clock()
        start, count = self._windows.get(key, (now, 0))
        if now - start >= self.window_s:
            start, count = now, 0
        if count >= self.limit:
            return RateLimitResult(False, max(1, math.ceil(start + self.window_s - now)))
        self._windows[key] = (start, count + 1)
        if len(self._windows) > 10_000:
            self._prune(now)
        return RateLimitResult(True)

    def reset(self) -> None:
        self._windows.clear()

    def _prune(self, now: float) -> None:
        expired = [k for k, (s, _) in self._windows.items() if now - s >= self.window_s]
        for k in expired:
            del self._windows[k]


def client_ip(request: Request) -> str:
    """The rate-limit key for a request.

    Never X-Forwarded-For: clients can prepend anything to it. Behind our own proxy
    (TRUST_PROXY=true) we read a single header the proxy overwrites, and only when the
    request also carries the proxy's shared secret. Otherwise: the socket peer.
    """
    settings = request.app.state.settings
    if settings.trust_proxy and settings.proxy_secret is not None:
        presented = request.headers.get("x-proxy-secret", "").encode()
        expected = settings.proxy_secret.get_secret_value().encode()
        forwarded = request.headers.get(settings.client_ip_header)
        if forwarded and hmac.compare_digest(presented, expected):
            return _bucket(forwarded.strip())
    return _bucket(request.client.host) if request.client else "unknown"


def _bucket(ip: str) -> str:
    """One key per IPv4 address, but per /64 for IPv6: anyone with IPv6 holds a whole
    /64, so per-address keys would give them unlimited buckets."""
    try:
        address = ipaddress.ip_address(ip)
    except ValueError:
        return ip
    if address.version == 6:
        return str(ipaddress.ip_network(f"{address}/64", strict=False))
    return ip


def rate_limit(
    limiter: FixedWindowLimiter, key_fn: Callable[[Request], Awaitable[str]]
) -> Callable[[Request], Awaitable[None]]:
    """Build a FastAPI dependency that rejects with 429 once the limit is hit."""

    async def dependency(request: Request) -> None:
        result = limiter.hit(await key_fn(request))
        if not result.allowed:
            raise AppError(
                429,
                "RATE_LIMITED",
                "Too many attempts. Try again shortly.",
                details={"retry_after_s": result.retry_after_s},
                headers={"Retry-After": str(result.retry_after_s)},
            )

    return dependency
