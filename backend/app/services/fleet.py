"""Depots, drivers and vehicles.

All lookups are scoped by workspace and ignore soft-deleted rows. Deleting is soft
because historical route plans will keep pointing at these records.
"""

from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppError, conflict, not_found
from app.db.base import new_id
from app.domain import GeoSource
from app.models import Driver, Vehicle, Warehouse, WorkspaceMember
from app.permissions import Role
from app.repositories import activity
from app.schemas.fleet import (
    DriverIn,
    DriverUpdate,
    VehicleIn,
    VehicleUpdate,
    WarehouseIn,
    WarehouseUpdate,
)
from app.services.context import WorkspaceContext


def _now() -> datetime:
    return datetime.now(UTC)


async def list_active[Model: (Warehouse, Driver, Vehicle)](
    db: AsyncSession, model: type[Model], workspace_id: UUID
) -> list[Model]:
    rows = await db.scalars(
        select(model)
        .where(model.workspace_id == workspace_id, model.deleted_at.is_(None))
        .order_by(model.name, model.id)
    )
    return list(rows)


async def get_active[Model: (Warehouse, Driver, Vehicle)](
    db: AsyncSession, model: type[Model], workspace_id: UUID, item_id: UUID, label: str
) -> Model:
    item = await db.scalar(
        select(model).where(
            model.id == item_id, model.workspace_id == workspace_id, model.deleted_at.is_(None)
        )
    )
    if item is None:
        raise not_found(label)
    return item


def _log(ctx: WorkspaceContext, db: AsyncSession, action: str, kind: str, item_id: UUID) -> None:
    activity.record(
        db,
        workspace_id=ctx.workspace.id,
        actor_user_id=ctx.user.id,
        action=f"{kind}.{action}",
        resource_type=kind,
        resource_id=item_id,
    )


def _apply(item: Any, changes: dict[str, Any]) -> None:
    for field, value in changes.items():
        setattr(item, field, value)


# --- warehouses --------------------------------------------------------------------


async def create_warehouse(db: AsyncSession, ctx: WorkspaceContext, data: WarehouseIn) -> Warehouse:
    has_default = await db.scalar(
        select(Warehouse.id).where(
            Warehouse.workspace_id == ctx.workspace.id,
            Warehouse.is_default.is_(True),
            Warehouse.deleted_at.is_(None),
        )
    )
    warehouse = Warehouse(
        id=new_id(),
        workspace_id=ctx.workspace.id,
        is_default=has_default is None,
        geocode_source=GeoSource.MANUAL if data.lat is not None else None,
        **data.model_dump(),
    )
    db.add(warehouse)
    _log(ctx, db, "created", "warehouse", warehouse.id)
    await db.commit()
    await db.refresh(warehouse)
    return warehouse


async def update_warehouse(
    db: AsyncSession, ctx: WorkspaceContext, warehouse_id: UUID, data: WarehouseUpdate
) -> Warehouse:
    warehouse = await get_active(db, Warehouse, ctx.workspace.id, warehouse_id, "Warehouse")
    changes = data.model_dump(exclude_unset=True)
    if "lat" in changes:
        changes["geocode_source"] = GeoSource.MANUAL if changes["lat"] is not None else None
    _apply(warehouse, changes)
    _log(ctx, db, "updated", "warehouse", warehouse.id)
    await db.commit()
    await db.refresh(warehouse)
    return warehouse


async def set_default_warehouse(
    db: AsyncSession, ctx: WorkspaceContext, warehouse_id: UUID
) -> Warehouse:
    warehouse = await get_active(db, Warehouse, ctx.workspace.id, warehouse_id, "Warehouse")
    await db.execute(
        update(Warehouse)
        .where(Warehouse.workspace_id == ctx.workspace.id, Warehouse.is_default.is_(True))
        .values(is_default=False)
    )
    warehouse.is_default = True
    _log(ctx, db, "set_default", "warehouse", warehouse.id)
    await db.commit()
    await db.refresh(warehouse)
    return warehouse


async def delete_warehouse(db: AsyncSession, ctx: WorkspaceContext, warehouse_id: UUID) -> None:
    warehouse = await get_active(db, Warehouse, ctx.workspace.id, warehouse_id, "Warehouse")
    warehouse.deleted_at = _now()
    warehouse.is_default = False
    _log(ctx, db, "deleted", "warehouse", warehouse.id)
    await db.commit()


# --- drivers -----------------------------------------------------------------------


