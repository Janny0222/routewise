from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, StringConstraints

from app.api.deps import DbDep, SettingsDep, require
from app.core.rate_limit import FixedWindowLimiter, rate_limit
from app.integrations.geocoding.base import GeocodingProvider, Precision
from app.permissions import Permission
from app.schemas.delivery import DeliveryOut
from app.services.context import WorkspaceContext
from app.services.geocoding import GeocodingGateway, locate_delivery

router = APIRouter(prefix="/workspaces/{workspace_id}", tags=["geocoding"])


class GeocodeIn(BaseModel):
    query: Annotated[str, StringConstraints(strip_whitespace=True, min_length=3, max_length=300)]


class CandidateOut(BaseModel):
    label: str
    lat: float
    lng: float
    confidence: float
    precision: Precision
    provider: str


class GeocodeOut(BaseModel):
    # No "cached" flag: the cache is shared, so it would reveal what other
    # workspaces have looked up.
    candidates: list[CandidateOut]


class LocateOut(BaseModel):
    delivery: DeliveryOut
    candidates: list[CandidateOut]


async def _limit(request: Request, workspace_id: UUID) -> None:
    # Per workspace: one busy team can't starve the shared (1 req/s) geocoder.
    limiter: FixedWindowLimiter = request.app.state.limiters["geocode"]

    async def key(_: Request) -> str:
        return str(workspace_id)

    await rate_limit(limiter, key)(request)


# Geocoding spends a shared daily budget, so it needs write access.
GeocodeCtx = Annotated[WorkspaceContext, Depends(require(Permission.RESOURCES_WRITE))]


def get_gateway(request: Request, db: DbDep, settings: SettingsDep) -> GeocodingGateway:
    provider: GeocodingProvider = request.app.state.geocoder
    return GeocodingGateway(db, provider, settings)


GatewayDep = Annotated[GeocodingGateway, Depends(get_gateway)]


def _candidates(items: list[Any]) -> list[CandidateOut]:
    return [CandidateOut(**c.to_json()) for c in items]


@router.post("/geocode", response_model=GeocodeOut, dependencies=[Depends(_limit)])
async def geocode(data: GeocodeIn, ctx: GeocodeCtx, gateway: GatewayDep) -> GeocodeOut:
    result = await gateway.search(ctx.workspace.id, data.query)
    return GeocodeOut(candidates=_candidates(result.candidates))


@router.post(
    "/deliveries/{delivery_id}/locate", response_model=LocateOut, dependencies=[Depends(_limit)]
)
async def locate(delivery_id: UUID, ctx: GeocodeCtx, gateway: GatewayDep, db: DbDep) -> LocateOut:
    delivery, candidates = await locate_delivery(db, ctx, gateway, delivery_id)
    return LocateOut(
        delivery=DeliveryOut.model_validate(delivery), candidates=_candidates(candidates)
    )
