"""Dispatch (Phase 7a): publish a plan to drivers and run its routes.

Every dispatch status change goes through here, so the allowed transitions live in
one place and every delivery change writes history. Drivers reach only routes whose
driver record is linked to their own account; everyone else on staff reaches any
route of the workspace.
"""

from datetime import UTC, date, datetime, timedelta
from uuid import UUID
from zoneinfo import ZoneInfo

from sqlalchemy import and_, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppError, conflict, not_found
from app.db.base import new_id
from app.domain import (
    DISPATCHED_PLAN_STATUSES,
    DeliveryStatus,
    DriverStatus,
    FailureReason,
    NotificationType,
    PlanStatus,
    RouteKind,
    RouteStatus,
    StopSource,
    StopStatus,
)
from app.models import (
    Delivery,
    DeliveryStatusHistory,
    Driver,
    OptimizationJob,
    OptimizedRoute,
    RoutePlan,
    RouteStop,
    Vehicle,
    Warehouse,
)
from app.permissions import Role
from app.repositories import activity
from app.schemas.dispatch import DepotOut, DriverRouteOut, DriverStopOut
from app.services import route_plans
from app.services.context import WorkspaceContext
from app.services.notifications import notify

#: Dispatch transitions for a delivery (cancel/edit rules live in services/deliveries).
ALLOWED: dict[DeliveryStatus, frozenset[DeliveryStatus]] = {
    DeliveryStatus.PENDING: frozenset({DeliveryStatus.ASSIGNED}),
    DeliveryStatus.PLANNED: frozenset({DeliveryStatus.ASSIGNED}),
    DeliveryStatus.ASSIGNED: frozenset({DeliveryStatus.PENDING, DeliveryStatus.IN_TRANSIT}),
    DeliveryStatus.IN_TRANSIT: frozenset({DeliveryStatus.DELIVERED, DeliveryStatus.FAILED}),
    DeliveryStatus.FAILED: frozenset({DeliveryStatus.PENDING}),
}


def _now() -> datetime:
    return datetime.now(UTC)


def invalid(current: str, message: str) -> AppError:
    return AppError(409, "INVALID_TRANSITION", message, {"current": current})


def fingerprint(d: Delivery) -> str:
    """What the optimizer used from a delivery; a change means its results are outdated."""
    window = f"{d.window_start.isoformat() if d.window_start else ''}~" + (
        d.window_end.isoformat() if d.window_end else ""
    )
    return f"{d.lat:.6f},{d.lng:.6f},{d.weight_kg},{d.service_minutes},{d.priority.value},{window}"


def set_delivery_status(
    db: AsyncSession,
    ctx: WorkspaceContext,
    delivery: Delivery,
    to: DeliveryStatus,
    reason: str | None = None,
) -> None:
    if to not in ALLOWED.get(delivery.status, frozenset()):
        raise invalid(
            delivery.status.value,
            f"Delivery {delivery.reference} can't go from {delivery.status.value} to {to.value}.",
        )
    db.add(
        DeliveryStatusHistory(
            id=new_id(),
            workspace_id=ctx.workspace.id,
            delivery_id=delivery.id,
            from_status=delivery.status,
            to_status=to,
            reason=reason,
            actor_user_id=ctx.user.id,
        )
    )
    delivery.status = to


def _log(db: AsyncSession, ctx: WorkspaceContext, action: str, kind: str, item: UUID) -> None:
    activity.record(
        db,
        workspace_id=ctx.workspace.id,
        actor_user_id=ctx.user.id,
        action=f"{kind}.{action}",
        resource_type=kind,
        resource_id=item,
    )


# --- lookups ---------------------------------------------------------------------------


async def _driver(db: AsyncSession, workspace_id: UUID, driver_id: UUID) -> Driver:
    driver = await db.scalar(
        select(Driver).where(
            Driver.id == driver_id, Driver.workspace_id == workspace_id, Driver.deleted_at.is_(None)
        )
    )
    if driver is None:
        raise not_found("Driver")
    if driver.status != DriverStatus.AVAILABLE:
        raise AppError(422, "DRIVER_NOT_AVAILABLE", f"{driver.name} isn't available.")
    return driver


