"""Daily counters of external provider calls (our own accounting, spec §20)."""

from datetime import UTC, date, datetime
from typing import Any
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.base import new_id
from app.models import ApiUsageDaily


def today() -> date:
    return datetime.now(UTC).date()


async def record(
    db: AsyncSession, workspace_id: UUID, provider: str, endpoint: str, **increments: int
) -> None:
    """Atomic upsert: one row per workspace/provider/endpoint/day."""
    values: dict[str, Any] = {
        "id": new_id(),
        "workspace_id": workspace_id,
        "provider": provider,
        "endpoint": endpoint,
        "day": today(),
        **increments,
    }
    stmt = insert(ApiUsageDaily).values(**values)
    await db.execute(
        stmt.on_conflict_do_update(
            constraint="uq_api_usage_daily_key",
            set_={k: getattr(ApiUsageDaily, k) + v for k, v in increments.items()},
        )
    )


async def used_today(
    db: AsyncSession, provider: str, endpoint: str, workspace_id: UUID | None = None
) -> int:
    stmt = select(func.coalesce(func.sum(ApiUsageDaily.requests), 0)).where(
        ApiUsageDaily.provider == provider,
        ApiUsageDaily.endpoint == endpoint,
        ApiUsageDaily.day == today(),
    )
    if workspace_id is not None:
        stmt = stmt.where(ApiUsageDaily.workspace_id == workspace_id)
    return int(await db.scalar(stmt) or 0)
