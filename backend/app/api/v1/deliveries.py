from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Response, UploadFile, status
from pydantic import BaseModel

from app.api.deps import DbDep, PageDep, SettingsDep, require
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
from app.services import csv_import, quotas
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


# --- CSV (declared before /{delivery_id} so these paths are not read as IDs) ----------


class CsvRowOut(BaseModel):
    row: int
    values: dict[str, str]
    errors: dict[str, str]


class CsvPreviewOut(BaseModel):
    rows: list[CsvRowOut]
    valid: int
    invalid: int


class CsvImportOut(BaseModel):
    rows: list[CsvRowOut]
    created: int
    skipped: int


@router.get("/csv-template", response_class=Response)
async def csv_template(ctx: ReadCtx) -> Response:
    return Response(
        content=csv_import.TEMPLATE.encode("utf-8-sig"),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="routewise-deliveries-template.csv"'},
    )


@router.post("/import/preview", response_model=CsvPreviewOut)
async def import_preview(file: UploadFile, ctx: WriteCtx, db: DbDep) -> CsvPreviewOut:
    results = await csv_import.validate(db, ctx, await file.read(csv_import.MAX_BYTES + 1))
    invalid = sum(1 for r in results if r.errors)
    return CsvPreviewOut(
        rows=[CsvRowOut(**r.to_json()) for r in results],
        valid=len(results) - invalid,
        invalid=invalid,
    )


@router.post("/import", response_model=CsvImportOut)
async def import_deliveries(
    file: UploadFile, ctx: WriteCtx, db: DbDep, settings: SettingsDep
) -> CsvImportOut:
    results = await csv_import.validate(db, ctx, await file.read(csv_import.MAX_BYTES + 1))
    valid = sum(1 for r in results if not r.errors and r.parsed is not None)
    await quotas.check(db, ctx, settings, Delivery, adding=valid)
    created = await csv_import.import_rows(db, ctx, results)
    return CsvImportOut(
        rows=[CsvRowOut(**r.to_json()) for r in results],
        created=created,
        skipped=len(results) - created,
    )


@router.post("", status_code=status.HTTP_201_CREATED, response_model=DeliveryOut)
async def create_delivery(
    data: DeliveryIn, ctx: WriteCtx, db: DbDep, settings: SettingsDep
) -> Delivery:
    await quotas.check(db, ctx, settings, Delivery)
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