async def job_routes(db: AsyncSession, job_id: UUID) -> list[OptimizedRoute]:
    """A job's optimized routes (baseline routes are never dispatched)."""
    rows = await db.scalars(
        select(OptimizedRoute)
        .where(OptimizedRoute.job_id == job_id, OptimizedRoute.kind == RouteKind.OPTIMIZED)
        .order_by(OptimizedRoute.seq)
    )
    return list(rows)


async def dispatched_routes(db: AsyncSession, plan: RoutePlan) -> list[OptimizedRoute]:
    return [] if plan.published_job_id is None else await job_routes(db, plan.published_job_id)


async def _route_stops(db: AsyncSession, route_ids: list[UUID]) -> list[RouteStop]:
    rows = await db.scalars(
        select(RouteStop).where(RouteStop.route_id.in_(route_ids)).order_by(RouteStop.seq)
    )
    return list(rows)


async def _deliveries(db: AsyncSession, ids: set[UUID]) -> dict[UUID, Delivery]:
    rows = await db.scalars(select(Delivery).where(Delivery.id.in_(ids)))
    return {d.id: d for d in rows}


async def _vehicle_names(db: AsyncSession, ids: set[UUID]) -> dict[UUID, str]:
    rows = await db.execute(select(Vehicle.id, Vehicle.name).where(Vehicle.id.in_(ids)))
    return {vid: name for vid, name in rows}


async def _driver_users(db: AsyncSession, ids: set[UUID | None]) -> dict[UUID, UUID | None]:
    """Driver record → linked account (deleted drivers included: they may still be told)."""
    wanted = {i for i in ids if i is not None}
    if not wanted:
        return {}
    rows = await db.execute(select(Driver.id, Driver.user_id).where(Driver.id.in_(wanted)))
    return {did: uid for did, uid in rows}


def _route_payload(plan: RoutePlan, route: OptimizedRoute, vehicle_name: str) -> dict[str, object]:
    return {
        "plan_id": str(plan.id),
        "plan_name": plan.name,
        "route_id": str(route.id),
        "vehicle_name": vehicle_name,
        "plan_date": plan.plan_date.isoformat() if plan.plan_date else None,
    }


def _today(timezone: str) -> date:
    return datetime.now(ZoneInfo(timezone)).date()


# --- publish / unpublish / assign -------------------------------------------------------


