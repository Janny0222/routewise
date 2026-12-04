"""Per-workspace row caps, so one workspace can't fill the free-tier database.

Demo sandboxes get small caps on every row ever written, soft-deleted included (anyone
can open one with a click, and deleted rows still take space). Real workspaces get generous
caps on what is live: rows not deleted, and deliveries not yet finished, so a tenant's
history never locks them out. Plans can't be deleted, so for real workspaces they count
over the last 30 days; optimization runs (each adds routes, stops and geometry) are capped
per sandbox and per day for real workspaces.
"""

from datetime import timedelta
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.errors import AppError
from app.domain import DeliveryStatus
from app.models import Delivery, Driver, OptimizationJob, RoutePlan, Vehicle, Warehouse
from app.services.context import WorkspaceContext

PLAN_WINDOW = timedelta(days=30)
FINISHED = (DeliveryStatus.DELIVERED, DeliveryStatus.FAILED, DeliveryStatus.CANCELLED)

#: model → (setting for real workspaces, setting for demo sandboxes, plural noun)
LIMITS: dict[type[Any], tuple[str, str, str]] = {
    Delivery: ("max_deliveries_per_workspace", "demo_max_deliveries", "deliveries"),
    RoutePlan: ("max_plans_per_workspace", "demo_max_plans", "route plans"),
    Vehicle: ("max_vehicles_per_workspace", "demo_max_vehicles", "vehicles"),
    Driver: ("max_drivers_per_workspace", "demo_max_drivers", "drivers"),
    Warehouse: ("max_warehouses_per_workspace", "demo_max_warehouses", "depots"),
}


async def check(
    db: AsyncSession, ctx: WorkspaceContext, settings: Settings, model: type[Any], adding: int = 1
) -> None:
    real, demo, noun = LIMITS[model]
    sandbox = ctx.workspace.demo_expires_at is not None
    limit: int = getattr(settings, demo if sandbox else real)
    query = select(func.count()).select_from(model).where(model.workspace_id == ctx.workspace.id)
    if not sandbox:
        if hasattr(model, "deleted_at"):
            query = query.where(model.deleted_at.is_(None))
        if model is Delivery:
            query = query.where(Delivery.status.not_in(FINISHED))
        if model is RoutePlan:
            query = query.where(RoutePlan.created_at > func.now() - PLAN_WINDOW)
    count = await db.scalar(query)
    if (count or 0) + adding > limit:
        _reached(limit, noun)


async def check_optimizations(db: AsyncSession, ctx: WorkspaceContext, settings: Settings) -> None:
    """Room for one more optimization run: per sandbox lifetime, or per day for real ones."""
    query = (
        select(func.count())
        .select_from(OptimizationJob)
        .where(OptimizationJob.workspace_id == ctx.workspace.id)
    )
    if ctx.workspace.demo_expires_at is not None:
        limit, noun = settings.demo_max_optimizations, "optimization runs"
    else:
        limit, noun = settings.max_optimizations_per_day, "optimization runs today"
        query = query.where(OptimizationJob.created_at > func.now() - timedelta(days=1))
    if (await db.scalar(query) or 0) >= limit:
        _reached(limit, noun)


def _reached(limit: int, noun: str) -> None:
    raise AppError(
        409,
        "WORKSPACE_LIMIT_REACHED",
        f"This workspace has reached its limit of {limit} {noun}.",
        details={"limit": limit},
    )
