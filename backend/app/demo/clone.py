"""Clone the demo template into a visitor's private sandbox, in one transaction.

Every row gets a fresh id and every reference is remapped, so nothing in a sandbox
points into the template. All dates and timestamps move by the same number of days,
so the sample week always ends yesterday and the morning run is today — in the
workspace's own time zone, not UTC.
"""

from datetime import date, datetime, timedelta
from typing import Any
from uuid import UUID
from zoneinfo import ZoneInfo

from sqlalchemy import Date, DateTime, Table, func, insert, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppError
from app.db.base import new_id
from app.demo import seed
from app.models import (
    Delivery,
    DeliveryStatusHistory,
    Driver,
    OptimizationJob,
    OptimizedRoute,
    RoutePlan,
    RoutePlanDelivery,
    RoutePlanVehicle,
    RouteStop,
    UnassignedDelivery,
    User,
    Vehicle,
    Warehouse,
    Workspace,
    WorkspaceMember,
    WorkspaceSettings,
)
from app.permissions import Role

#: Copy order respects the foreign keys (parents first).
ORDER: tuple[type[Any], ...] = (
    WorkspaceSettings,
    Warehouse,
    Driver,
    Vehicle,
    Delivery,
    DeliveryStatusHistory,
    RoutePlan,
    RoutePlanDelivery,
    RoutePlanVehicle,
    OptimizationJob,
    OptimizedRoute,
    RouteStop,
    UnassignedDelivery,
)
#: Tables whose own `id` is remapped, and which columns refer to them.
WITH_IDS: tuple[type[Any], ...] = (
    Warehouse,
    Driver,
    Vehicle,
    Delivery,
    DeliveryStatusHistory,
    RoutePlan,
    OptimizationJob,
    OptimizedRoute,
    RouteStop,
)
REFS: dict[str, type[Any]] = {
    "warehouse_id": Warehouse,
    "driver_id": Driver,
    "vehicle_id": Vehicle,
    "delivery_id": Delivery,
    "route_plan_id": RoutePlan,
    "published_job_id": OptimizationJob,
    "job_id": OptimizationJob,
    "route_id": OptimizedRoute,
}
#: Who a sandbox's recorded actions belong to.
OWNER_COLUMNS = ("created_by", "published_by", "actor_user_id")
DRIVER_COLUMNS = ("completed_by",)


def _now() -> datetime:
    return datetime.now(ZoneInfo("UTC"))


async def ready_template(db: AsyncSession) -> Workspace | None:
    template: Workspace | None = await db.scalar(
        select(Workspace).where(
            Workspace.demo_template_version == seed.DEMO_SEED_VERSION,
            Workspace.demo_ready_at.is_not(None),
        )
    )
    return template


async def _build_day(db: AsyncSession, template_id: UUID) -> date:
    """The template's "today": its morning run is the latest plan."""
    day: date | None = await db.scalar(
        select(func.max(RoutePlan.plan_date)).where(RoutePlan.workspace_id == template_id)
    )
    if day is None:
        raise AppError(503, "DEMO_PREPARING", "The demo company is being prepared.")
    return day


async def clone_sandbox(
    db: AsyncSession,
    template: Workspace,
    owner: User,
    driver_user: User,
    ttl: timedelta,
) -> Workspace:
    """Copy `template` into a new workspace owned by `owner` (caller commits)."""
    now = _now()
    today = now.astimezone(ZoneInfo(template.timezone)).date()
    shift = timedelta(days=(today - await _build_day(db, template.id)).days)

    sandbox = Workspace(
        id=new_id(),
        name=template.name,
        slug=f"metroswift-demo-{new_id().hex[:12]}",
        timezone=template.timezone,
        currency=template.currency,
        distance_unit=template.distance_unit,
        created_by=owner.id,
        demo_expires_at=now + ttl,
    )
    db.add(sandbox)
    await db.flush()
    db.add_all(
        [
            WorkspaceMember(workspace_id=sandbox.id, user_id=owner.id, role=Role.OWNER),
            WorkspaceMember(workspace_id=sandbox.id, user_id=driver_user.id, role=Role.DRIVER),
        ]
    )

    ids: dict[type[Any], dict[UUID, UUID]] = {}
    for model in WITH_IDS:
        old_ids = await db.scalars(select(model.id).where(model.workspace_id == template.id))
        ids[model] = {old: new_id() for old in old_ids}
    linked_driver = await db.scalar(
        select(Driver.id)
        .where(Driver.workspace_id == template.id, Driver.name == seed.DRIVERS[0])
        .limit(1)
    )

    for model in ORDER:
        table: Table = model.__table__
        rows = (
            (await db.execute(select(table).where(table.c.workspace_id == template.id)))
            .mappings()
            .all()
        )
        if not rows:
            continue
        copies = []
        for row in rows:
            copy = dict(row)
            copy["workspace_id"] = sandbox.id
            if model in ids:
                if model is Driver:
                    copy["user_id"] = driver_user.id if row["id"] == linked_driver else None
                copy["id"] = ids[model][row["id"]]
            for column, target in REFS.items():
                if column in copy and copy[column] is not None:
                    copy[column] = ids[target][copy[column]]
            for column in OWNER_COLUMNS:
                if column in copy and copy[column] is not None:
                    copy[column] = owner.id
            for column in DRIVER_COLUMNS:
                if column in copy and copy[column] is not None:
                    copy[column] = driver_user.id
            for col in table.c:
                value = copy.get(col.name)
                if value is not None and isinstance(col.type, DateTime | Date):
                    copy[col.name] = value + shift
            copies.append(copy)
        await db.execute(insert(table), copies)
    return sandbox