async def publish(
    db: AsyncSession,
    ctx: WorkspaceContext,
    plan: RoutePlan,
    plan_date: date | None,
    assignments: list[tuple[UUID, UUID]],
) -> RoutePlan:
    if plan.status in DISPATCHED_PLAN_STATUSES:
        raise conflict("PLAN_PUBLISHED", "This plan is already published.")
    if await route_plans.has_active_job(db, plan.id):
        raise conflict("JOB_ACTIVE", "This plan is being optimized. Wait for it to finish.")
    if plan.status != PlanStatus.READY:
        raise conflict("PLAN_NOT_READY", "Optimize this plan before publishing it.")
    job = await route_plans.latest_completed_job(db, plan.id)
    if job is None:
        raise conflict("PLAN_NOT_READY", "Optimize this plan before publishing it.")
    if job.plan_selection_version != plan.selection_version:
        raise conflict("RESULTS_STALE", "The plan changed since it was optimized. Optimize again.")

    if plan_date is not None and plan_date != plan.plan_date:
        raise conflict(
            "PLAN_DATE_CHANGED",
            "This plan was optimized for another date. Change the plan's date and optimize again.",
        )
    plan_date = plan.plan_date or _today(ctx.workspace.timezone)
    today = _today(ctx.workspace.timezone)
    if not today - timedelta(days=1) <= plan_date <= today + timedelta(days=60):
        raise AppError(
            422,
            "PLAN_DATE_OUT_OF_RANGE",
            "Pick a date from yesterday to 60 days ahead.",
        )

    routes = await job_routes(db, job.id)
    by_vehicle = {r.vehicle_id: r for r in routes}
    chosen = dict(assignments)
    if set(chosen) - set(by_vehicle):
        raise AppError(422, "UNKNOWN_ROUTE", "An assignment names a vehicle with no route.")
    if missing := set(by_vehicle) - set(chosen):
        raise AppError(
            422,
            "DRIVER_REQUIRED",
            "Every route needs a driver.",
            {"vehicle_ids": [str(v) for v in missing]},
        )
    if len(set(chosen.values())) != len(chosen):
        raise AppError(422, "DRIVER_TWICE", "A driver can take only one route of a plan.")
    drivers = {d: await _driver(db, ctx.workspace.id, d) for d in set(chosen.values())}

    stops = await _route_stops(db, [r.id for r in routes])
    deliveries = await _deliveries(db, {s.delivery_id for s in stops})
    used = job.solver_params.get("inputs", {})
    outdated = sorted(
        d.reference
        for s in stops
        if (d := deliveries.get(s.delivery_id)) is not None
        and (
            d.deleted_at is not None
            or d.status not in (DeliveryStatus.PENDING, DeliveryStatus.PLANNED)
            or used.get(str(d.id)) != fingerprint(d)
        )
    )
    if outdated:
        raise AppError(
            409,
            "RESULTS_OUTDATED",
            "These deliveries changed after optimizing: "
            + ", ".join(outdated)
            + ". Optimize again.",
            {"references": outdated},
        )

    for route in routes:
        route.driver_id = drivers[chosen[route.vehicle_id]].id
        route.status = RouteStatus.NOT_STARTED
    for s in stops:
        set_delivery_status(
            db,
            ctx,
            deliveries[s.delivery_id],
            DeliveryStatus.ASSIGNED,
            f"Published in plan {plan.name}",
        )
    plan.status = PlanStatus.PUBLISHED
    plan.plan_date = plan_date
    plan.published_job_id = job.id
    plan.published_at = _now()
    plan.published_by = ctx.user.id
    names = await _vehicle_names(db, set(by_vehicle))
    for route in routes:
        notify(
            db,
            ctx.workspace.id,
            [drivers[chosen[route.vehicle_id]].user_id],
            NotificationType.ROUTE_ASSIGNED,
            {
                **_route_payload(plan, route, names.get(route.vehicle_id, "")),
                "stops": sum(1 for s in stops if s.route_id == route.id),
            },
            actor_id=ctx.user.id,
        )
    _log(db, ctx, "published", "route_plan", plan.id)
    await db.commit()
    await db.refresh(plan)
    return plan


async def unpublish(db: AsyncSession, ctx: WorkspaceContext, plan: RoutePlan) -> RoutePlan:
    if plan.status != PlanStatus.PUBLISHED:
        raise invalid(
            plan.status.value, "Only a published plan that hasn't started can be unpublished."
        )
    routes = await dispatched_routes(db, plan)
    if any(r.status != RouteStatus.NOT_STARTED for r in routes):
        raise invalid("in_progress", "A route already started; it can't be unpublished.")
    stops = await _route_stops(db, [r.id for r in routes])
    deliveries = await _deliveries(db, {s.delivery_id for s in stops})
    for s in stops:
        d = deliveries[s.delivery_id]
        if d.status == DeliveryStatus.ASSIGNED:
            set_delivery_status(db, ctx, d, DeliveryStatus.PENDING, f"Plan {plan.name} unpublished")
    users = await _driver_users(db, {r.driver_id for r in routes})
    names = await _vehicle_names(db, {r.vehicle_id for r in routes})
    for route in routes:
        if route.driver_id is not None:
            payload = _route_payload(plan, route, names.get(route.vehicle_id, ""))
            del payload["route_id"]
            notify(
                db,
                ctx.workspace.id,
                [users.get(route.driver_id)],
                NotificationType.ROUTE_UNASSIGNED,
                payload,
                actor_id=ctx.user.id,
            )
        route.driver_id = None
    plan.status = PlanStatus.READY
    plan.published_job_id = None
    plan.published_at = None
    plan.published_by = None
    _log(db, ctx, "unpublished", "route_plan", plan.id)
    await db.commit()
    await db.refresh(plan)
    return plan


