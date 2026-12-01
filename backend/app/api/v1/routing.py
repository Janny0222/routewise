from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field

from app.api.deps import DbDep, SettingsDep, require
from app.integrations.routing.base import RoutingProvider
from app.permissions import Permission
from app.services import planner_routing
from app.services.context import WorkspaceContext
from app.services.routing import RoutingGateway

router = APIRouter(prefix="/workspaces/{workspace_id}/routing", tags=["routing"])

# Road routing spends a shared daily budget: planners only.
PlanCtx = Annotated[WorkspaceContext, Depends(require(Permission.PLANS_WRITE))]


class StopsIn(BaseModel):
    warehouse_id: UUID
    delivery_ids: Annotated[list[UUID], Field(min_length=1, max_length=100)]


class PreviewIn(StopsIn):
    return_to_depot: bool = True


class StopAccess(BaseModel):
    delivery_id: UUID
    from_depot_m: int | None
    from_depot_s: int | None
    to_depot_m: int | None
    to_depot_s: int | None
    reachable: bool
    issue: str | None


class AccessOut(BaseModel):
    #: True when distances are straight-line estimates, not road data.
    estimated: bool
    stops: list[StopAccess]
    unreachable_count: int


class LineString(BaseModel):
    type: str = "LineString"
    coordinates: list[list[float]]


class Leg(BaseModel):
    distance_m: int
    duration_s: int


class PreviewOut(BaseModel):
    estimated: bool
    distance_m: int
    duration_s: int
    geometry: LineString
    legs: list[Leg]


def get_routing(request: Request, db: DbDep, settings: SettingsDep) -> RoutingGateway:
    provider: RoutingProvider = request.app.state.router
    return RoutingGateway(db, provider, settings)


RoutingDep = Annotated[RoutingGateway, Depends(get_routing)]


@router.post("/check", response_model=AccessOut)
async def check_access(data: StopsIn, ctx: PlanCtx, db: DbDep, gateway: RoutingDep) -> AccessOut:
    stops = await planner_routing.load_stops(db, ctx, data.warehouse_id, data.delivery_ids)
    return AccessOut(**await planner_routing.check_access(gateway, ctx, stops))


@router.post("/preview", response_model=PreviewOut)
async def preview(data: PreviewIn, ctx: PlanCtx, db: DbDep, gateway: RoutingDep) -> PreviewOut:
    stops = await planner_routing.load_stops(db, ctx, data.warehouse_id, data.delivery_ids)
    return PreviewOut(
        **await planner_routing.preview_route(gateway, ctx, stops, data.return_to_depot)
    )
