from datetime import date
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, StringConstraints

from app.api.deps import DbDep, require
from app.domain import StopStatus
from app.models import Delivery
from app.permissions import Permission
from app.schemas.delivery import DeliveryOut
from app.schemas.dispatch import DriverRouteOut, StopStatusIn
from app.schemas.route_plans import AssignIn, PlanOut, PublishIn
from app.services import dispatch, route_plans
from app.services.context import WorkspaceContext

router = APIRouter(prefix="/workspaces/{workspace_id}", tags=["dispatch"])

PlanCtx = Annotated[WorkspaceContext, Depends(require(Permission.PLANS_WRITE))]
WriteCtx = Annotated[WorkspaceContext, Depends(require(Permission.RESOURCES_WRITE))]


class ReturnIn(BaseModel):
    reason: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=300)]


@router.post("/route-plans/{plan_id}/publish", response_model=PlanOut)
async def publish(plan_id: UUID, data: PublishIn, ctx: PlanCtx, db: DbDep) -> PlanOut:
    plan = await route_plans.get_plan(db, ctx, plan_id, lock=True)
    plan = await dispatch.publish(
        db, ctx, plan, data.plan_date, [(a.vehicle_id, a.driver_id) for a in data.assignments]
    )
    return await route_plans.plan_out(db, plan)


@router.post("/route-plans/{plan_id}/unpublish", response_model=PlanOut)
async def unpublish(plan_id: UUID, ctx: PlanCtx, db: DbDep) -> PlanOut:
    plan = await dispatch.unpublish(
        db, ctx, await route_plans.get_plan(db, ctx, plan_id, lock=True)
    )
    return await route_plans.plan_out(db, plan)


@router.post("/routes/{route_id}/assign", status_code=200)
async def assign(route_id: UUID, data: AssignIn, ctx: PlanCtx, db: DbDep) -> dict[str, str]:
    route = await dispatch.assign(db, ctx, route_id, data.driver_id)
    return {"route_id": str(route.id), "driver_id": str(route.driver_id)}


@router.post("/deliveries/{delivery_id}/return-to-pending", response_model=DeliveryOut)
async def return_to_pending(
    delivery_id: UUID, data: ReturnIn, ctx: WriteCtx, db: DbDep
) -> Delivery:
    return await dispatch.return_to_pending(db, ctx, delivery_id, data.reason)


RouteCtx = Annotated[WorkspaceContext, Depends(require(Permission.ROUTES_OWN))]


@router.get("/me/routes", response_model=list[DriverRouteOut])
async def my_routes(
    on: Annotated[date, Query(alias="date")], ctx: RouteCtx, db: DbDep
) -> list[DriverRouteOut]:
    """The caller's dispatched routes for a date (the client sends today in the workspace tz)."""
    return await dispatch.my_routes(db, ctx, on)


@router.get("/routes/{route_id}", response_model=DriverRouteOut)
async def get_route(route_id: UUID, ctx: RouteCtx, db: DbDep) -> DriverRouteOut:
    route, plan = await dispatch.route_for(db, ctx, route_id)
    return await dispatch.route_out(db, route, plan)


@router.post("/routes/{route_id}/start", response_model=DriverRouteOut)
async def start_route(route_id: UUID, ctx: RouteCtx, db: DbDep) -> DriverRouteOut:
    return await dispatch.start_route(db, ctx, route_id)


@router.post("/route-stops/{stop_id}/status", response_model=DriverRouteOut)
async def set_stop_status(
    stop_id: UUID, data: StopStatusIn, ctx: RouteCtx, db: DbDep
) -> DriverRouteOut:
    return await dispatch.set_stop_status(
        db, ctx, stop_id, StopStatus(data.status), data.reason, data.note
    )