async def _route_and_plan(
    db: AsyncSession, ctx: WorkspaceContext, route_id: UUID, lock: bool = False
) -> tuple[OptimizedRoute, RoutePlan]:
    """A dispatched route of this workspace and its plan; 404 for anything else.

    ``lock``: the plan row, then the route row (one order everywhere: no deadlocks).
    """
    query = (
        select(OptimizedRoute, RoutePlan)
        .join(OptimizationJob, OptimizationJob.id == OptimizedRoute.job_id)
        .join(RoutePlan, RoutePlan.published_job_id == OptimizationJob.id)
        .where(
            OptimizedRoute.id == route_id,
            OptimizedRoute.workspace_id == ctx.workspace.id,
            OptimizedRoute.kind == RouteKind.OPTIMIZED,
            RoutePlan.status.in_(DISPATCHED_PLAN_STATUSES),
        )
    )
    if lock:
        query = query.with_for_update(of=RoutePlan)
    row = (await db.execute(query)).first()
    if row is None:
        raise not_found("Route")
    route, plan = row[0], row[1]
    if lock:
        await db.refresh(route, with_for_update=True)
    return route, plan


async def assign(
    db: AsyncSession, ctx: WorkspaceContext, route_id: UUID, driver_id: UUID
) -> OptimizedRoute:
    route, plan = await _route_and_plan(db, ctx, route_id, lock=True)
    if route.status == RouteStatus.COMPLETED:
        raise invalid(route.status.value, "A completed route can't be reassigned.")
    driver = await _driver(db, ctx.workspace.id, driver_id)
    others = [r for r in await dispatched_routes(db, plan) if r.id != route.id]
    if any(r.driver_id == driver.id for r in others):
        raise AppError(422, "DRIVER_TWICE", "A driver can take only one route of a plan.")
    previous = route.driver_id
    route.driver_id = driver.id
    if previous != driver.id:
        name = (await _vehicle_names(db, {route.vehicle_id})).get(route.vehicle_id, "")
        payload = _route_payload(plan, route, name)
        stops = len(await _route_stops(db, [route.id]))
        notify(
            db,
            ctx.workspace.id,
            [driver.user_id],
            NotificationType.ROUTE_ASSIGNED,
            {**payload, "stops": stops},
            actor_id=ctx.user.id,
        )
        old_user = (await _driver_users(db, {previous})).get(previous) if previous else None
        unassigned = {k: v for k, v in payload.items() if k != "route_id"}
        notify(
            db,
            ctx.workspace.id,
            [old_user],
            NotificationType.ROUTE_UNASSIGNED,
            unassigned,
            actor_id=ctx.user.id,
        )
    _log(db, ctx, "assigned", "route", route.id)
    await db.commit()
    await db.refresh(route)
    return route


async def return_to_pending(
    db: AsyncSession, ctx: WorkspaceContext, delivery_id: UUID, reason: str
) -> Delivery:
    """A failed delivery goes back to pending so it can be planned again."""
    delivery = await db.scalar(
        select(Delivery).where(
            Delivery.id == delivery_id,
            Delivery.workspace_id == ctx.workspace.id,
            Delivery.deleted_at.is_(None),
        )
    )
    if delivery is None:
        raise not_found("Delivery")
    if delivery.status != DeliveryStatus.FAILED:
        raise invalid(delivery.status.value, "Only a failed delivery can go back to pending.")
    set_delivery_status(db, ctx, delivery, DeliveryStatus.PENDING, reason)
    await db.commit()
    await db.refresh(delivery)
    return delivery


# --- running a route ------------------------------------------------------------------


