from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, status

from app.api.deps import DbDep, SettingsDep, require
from app.models import RoutePlan
from app.permissions import Permission
from app.schemas.route_plans import PlanIn, PlanOut, PlanPatch, ResultsOut
from app.services import quotas, route_plans
from app.services.context import WorkspaceContext

router = APIRouter(prefix="/workspaces/{workspace_id}/route-plans", tags=["route plans"])

ReadCtx = Annotated[WorkspaceContext, Depends(require(Permission.RESOURCES_READ))]
PlanCtx = Annotated[WorkspaceContext, Depends(require(Permission.PLANS_WRITE))]


@router.get("", response_model=list[PlanOut])
async def list_plans(ctx: ReadCtx, db: DbDep) -> list[PlanOut]:
    return [await route_plans.plan_out(db, p) for p in await route_plans.list_plans(db, ctx)]


@router.post("", status_code=status.HTTP_201_CREATED, response_model=PlanOut)
async def create_plan(data: PlanIn, ctx: PlanCtx, db: DbDep, settings: SettingsDep) -> PlanOut:
    await quotas.check(db, ctx, settings, RoutePlan)
    plan = await route_plans.create_plan(db, ctx, settings, data)
    return await route_plans.plan_out(db, plan)


@router.get("/{plan_id}", response_model=PlanOut)
async def get_plan(plan_id: UUID, ctx: ReadCtx, db: DbDep) -> PlanOut:
    return await route_plans.plan_out(db, await route_plans.get_plan(db, ctx, plan_id))


@router.patch("/{plan_id}", response_model=PlanOut)
async def update_plan(
    plan_id: UUID, data: PlanPatch, ctx: PlanCtx, db: DbDep, settings: SettingsDep
) -> PlanOut:
    plan = await route_plans.get_plan(db, ctx, plan_id, lock=True)
    plan = await route_plans.update_plan(db, ctx, settings, plan, data)
    return await route_plans.plan_out(db, plan)


@router.get("/{plan_id}/results", response_model=ResultsOut)
async def get_results(plan_id: UUID, ctx: ReadCtx, db: DbDep) -> ResultsOut:
    return await route_plans.get_results(db, await route_plans.get_plan(db, ctx, plan_id))
