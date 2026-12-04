"""Routing gateway: the only way the app asks for road distances or geometry.

matrix: size limit → per-pair cache → budgets → provider (one retry if transient)
→ usage → cache write. Estimated (straight-line) providers skip cache and budgets
because they make no external calls; their results stay flagged as estimates.
"""

import hashlib
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime, timedelta
from uuid import UUID

import structlog
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.errors import AppError
from app.integrations.routing.base import (
    LngLat,
    Matrix,
    RouteGeometry,
    RoutingError,
    RoutingProvider,
)
from app.models import RoutingPairCache, RoutingRouteCache
from app.services import usage
from app.services.sandbox import is_demo_sandbox

log = structlog.get_logger(__name__)


class RoutingGateway:
    def __init__(self, db: AsyncSession, provider: RoutingProvider, settings: Settings) -> None:
        self.db = db
        self.provider = provider
        self.settings = settings

    # --- helpers -----------------------------------------------------------------

    async def _check_budget(self, workspace_id: UUID, endpoint: str) -> None:
        demo = await is_demo_sandbox(self.db, workspace_id)
        if endpoint == "matrix":
            per_ws = (
                self.settings.demo_routing_matrix_daily_budget
                if demo
                else self.settings.routing_matrix_workspace_daily_budget
            )
            overall = self.settings.routing_matrix_daily_budget
        else:
            per_ws = (
                self.settings.demo_routing_directions_daily_budget
                if demo
                else self.settings.routing_directions_workspace_daily_budget
            )
            overall = self.settings.routing_directions_daily_budget
        name = self.provider.name
        if (
            await usage.used_today(self.db, name, endpoint, workspace_id) >= per_ws
            or await usage.used_today(self.db, name, endpoint) >= overall
        ):
            raise AppError(
                503,
                "ROUTING_BUDGET_EXHAUSTED",
                "Today's road-routing limit is used up. It resets at midnight UTC "
                "(8:00 AM Manila time).",
            )

    async def _call[T](
        self, workspace_id: UUID, endpoint: str, call: Callable[[], Awaitable[T]]
    ) -> T:
        """Run a provider call with one retry for transient errors; map failures."""
        for attempt in (1, 2):
            try:
                result = await call()
            except RoutingError as exc:
                if exc.transient and attempt == 1:
                    continue
                log.warning(
                    "routing.provider_error",
                    provider=self.provider.name,
                    endpoint=endpoint,
                    kind=exc.kind,
                    detail=str(exc),
                )
                await usage.record(
                    self.db, workspace_id, self.provider.name, endpoint, requests=1, errors=1
                )
                await self.db.commit()
                if exc.kind == "quota":
                    raise AppError(
                        503,
                        "ROUTING_QUOTA_REACHED",
                        "The road-routing service's daily quota is used up. Try again tomorrow.",
                    ) from exc
                if exc.kind == "rate_limited":
                    raise AppError(
                        503,
                        "ROUTING_RATE_LIMITED",
                        "The road-routing service asked us to slow down. Try again in a minute.",
                    ) from exc
                if exc.kind == "auth":
                    # Operator problem, not the user's: say so plainly, log the cause.
                    log.error("routing.auth_rejected", provider=self.provider.name)
                    raise AppError(
                        503,
                        "ROUTING_MISCONFIGURED",
                        "Road routing isn't set up correctly on the server. An admin needs "
                        "to check the openrouteservice key.",
                    ) from exc
                if exc.kind == "bad_request":
                    # Usually a pin no road reaches. Retrying won't help (and spends budget).
                    raise AppError(
                        422,
                        "ROUTE_NOT_POSSIBLE",
                        "A road route can't be made through these stops. Run \"Check road "
                        'access" to find the stop no road reaches, then fix its pin.',
                    ) from exc
                raise AppError(
                    503,
                    "ROUTING_UNAVAILABLE",
                    "The road-routing service isn't responding. Try again shortly.",
                ) from exc
            await usage.record(self.db, workspace_id, self.provider.name, endpoint, requests=1)
            return result
        raise AssertionError("unreachable")  # pragma: no cover

    # --- matrix --------------------------------------------------------------------

    async def matrix(self, workspace_id: UUID, points: list[LngLat]) -> Matrix:
        keys = [p.key() for p in points]
        unique: dict[str, LngLat] = {}
        for p in points:
            unique.setdefault(p.key(), p)
        if len(unique) > self.settings.max_matrix_locations:
            raise AppError(
                422,
                "TOO_MANY_STOPS",
                f"Routing handles up to {self.settings.max_matrix_locations - 2} stops at a time "
                "on this plan.",
            )

        if self.provider.estimated:
            return await self.provider.matrix(points)

        pairs = await self._cached_pairs(list(unique))
        needed = {(a, b) for a in unique for b in unique if a != b}
        if not needed <= pairs.keys():
            await self._check_budget(workspace_id, "matrix")
            ordered = list(unique.values())
            fresh: Matrix = await self._call(
                workspace_id, "matrix", lambda: self.provider.matrix(ordered)
            )
            ukeys = list(unique)
            for i, a in enumerate(ukeys):
                for j, b in enumerate(ukeys):
                    if a != b:
                        pairs[(a, b)] = (fresh.distances_m[i][j], fresh.durations_s[i][j])
            await self._store_pairs(pairs, ukeys)
        else:
            await usage.record(self.db, workspace_id, self.provider.name, "matrix", cache_hits=1)
        await self.db.commit()

        def cell(a: str, b: str, index: int) -> int | None:
            return 0 if a == b else pairs[(a, b)][index]

        return Matrix(
            distances_m=[[cell(a, b, 0) for b in keys] for a in keys],
            durations_s=[[cell(a, b, 1) for b in keys] for a in keys],
            estimated=False,
        )

    async def _cached_pairs(
        self, keys: list[str]
    ) -> dict[tuple[str, str], tuple[int | None, int | None]]:
        if not self.settings.routing_cache_enabled:
            return {}
        rows = await self.db.scalars(
            select(RoutingPairCache).where(
                RoutingPairCache.provider == self.provider.name,
                RoutingPairCache.profile == self.settings.ors_profile,
                RoutingPairCache.origin_key.in_(keys),
                RoutingPairCache.dest_key.in_(keys),
                RoutingPairCache.expires_at > datetime.now(UTC),
            )
        )
        return {(r.origin_key, r.dest_key): (r.distance_m, r.duration_s) for r in rows}

    async def _store_pairs(
        self, pairs: dict[tuple[str, str], tuple[int | None, int | None]], keys: list[str]
    ) -> None:
        if not self.settings.routing_cache_enabled:
            return
        now = datetime.now(UTC)
        expires = now + timedelta(days=self.settings.routing_cache_days)
        rows = [
            {
                "provider": self.provider.name,
                "profile": self.settings.ors_profile,
                "origin_key": a,
                "dest_key": b,
                "distance_m": pairs[(a, b)][0],
                "duration_s": pairs[(a, b)][1],
                "fetched_at": now,
                "expires_at": expires,
            }
            for a in keys
            for b in keys
            if a != b
        ]
        stmt = insert(RoutingPairCache).values(rows)
        await self.db.execute(
            stmt.on_conflict_do_update(
                index_elements=["provider", "profile", "origin_key", "dest_key"],
                set_={
                    "distance_m": stmt.excluded.distance_m,
                    "duration_s": stmt.excluded.duration_s,
                    "fetched_at": now,
                    "expires_at": expires,
                },
            )
        )

    # --- route geometry --------------------------------------------------------------

    async def route(self, workspace_id: UUID, waypoints: list[LngLat]) -> RouteGeometry:
        if len(waypoints) > self.settings.max_route_waypoints:
            raise AppError(
                422,
                "TOO_MANY_STOPS",
                f"A route preview handles up to {self.settings.max_route_waypoints} points.",
            )
        if self.provider.estimated:
            return await self.provider.route(waypoints)
        key = hashlib.sha256("|".join(p.key() for p in waypoints).encode()).hexdigest()
        cached = await self._cached_route(key)
        if cached is not None:
            await usage.record(
                self.db, workspace_id, self.provider.name, "directions", cache_hits=1
            )
            await self.db.commit()
            return cached
        await self._check_budget(workspace_id, "directions")
        result: RouteGeometry = await self._call(
            workspace_id, "directions", lambda: self.provider.route(waypoints)
        )
        await self._store_route(key, result)
        await self.db.commit()
        return result

    async def _cached_route(self, key: str) -> RouteGeometry | None:
        if not self.settings.routing_cache_enabled:
            return None
        row = await self.db.get(
            RoutingRouteCache, (self.provider.name, self.settings.ors_profile, key)
        )
        if row is None or row.expires_at <= datetime.now(UTC):
            return None
        return RouteGeometry(
            coordinates=[(c[0], c[1]) for c in row.coordinates],
            distance_m=row.distance_m,
            duration_s=row.duration_s,
            estimated=False,
            leg_distances_m=list(row.leg_distances_m),
            leg_durations_s=list(row.leg_durations_s),
        )

    async def _store_route(self, key: str, route: RouteGeometry) -> None:
        if not self.settings.routing_cache_enabled or route.estimated:
            return
        now = datetime.now(UTC)
        values = {
            "distance_m": route.distance_m,
            "duration_s": route.duration_s,
            "coordinates": [list(c) for c in route.coordinates],
            "leg_distances_m": route.leg_distances_m,
            "leg_durations_s": route.leg_durations_s,
            "fetched_at": now,
            "expires_at": now + timedelta(days=self.settings.routing_cache_days),
        }
        stmt = insert(RoutingRouteCache).values(
            provider=self.provider.name,
            profile=self.settings.ors_profile,
            waypoints_key=key,
            **values,
        )
        await self.db.execute(
            stmt.on_conflict_do_update(
                index_elements=["provider", "profile", "waypoints_key"], set_=values
            )
        )
