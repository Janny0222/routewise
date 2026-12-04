"""Per-workspace row caps, so one workspace can't fill the free-tier database.

Demo sandboxes get small caps (anyone can open one with a click); real workspaces get
generous ones. Soft-deleted rows count too: they still take space.
"""

from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.errors import AppError
from app.models import Delivery, Driver, RoutePlan, Vehicle, Warehouse
from app.services.context import WorkspaceContext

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
    limit: int = getattr(settings, demo if ctx.workspace.demo_expires_at else real)
    count = await db.scalar(
        select(func.count()).select_from(model).where(model.workspace_id == ctx.workspace.id)
    )
    if (count or 0) + adding > limit:
        raise AppError(
            409,
            "WORKSPACE_LIMIT_REACHED",
            f"This workspace has reached its limit of {limit} {noun}.",
            details={"limit": limit},
        )