def _is_driver(ctx: WorkspaceContext) -> bool:
    return ctx.membership.role == Role.DRIVER


async def _own_driver_ids(db: AsyncSession, ctx: WorkspaceContext) -> set[UUID]:
    rows = await db.scalars(
        select(Driver.id).where(
            Driver.workspace_id == ctx.workspace.id,
            Driver.user_id == ctx.user.id,
            Driver.deleted_at.is_(None),
        )
    )
    return set(rows)


async def route_for(
    db: AsyncSession, ctx: WorkspaceContext, route_id: UUID, lock: bool = False
) -> tuple[OptimizedRoute, RoutePlan]:
    """A dispatched route the caller may act on. Drivers: only their own (else 404)."""
    route, plan = await _route_and_plan(db, ctx, route_id, lock=lock)
    if _is_driver(ctx) and route.driver_id not in await _own_driver_ids(db, ctx):
        raise not_found("Route")
    return route, plan


async def route_out(db: AsyncSession, route: OptimizedRoute, plan: RoutePlan) -> DriverRouteOut:
    stops = await _route_stops(db, [route.id])
    deliveries = await _deliveries(db, {s.delivery_id for s in stops})
    vehicle = await db.get(Vehicle, route.vehicle_id)
    driver = await db.get(Driver, route.driver_id) if route.driver_id else None
    depot = await db.get(Warehouse, plan.warehouse_id)
    return DriverRouteOut(
        route_id=route.id,
        plan_id=plan.id,
        plan_name=plan.name,
        plan_date=plan.plan_date,
        vehicle_name=vehicle.name if vehicle else "?",
        driver_name=driver.name if driver else None,
        status=route.status,
        started_at=route.started_at,
        completed_at=route.completed_at,
        planned_start=route.planned_start,
        planned_end=route.planned_end,
        distance_m=route.distance_m,
        drive_s=route.drive_s,
        service_s=route.service_s,
        geometry=route.geometry,
        geometry_source=route.geometry_source,
        sample=any(s.source == StopSource.SAMPLE for s in stops),
        depot=DepotOut(
            name=depot.name if depot else "Depot",
            lat=depot.lat if depot and depot.lat is not None else 0.0,
            lng=depot.lng if depot and depot.lng is not None else 0.0,
        ),
        stops=[
            DriverStopOut(
                stop_id=s.id,
                seq=s.seq,
                delivery_id=s.delivery_id,
                reference=d.reference,
                customer_name=d.customer_name,
                address=d.address,
                contact_phone=d.contact_phone,
                weight_kg=float(d.weight_kg),
                lat=d.lat or 0.0,
                lng=d.lng or 0.0,
                status=s.status,
                failure_reason=s.failure_reason,
                note=s.note,
                completed_at=s.completed_at,
                planned_arrival=s.planned_arrival,
                window_start=d.window_start,
                window_end=d.window_end,
            )
            for s in stops
            if (d := deliveries.get(s.delivery_id)) is not None
        ],
    )


async def my_routes(db: AsyncSession, ctx: WorkspaceContext, on: date) -> list[DriverRouteOut]:
    driver_ids = await _own_driver_ids(db, ctx)
    if not driver_ids:
        return []
    rows = (
        await db.execute(
            select(OptimizedRoute, RoutePlan)
            .join(RoutePlan, RoutePlan.published_job_id == OptimizedRoute.job_id)
            .where(
                OptimizedRoute.workspace_id == ctx.workspace.id,
                OptimizedRoute.kind == RouteKind.OPTIMIZED,
                OptimizedRoute.driver_id.in_(driver_ids),
                RoutePlan.status.in_(DISPATCHED_PLAN_STATUSES),
                or_(
                    RoutePlan.plan_date == on,
                    # A route not finished yesterday is still the driver's job today.
                    and_(
                        RoutePlan.plan_date < on,
                        OptimizedRoute.status != RouteStatus.COMPLETED,
                    ),
                ),
            )
            .order_by(RoutePlan.plan_date, RoutePlan.published_at, OptimizedRoute.seq)
        )
    ).all()
    return [await route_out(db, route, plan) for route, plan in rows]


