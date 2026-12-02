"""Delivery records: create, edit, locate, cancel. Planning statuses arrive in Phase 6."""

from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from sqlalchemy import ColumnElement, Select, case, func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppError, conflict, not_found
from app.db.base import new_id
from app.domain import (
    EDITABLE_DELIVERY_STATUSES,
    DeliveryStatus,
    GeoSource,
    LocationStatus,
    Priority,
)
from app.models import Delivery, DeliveryStatusHistory
from app.repositories import activity
from app.schemas.delivery import DeliveryIn, DeliverySort, DeliveryUpdate, LocationIn
from app.services.context import WorkspaceContext

# Assigned/in-transit deliveries belong to a published route: unpublish it, or record
# the stop as failed, instead of cancelling underneath the driver.
CANCELLABLE = frozenset({DeliveryStatus.PENDING, DeliveryStatus.PLANNED})


def _now() -> datetime:
    return datetime.now(UTC)


def _history(
    db: AsyncSession,
    ctx: WorkspaceContext,
    delivery: Delivery,
    from_status: DeliveryStatus | None,
    to_status: DeliveryStatus,
    reason: str | None = None,
) -> None:
    db.add(
        DeliveryStatusHistory(
            id=new_id(),
            workspace_id=ctx.workspace.id,
            delivery_id=delivery.id,
            from_status=from_status,
            to_status=to_status,
            reason=reason,
            actor_user_id=ctx.user.id,
        )
    )


async def _commit(db: AsyncSession) -> None:
    try:
        await db.commit()
    except IntegrityError as exc:
        await db.rollback()
        if "uq_deliveries_reference" in str(exc.orig):
            raise conflict(
                "DELIVERY_REFERENCE_TAKEN", "Another delivery already uses that reference."
            ) from exc
        raise


def locate_fields(lat: float | None, lng: float | None, source: GeoSource) -> dict[str, Any]:
    """Coordinates given by a person or a file count as verified."""
    if lat is None or lng is None:
        return {"lat": None, "lng": None, "location_status": LocationStatus.PENDING}
    return {
        "lat": lat,
        "lng": lng,
        "location_status": LocationStatus.VERIFIED,
        "geocode_source": source,
    }


async def get_delivery(db: AsyncSession, workspace_id: UUID, delivery_id: UUID) -> Delivery:
    delivery = await db.scalar(
        select(Delivery).where(
            Delivery.id == delivery_id,
            Delivery.workspace_id == workspace_id,
            Delivery.deleted_at.is_(None),
        )
    )
    if delivery is None:
        raise not_found("Delivery")
    return delivery


def build_delivery(
    ctx: WorkspaceContext, data: DeliveryIn, source: GeoSource = GeoSource.MANUAL
) -> Delivery:
    values = data.model_dump(exclude={"lat", "lng"})
    return Delivery(
        id=new_id(),
        workspace_id=ctx.workspace.id,
        status=DeliveryStatus.PENDING,
        **values,
        **locate_fields(data.lat, data.lng, source),
    )


async def create_delivery(db: AsyncSession, ctx: WorkspaceContext, data: DeliveryIn) -> Delivery:
    delivery = build_delivery(ctx, data)
    db.add(delivery)
    _history(db, ctx, delivery, None, DeliveryStatus.PENDING)
    activity.record(
        db,
        workspace_id=ctx.workspace.id,
        actor_user_id=ctx.user.id,
        action="delivery.created",
        resource_type="delivery",
        resource_id=delivery.id,
    )
    await _commit(db)
    await db.refresh(delivery)
    return delivery


_PRIORITY_RANK = case(
    {
        Priority.URGENT.value: 4,
        Priority.HIGH.value: 3,
        Priority.NORMAL.value: 2,
        Priority.LOW.value: 1,
    },
    value=Delivery.priority,
)
_SORTS: dict[str, tuple[ColumnElement[Any], ...]] = {
    "-created_at": (Delivery.created_at.desc(),),
    "created_at": (Delivery.created_at.asc(),),
    "reference": (Delivery.reference.asc(),),
    "-priority": (_PRIORITY_RANK.desc(), Delivery.created_at.desc()),
    "customer_name": (Delivery.customer_name.asc(),),
}


def _filtered(
    workspace_id: UUID,
    status: list[DeliveryStatus] | None,
    priority: list[Priority] | None,
    location_status: list[LocationStatus] | None,
    q: str | None,
) -> Select[Delivery]:
    stmt = select(Delivery).where(
        Delivery.workspace_id == workspace_id, Delivery.deleted_at.is_(None)
    )
    if status:
        stmt = stmt.where(Delivery.status.in_(status))
    if priority:
        stmt = stmt.where(Delivery.priority.in_(priority))
    if location_status:
        stmt = stmt.where(Delivery.location_status.in_(location_status))
    if q and q.strip():
        like = f"%{q.strip().replace('%', r'\%').replace('_', r'\_')}%"
        stmt = stmt.where(
            or_(
                Delivery.reference.ilike(like),
                Delivery.customer_name.ilike(like),
                Delivery.address.ilike(like),
            )
        )
    return stmt


