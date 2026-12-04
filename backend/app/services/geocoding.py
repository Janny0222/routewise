"""Geocoding gateway: the only way the app talks to a geocoding provider.

normalize → cache → daily budget → provider (timeout, one retry for transient errors)
→ usage counters → cache write. Never falls back to a paid service.
"""

import asyncio
import hashlib
import re
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from typing import Any
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.errors import AppError, conflict
from app.db.base import new_id
from app.domain import GeoSource, LocationStatus
from app.integrations.geocoding.base import GeocodeCandidate, GeocodingProvider, ProviderError
from app.models import ApiUsageDaily, Delivery, GeocodingCache
from app.services.context import WorkspaceContext
from app.services.deliveries import ensure_editable, get_delivery
from app.services.sandbox import is_demo_sandbox

ENDPOINT = "search"
_RESULT_LIMIT = 5


@dataclass(frozen=True)
class GeocodeResult:
    candidates: list[GeocodeCandidate]
    cached: bool


def normalize(query: str) -> str:
    return re.sub(r"\s+", " ", query).strip().lower()


class GeocodingGateway:
    def __init__(self, db: AsyncSession, provider: GeocodingProvider, settings: Settings) -> None:
        self.db = db
        self.provider = provider
        self.settings = settings

    def _key(self, normalized: str) -> str:
        raw = f"{self.provider.name}|{self.settings.geocode_country}|{normalized}"
        return hashlib.sha256(raw.encode()).hexdigest()

    async def _count(self, workspace_id: UUID, **increments: int) -> None:
        """Upsert today's counters for this workspace (one row per workspace/provider/day)."""
        today = datetime.now(UTC).date()
        values: dict[str, Any] = {
            "id": new_id(),
            "workspace_id": workspace_id,
            "provider": self.provider.name,
            "endpoint": ENDPOINT,
            "day": today,
            **{k: v for k, v in increments.items()},
        }
        stmt = insert(ApiUsageDaily).values(**values)
        stmt = stmt.on_conflict_do_update(
            constraint="uq_api_usage_daily_key",
            set_={k: getattr(ApiUsageDaily, k) + v for k, v in increments.items()},
        )
        await self.db.execute(stmt)

    async def _used_today(self, today: date, workspace_id: UUID | None = None) -> int:
        """Provider calls made today: app-wide, or by one workspace."""
        stmt = select(func.coalesce(func.sum(ApiUsageDaily.requests), 0)).where(
            ApiUsageDaily.provider == self.provider.name,
            ApiUsageDaily.endpoint == ENDPOINT,
            ApiUsageDaily.day == today,
        )
        if workspace_id is not None:
            stmt = stmt.where(ApiUsageDaily.workspace_id == workspace_id)
        return int(await self.db.scalar(stmt) or 0)

    async def _call(self, query: str) -> list[GeocodeCandidate]:
        for attempt in (1, 2):
            try:
                async with asyncio.timeout(12):
                    return await self.provider.search(
                        query, self.settings.geocode_country, _RESULT_LIMIT
                    )
            except TimeoutError as exc:
                error = ProviderError("timed out", transient=True)
                error.__cause__ = exc
            except ProviderError as exc:
                error = exc
            if not error.transient or attempt == 2:
                raise error
        raise AssertionError("unreachable")  # pragma: no cover

    async def search(self, workspace_id: UUID, query: str) -> GeocodeResult:
        normalized = normalize(query)
        key = self._key(normalized)
        now = datetime.now(UTC)

        cached = await self.db.scalar(
            select(GeocodingCache).where(
                GeocodingCache.provider == self.provider.name,
                GeocodingCache.query_hash == key,
                GeocodingCache.expires_at > now,
            )
        )
        if cached is not None:
            await self._count(workspace_id, cache_hits=1)
            await self.db.commit()
            return GeocodeResult([GeocodeCandidate.from_json(c) for c in cached.results], True)

        workspace_used = await self._used_today(now.date(), workspace_id)
        share = (
            self.settings.demo_geocode_daily_budget
            if await is_demo_sandbox(self.db, workspace_id)
            else self.settings.geocode_workspace_daily_budget
        )
        if (
            workspace_used >= share
            or await self._used_today(now.date()) >= self.settings.geocode_daily_budget
        ):
            raise AppError(
                503,
                "GEOCODING_BUDGET_EXHAUSTED",
                "Today's address lookup limit is used up. Pin locations on the map, or try "
                "again tomorrow.",
            )

        try:
            candidates = await self._call(query.strip())
        except ProviderError as exc:
            if exc.rate_limited:
                await self._count(workspace_id, requests=1, rate_limited=1)
                await self.db.commit()
                raise AppError(
                    503,
                    "GEOCODING_RATE_LIMITED",
                    "The address service asked us to slow down. Try again in a minute.",
                ) from exc
            await self._count(workspace_id, requests=1, errors=1)
            await self.db.commit()
            raise AppError(
                503,
                "GEOCODING_UNAVAILABLE",
                "The address service isn't responding. Try again, or pin the location on the map.",
            ) from exc

        await self._count(workspace_id, requests=1)
        expires = now + timedelta(days=self.settings.geocode_cache_days)
        upsert = insert(GeocodingCache).values(
            provider=self.provider.name,
            query_hash=key,
            normalized_query=normalized[:400],
            results=[c.to_json() for c in candidates],
            fetched_at=now,
            expires_at=expires,
        )
        await self.db.execute(
            upsert.on_conflict_do_update(
                index_elements=["provider", "query_hash"],
                set_={"results": upsert.excluded.results, "fetched_at": now, "expires_at": expires},
            )
        )
        await self.db.commit()
        return GeocodeResult(candidates, False)


async def locate_delivery(
    db: AsyncSession, ctx: WorkspaceContext, gateway: GeocodingGateway, delivery_id: UUID
) -> tuple[Delivery, list[GeocodeCandidate]]:
    """Geocode a delivery's address. Applies the top result only when it is precise;
    otherwise a person must choose a candidate or pin the map (never a silent guess)."""
    delivery = await get_delivery(db, ctx.workspace.id, delivery_id)
    ensure_editable(delivery)
    if delivery.location_status == LocationStatus.VERIFIED:
        # A confirmed location (often a person's pin) is never second-guessed.
        raise conflict(
            "DELIVERY_ALREADY_LOCATED", "This delivery is already located. Edit the pin instead."
        )
    result = await gateway.search(ctx.workspace.id, delivery.address)
    candidates = result.candidates
    top = candidates[0] if candidates else None

    if top is not None and top.confident:
        delivery.lat, delivery.lng = top.lat, top.lng
        delivery.location_status = LocationStatus.VERIFIED
        delivery.geocode_source = GeoSource(top.provider)
        delivery.geocode_label = top.label
    else:
        delivery.location_status = (
            LocationStatus.NEEDS_REVIEW if candidates else LocationStatus.FAILED
        )
    await db.commit()
    await db.refresh(delivery)
    return delivery, candidates
