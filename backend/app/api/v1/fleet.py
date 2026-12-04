from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Response, status

from app.api.deps import DbDep, SettingsDep, require
from app.models import Driver, Vehicle, Warehouse
from app.permissions import Permission
from app.schemas.fleet import (
    DriverIn,
    DriverOut,
    DriverUpdate,
    VehicleIn,
    VehicleOut,
    VehicleUpdate,
    WarehouseIn,
    WarehouseOut,
    WarehouseUpdate,
)
from app.services import fleet, quotas
from app.services.context import WorkspaceContext

router = APIRouter(prefix="/workspaces/{workspace_id}", tags=["fleet"])

ReadCtx = Annotated[WorkspaceContext, Depends(require(Permission.RESOURCES_READ))]
WriteCtx = Annotated[WorkspaceContext, Depends(require(Permission.RESOURCES_WRITE))]
NoContent = status.HTTP_204_NO_CONTENT


# --- warehouses --------------------------------------------------------------------


@router.get("/warehouses", response_model=list[WarehouseOut])
async def list_warehouses(ctx: ReadCtx, db: DbDep) -> list[Warehouse]:
    return await fleet.list_active(db, Warehouse, ctx.workspace.id)


@router.post("/warehouses", status_code=status.HTTP_201_CREATED, response_model=WarehouseOut)
async def create_warehouse(
    data: WarehouseIn, ctx: WriteCtx, db: DbDep, settings: SettingsDep
) -> Warehouse:
    await quotas.check(db, ctx, settings, Warehouse)
    return await fleet.create_warehouse(db, ctx, data)


@router.get("/warehouses/{warehouse_id}", response_model=WarehouseOut)
async def get_warehouse(warehouse_id: UUID, ctx: ReadCtx, db: DbDep) -> Warehouse:
    return await fleet.get_active(db, Warehouse, ctx.workspace.id, warehouse_id, "Warehouse")


@router.patch("/warehouses/{warehouse_id}", response_model=WarehouseOut)
async def update_warehouse(
    warehouse_id: UUID, data: WarehouseUpdate, ctx: WriteCtx, db: DbDep
) -> Warehouse:
    return await fleet.update_warehouse(db, ctx, warehouse_id, data)


@router.post("/warehouses/{warehouse_id}/set-default", response_model=WarehouseOut)
async def set_default_warehouse(warehouse_id: UUID, ctx: WriteCtx, db: DbDep) -> Warehouse:
    return await fleet.set_default_warehouse(db, ctx, warehouse_id)


@router.delete("/warehouses/{warehouse_id}", status_code=NoContent)
async def delete_warehouse(warehouse_id: UUID, ctx: WriteCtx, db: DbDep) -> Response:
    await fleet.delete_warehouse(db, ctx, warehouse_id)
    return Response(status_code=NoContent)


# --- drivers -----------------------------------------------------------------------


@router.get("/drivers", response_model=list[DriverOut])
async def list_drivers(ctx: ReadCtx, db: DbDep) -> list[Driver]:
    return await fleet.list_active(db, Driver, ctx.workspace.id)


@router.post("/drivers", status_code=status.HTTP_201_CREATED, response_model=DriverOut)
async def create_driver(data: DriverIn, ctx: WriteCtx, db: DbDep, settings: SettingsDep) -> Driver:
    await quotas.check(db, ctx, settings, Driver)
    return await fleet.create_driver(db, ctx, data)


@router.get("/drivers/{driver_id}", response_model=DriverOut)
async def get_driver(driver_id: UUID, ctx: ReadCtx, db: DbDep) -> Driver:
    return await fleet.get_active(db, Driver, ctx.workspace.id, driver_id, "Driver")


@router.patch("/drivers/{driver_id}", response_model=DriverOut)
async def update_driver(driver_id: UUID, data: DriverUpdate, ctx: WriteCtx, db: DbDep) -> Driver:
    return await fleet.update_driver(db, ctx, driver_id, data)


@router.delete("/drivers/{driver_id}", status_code=NoContent)
async def delete_driver(driver_id: UUID, ctx: WriteCtx, db: DbDep) -> Response:
    await fleet.delete_driver(db, ctx, driver_id)
    return Response(status_code=NoContent)


# --- vehicles ----------------------------------------------------------------------


@router.get("/vehicles", response_model=list[VehicleOut])
async def list_vehicles(ctx: ReadCtx, db: DbDep) -> list[Vehicle]:
    return await fleet.list_active(db, Vehicle, ctx.workspace.id)


@router.post("/vehicles", status_code=status.HTTP_201_CREATED, response_model=VehicleOut)
async def create_vehicle(
    data: VehicleIn, ctx: WriteCtx, db: DbDep, settings: SettingsDep
) -> Vehicle:
    await quotas.check(db, ctx, settings, Vehicle)
    return await fleet.create_vehicle(db, ctx, data)


@router.get("/vehicles/{vehicle_id}", response_model=VehicleOut)
async def get_vehicle(vehicle_id: UUID, ctx: ReadCtx, db: DbDep) -> Vehicle:
    return await fleet.get_active(db, Vehicle, ctx.workspace.id, vehicle_id, "Vehicle")


@router.patch("/vehicles/{vehicle_id}", response_model=VehicleOut)
async def update_vehicle(
    vehicle_id: UUID, data: VehicleUpdate, ctx: WriteCtx, db: DbDep
) -> Vehicle:
    return await fleet.update_vehicle(db, ctx, vehicle_id, data)


@router.delete("/vehicles/{vehicle_id}", status_code=NoContent)
async def delete_vehicle(vehicle_id: UUID, ctx: WriteCtx, db: DbDep) -> Response:
    await fleet.delete_vehicle(db, ctx, vehicle_id)
    return Response(status_code=NoContent)