async def _check_driver_account(db: AsyncSession, workspace_id: UUID, user_id: UUID) -> None:
    """A driver record may link only to a member of this workspace with the Driver role."""
    role = await db.scalar(
        select(WorkspaceMember.role).where(
            WorkspaceMember.workspace_id == workspace_id, WorkspaceMember.user_id == user_id
        )
    )
    if role != Role.DRIVER:
        raise AppError(
            422,
            "NOT_A_DRIVER_MEMBER",
            "Link a member of this workspace who has the Driver role.",
        )


async def _commit_driver(db: AsyncSession) -> None:
    try:
        await db.commit()
    except IntegrityError as exc:
        await db.rollback()
        if "uq_drivers_user" in str(exc.orig):
            raise conflict(
                "DRIVER_ACCOUNT_TAKEN", "That account is already linked to another driver."
            ) from None
        raise


async def create_driver(db: AsyncSession, ctx: WorkspaceContext, data: DriverIn) -> Driver:
    if data.user_id is not None:
        await _check_driver_account(db, ctx.workspace.id, data.user_id)
    driver = Driver(id=new_id(), workspace_id=ctx.workspace.id, **data.model_dump())
    db.add(driver)
    _log(ctx, db, "created", "driver", driver.id)
    await _commit_driver(db)
    await db.refresh(driver)
    return driver


async def update_driver(
    db: AsyncSession, ctx: WorkspaceContext, driver_id: UUID, data: DriverUpdate
) -> Driver:
    driver = await get_active(db, Driver, ctx.workspace.id, driver_id, "Driver")
    changes = data.model_dump(exclude_unset=True)
    if changes.get("user_id") is not None:
        await _check_driver_account(db, ctx.workspace.id, changes["user_id"])
    _apply(driver, changes)
    _log(ctx, db, "updated", "driver", driver.id)
    await _commit_driver(db)
    await db.refresh(driver)
    return driver


async def delete_driver(db: AsyncSession, ctx: WorkspaceContext, driver_id: UUID) -> None:
    driver = await get_active(db, Driver, ctx.workspace.id, driver_id, "Driver")
    driver.deleted_at = _now()
    # A deleted driver must not stay assigned to a vehicle.
    await db.execute(
        update(Vehicle)
        .where(Vehicle.workspace_id == ctx.workspace.id, Vehicle.driver_id == driver.id)
        .values(driver_id=None)
    )
    _log(ctx, db, "deleted", "driver", driver.id)
    await db.commit()


# --- vehicles ----------------------------------------------------------------------


async def _check_driver(db: AsyncSession, workspace_id: UUID, driver_id: UUID | None) -> None:
    if driver_id is None:
        return
    found = await db.scalar(
        select(Driver.id).where(
            Driver.id == driver_id, Driver.workspace_id == workspace_id, Driver.deleted_at.is_(None)
        )
    )
    if found is None:
        raise AppError(
            422, "DRIVER_NOT_FOUND", "That driver isn't in this workspace.", {"field": "driver_id"}
        )


async def _commit_vehicle(db: AsyncSession) -> None:
    try:
        await db.commit()
    except IntegrityError as exc:
        await db.rollback()
        if "uq_vehicles_code" in str(exc.orig):
            raise conflict(
                "VEHICLE_CODE_TAKEN", "Another vehicle in this workspace already uses that code."
            ) from exc
        raise


async def create_vehicle(db: AsyncSession, ctx: WorkspaceContext, data: VehicleIn) -> Vehicle:
    await _check_driver(db, ctx.workspace.id, data.driver_id)
    vehicle = Vehicle(id=new_id(), workspace_id=ctx.workspace.id, **data.model_dump())
    db.add(vehicle)
    _log(ctx, db, "created", "vehicle", vehicle.id)
    await _commit_vehicle(db)
    await db.refresh(vehicle)
    return vehicle


async def update_vehicle(
    db: AsyncSession, ctx: WorkspaceContext, vehicle_id: UUID, data: VehicleUpdate
) -> Vehicle:
    vehicle = await get_active(db, Vehicle, ctx.workspace.id, vehicle_id, "Vehicle")
    changes = data.model_dump(exclude_unset=True)
    if "driver_id" in changes:
        await _check_driver(db, ctx.workspace.id, changes["driver_id"])
    _apply(vehicle, changes)
    _log(ctx, db, "updated", "vehicle", vehicle.id)
    await _commit_vehicle(db)
    await db.refresh(vehicle)
    return vehicle


async def delete_vehicle(db: AsyncSession, ctx: WorkspaceContext, vehicle_id: UUID) -> None:
    vehicle = await get_active(db, Vehicle, ctx.workspace.id, vehicle_id, "Vehicle")
    vehicle.deleted_at = _now()
    _log(ctx, db, "deleted", "vehicle", vehicle.id)
    await db.commit()