async def start_route(db: AsyncSession, ctx: WorkspaceContext, route_id: UUID) -> DriverRouteOut:
    route, plan = await route_for(db, ctx, route_id, lock=True)
    if route.status != RouteStatus.NOT_STARTED:
        raise invalid(route.status.value, "This route has already started.")
    stops = await _route_stops(db, [route.id])
    deliveries = await _deliveries(db, {s.delivery_id for s in stops})
    for s in stops:
        if s.status == StopStatus.PENDING:
            set_delivery_status(
                db, ctx, deliveries[s.delivery_id], DeliveryStatus.IN_TRANSIT, "Route started"
            )
    route.status = RouteStatus.IN_PROGRESS
    route.started_at = _now()
    if plan.status == PlanStatus.PUBLISHED:
        plan.status = PlanStatus.IN_PROGRESS
    _log(db, ctx, "started", "route", route.id)
    await db.commit()
    return await route_out(db, route, plan)


async def set_stop_status(
    db: AsyncSession,
    ctx: WorkspaceContext,
    stop_id: UUID,
    to: StopStatus,
    reason: FailureReason | None,
    note: str | None,
) -> DriverRouteOut:
    stop = await db.scalar(
        select(RouteStop).where(RouteStop.id == stop_id, RouteStop.workspace_id == ctx.workspace.id)
    )
    if stop is None:
        raise not_found("Stop")
    route, plan = await route_for(db, ctx, stop.route_id, lock=True)
    await db.refresh(stop, with_for_update=True)  # re-read under the plan/route locks
    if route.status != RouteStatus.IN_PROGRESS:
        raise invalid(route.status.value, "Start the route before recording stops.")
    if stop.status != StopStatus.PENDING:
        raise invalid(stop.status.value, "This stop is already recorded.")
    delivery = (await _deliveries(db, {stop.delivery_id}))[stop.delivery_id]
    target = DeliveryStatus.DELIVERED if to == StopStatus.DELIVERED else DeliveryStatus.FAILED
    label = reason.value.replace("_", " ") if reason else None
    set_delivery_status(db, ctx, delivery, target, f"{label}: {note}" if note else label)
    stop.status = to
    stop.failure_reason = reason
    stop.note = note
    stop.completed_at = _now()
    stop.completed_by = ctx.user.id

    remaining = await db.scalar(
        select(RouteStop.id).where(
            RouteStop.route_id == route.id,
            RouteStop.status == StopStatus.PENDING,
            RouteStop.id != stop.id,
        )
    )
    if to == StopStatus.FAILED:
        notify(
            db,
            ctx.workspace.id,
            [plan.published_by],
            NotificationType.STOP_FAILED,
            {
                "plan_id": str(plan.id),
                "plan_name": plan.name,
                "route_id": str(route.id),
                "reference": delivery.reference,
                "reason": reason.value if reason else None,
            },
            actor_id=ctx.user.id,
        )
    if remaining is None:
        route.status = RouteStatus.COMPLETED
        route.completed_at = _now()
        others = [r for r in await dispatched_routes(db, plan) if r.id != route.id]
        if all(r.status == RouteStatus.COMPLETED for r in others):
            plan.status = PlanStatus.COMPLETED
        recorded = await _route_stops(db, [route.id])
        name = (await _vehicle_names(db, {route.vehicle_id})).get(route.vehicle_id, "")
        payload = _route_payload(plan, route, name)
        del payload["plan_date"]
        notify(
            db,
            ctx.workspace.id,
            [plan.published_by],
            NotificationType.ROUTE_COMPLETED,
            {
                **payload,
                "delivered": sum(1 for s in recorded if s.status == StopStatus.DELIVERED),
                "failed": sum(1 for s in recorded if s.status == StopStatus.FAILED),
            },
            actor_id=ctx.user.id,
        )
    await db.commit()
    return await route_out(db, route, plan)
