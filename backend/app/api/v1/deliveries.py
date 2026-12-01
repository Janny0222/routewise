from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Response, status

from app.api.deps import DbDep, PageDep, require
from app.domain import DeliveryStatus, LocationStatus, Priority
from app.models import Delivery, DeliveryStatusHistory
from app.permissions import Permission
from app.schemas.common import Page
from app.schemas.delivery import (
    CancelIn,
    DeliveryIn,
    DeliveryOut,
    DeliverySort,
    DeliverySummary,
    DeliveryUpdate,
    LocationIn,
    StatusHistoryOut,
)
from app.services import deliveries as service
from app.services.context import WorkspaceContext

router = APIRouter(prefix="/workspaces/{workspace_id}/deliveries", tags=["deliveries"])

ReadCtx = Annotated[WorkspaceContext, Depends(require(Permission.RESOURCES_READ))]
WriteCtx = Annotated[WorkspaceContext, Depends(require(Permission.RESOURCES_WRITE))]


@router.get("", response_model=Page[DeliveryOut])
async def list_deliveries(
    ctx: ReadCtx,
    db: DbDep,
    paging: PageDep,
    status_: Annotated[list[DeliveryStatus] | None, Query(alias="status")] = None,
    priority: Annotated[list[Priority] | None, Query()] = None,
    location_status: Annotated[list[LocationStatus] | None, Query()] = None,
    q: Annotated[str | None, Query(max_length=100)] = None,
    sort: DeliverySort = "-created_at",
) -> Page[DeliveryOut]:
    rows, total = await service.list_deliveries(
        db,
        ctx.workspace.id,
        status=status_,
        priority=priority,
        location_status=location_status,
        q=q,
        sort=sort,
        offset=paging.offset,
        limit=paging.page_size,
    )
    return Page(
        items=[DeliveryOut.model_validate(d) for d in rows],
        page=paging.page,
        page_size=paging.page_size,
        total=total,
    )


@router.get("/summary", response_model=DeliverySummary)
async def delivery_summary(ctx: ReadCtx, db: DbDep) -> DeliverySummary:
    return DeliverySummary(**await service.summary(db, ctx.workspace.id))


@router.post("", status_code=status.HTTP_201_CREATED, response_model=DeliveryOut)
async def create_delivery(data: DeliveryIn, ctx: WriteCtx, db: DbDep) -> Delivery:
    return await service.create_delivery(db, ctx, data)


@router.get("/{delivery_id}", response_model=DeliveryOut)
async def get_delivery(delivery_id: UUID, ctx: ReadCtx, db: DbDep) -> Delivery:
    return await service.get_delivery(db, ctx.workspace.id, delivery_id)


@router.patch("/{delivery_id}", response_model=DeliveryOut)
async def update_delivery(
    delivery_id: UUID, data: DeliveryUpdate, ctx: WriteCtx, db: DbDep
) -> Delivery:
    return await service.update_delivery(db, ctx, delivery_id, data)


@router.put("/{delivery_id}/location", response_model=DeliveryOut)
async def set_location(delivery_id: UUID, data: LocationIn, ctx: WriteCtx, db: DbDep) -> Delivery:
    return await service.set_location(db, ctx, delivery_id, data)


@router.post("/{delivery_id}/cancel", response_model=DeliveryOut)
async def cancel_delivery(delivery_id: UUID, data: CancelIn, ctx: WriteCtx, db: DbDep) -> Delivery:
    return await service.cancel_delivery(db, ctx, delivery_id, data.reason)


@router.delete("/{delivery_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_delivery(delivery_id: UUID, ctx: WriteCtx, db: DbDep) -> Response:
    await service.delete_delivery(db, ctx, delivery_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/{delivery_id}/history", response_model=list[StatusHistoryOut])
async def delivery_history(
    delivery_id: UUID, ctx: ReadCtx, db: DbDep
) -> list[DeliveryStatusHistory]:
    return await service.history(db, ctx.workspace.id, delivery_id)
