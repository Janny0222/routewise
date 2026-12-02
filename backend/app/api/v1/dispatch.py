from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends
from pydantic import BaseModel, StringConstraints

from app.api.deps import DbDep, require
from app.models import Delivery
from app.permissions import Permission
from app.schemas.delivery import DeliveryOut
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
    plan = await route_plans.get_plan(db, ctx, plan_id)
    plan = await dispatch.publish(
        db, ctx, plan, data.plan_date, [(a.vehicle_id, a.driver_id) for a in data.assignments]
    )
    return await route_plans.plan_out(db, plan)


@router.post("/route-plans/{plan_id}/unpublish", response_model=PlanOut)
async def unpublish(plan_id: UUID, ctx: PlanCtx, db: DbDep) -> PlanOut:
    plan = await dispatch.unpublish(db, ctx, await route_plans.get_plan(db, ctx, plan_id))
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