async def list_deliveries(
    db: AsyncSession,
    workspace_id: UUID,
    *,
    status: list[DeliveryStatus] | None,
    priority: list[Priority] | None,
    location_status: list[LocationStatus] | None,
    q: str | None,
    sort: DeliverySort,
    offset: int,
    limit: int,
) -> tuple[list[Delivery], int]:
    stmt = _filtered(workspace_id, status, priority, location_status, q)
    total = await db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    rows = await db.scalars(stmt.order_by(*_SORTS[sort], Delivery.id).offset(offset).limit(limit))
    return list(rows), total


async def summary(db: AsyncSession, workspace_id: UUID) -> dict[str, Any]:
    base = (Delivery.workspace_id == workspace_id, Delivery.deleted_at.is_(None))
    by_status = await db.execute(
        select(Delivery.status, func.count()).where(*base).group_by(Delivery.status)
    )
    by_location = await db.execute(
        select(Delivery.location_status, func.count())
        .where(*base, Delivery.status != DeliveryStatus.CANCELLED)
        .group_by(Delivery.location_status)
    )
    status_counts = {s.value: n for s, n in by_status}
    return {
        "total": sum(status_counts.values()),
        "by_status": status_counts,
        "by_location_status": {s.value: n for s, n in by_location},
    }


def ensure_editable(delivery: Delivery) -> None:
    if delivery.status not in EDITABLE_DELIVERY_STATUSES:
        raise conflict(
            "DELIVERY_LOCKED",
            f"A {delivery.status.value.replace('_', ' ')} delivery can't be edited.",
        )


async def update_delivery(
    db: AsyncSession, ctx: WorkspaceContext, delivery_id: UUID, data: DeliveryUpdate
) -> Delivery:
    delivery = await get_delivery(db, ctx.workspace.id, delivery_id)
    ensure_editable(delivery)
    changes = data.model_dump(exclude_unset=True)

    start = changes.get("window_start", delivery.window_start)
    end = changes.get("window_end", delivery.window_end)
    if start is not None and end is not None and start >= end:
        raise AppError(422, "VALIDATION_ERROR", "The delivery window must end after it starts.")

    coords_given = "lat" in changes
    lat, lng = changes.pop("lat", None), changes.pop("lng", None)
    # Only a *different* address invalidates the location. Forms resend the address
    # with every save; that must not throw away a pin a person placed.
    address_changed = "address" in changes and changes["address"] != delivery.address
    for field, value in changes.items():
        setattr(delivery, field, value)
    if coords_given:
        for field, value in locate_fields(lat, lng, GeoSource.MANUAL).items():
            setattr(delivery, field, value)
        delivery.geocode_label = None
    elif address_changed:
        # A new address invalidates the old coordinates; never keep a stale pin.
        delivery.lat = delivery.lng = None
        delivery.location_status = LocationStatus.PENDING
        delivery.geocode_source = delivery.geocode_label = None

    await _commit(db)
    await db.refresh(delivery)
    return delivery


async def set_location(
    db: AsyncSession, ctx: WorkspaceContext, delivery_id: UUID, data: LocationIn
) -> Delivery:
    delivery = await get_delivery(db, ctx.workspace.id, delivery_id)
    ensure_editable(delivery)
    delivery.lat, delivery.lng = data.lat, data.lng
    delivery.location_status = LocationStatus.VERIFIED
    delivery.geocode_source = data.source
    delivery.geocode_label = data.label
    await db.commit()
    await db.refresh(delivery)
    return delivery


async def cancel_delivery(
    db: AsyncSession, ctx: WorkspaceContext, delivery_id: UUID, reason: str | None
) -> Delivery:
    delivery = await get_delivery(db, ctx.workspace.id, delivery_id)
    if delivery.status not in CANCELLABLE:
        raise conflict("DELIVERY_LOCKED", f"A {delivery.status.value} delivery can't be cancelled.")
    previous = delivery.status
    delivery.status = DeliveryStatus.CANCELLED
    _history(db, ctx, delivery, previous, DeliveryStatus.CANCELLED, reason)
    await db.commit()
    await db.refresh(delivery)
    return delivery


async def delete_delivery(db: AsyncSession, ctx: WorkspaceContext, delivery_id: UUID) -> None:
    delivery = await get_delivery(db, ctx.workspace.id, delivery_id)
    if delivery.status != DeliveryStatus.PENDING:
        raise conflict(
            "DELIVERY_LOCKED", "Only pending deliveries can be deleted. Cancel it instead."
        )
    delivery.deleted_at = _now()
    activity.record(
        db,
        workspace_id=ctx.workspace.id,
        actor_user_id=ctx.user.id,
        action="delivery.deleted",
        resource_type="delivery",
        resource_id=delivery.id,
    )
    await db.commit()


async def history(
    db: AsyncSession, workspace_id: UUID, delivery_id: UUID
) -> list[DeliveryStatusHistory]:
    await get_delivery(db, workspace_id, delivery_id)
    rows = await db.scalars(
        select(DeliveryStatusHistory)
        .where(
            DeliveryStatusHistory.delivery_id == delivery_id,
            DeliveryStatusHistory.workspace_id == workspace_id,
        )
        .order_by(DeliveryStatusHistory.created_at, DeliveryStatusHistory.id)
    )
    return list(rows)
