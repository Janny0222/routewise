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


WARN_SHARE = 0.8


def status_for(used: int, budget: int, global_used: int, global_budget: int) -> str:
    """ok below 80% of the tighter budget, warning from 80%, exhausted at 100%."""
    shares = [u / b if b > 0 else 1.0 for u, b in ((used, budget), (global_used, global_budget))]
    worst = max(shares)
    if worst >= 1:
        return "exhausted"
    return "warning" if worst >= WARN_SHARE else "ok"


async def summary(
    db: AsyncSession,
    workspace_id: UUID,
    start: date,
    end: date,
    budgets: list[tuple[str, str, int, int]],
) -> tuple[list[ApiUsageDaily], list[dict[str, Any]]]:
    """The workspace's daily rows in [start, end] (newest first), and today's use of
    each budgeted (provider, endpoint, workspace budget, global budget)."""
    rows = await db.scalars(
        select(ApiUsageDaily)
        .where(
            ApiUsageDaily.workspace_id == workspace_id,
            ApiUsageDaily.day >= start,
            ApiUsageDaily.day <= end,
        )
        .order_by(ApiUsageDaily.day.desc(), ApiUsageDaily.provider, ApiUsageDaily.endpoint)
    )
    today_rows = []
    for provider, endpoint, ws_budget, global_budget in budgets:
        mine = await used_today(db, provider, endpoint, workspace_id)
        everyone = await used_today(db, provider, endpoint)
        today_rows.append(
            {
                "provider": provider,
                "endpoint": endpoint,
                "workspace_used": mine,
                "workspace_budget": ws_budget,
                "global_used": everyone,
                "global_budget": global_budget,
                "status": status_for(mine, ws_budget, everyone, global_budget),
            }
        )
    return list(rows), today_rows
