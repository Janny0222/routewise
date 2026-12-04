"""Route plans: the saved depot + deliveries (in pick order) + vehicles an optimization
runs on, and the read side of a plan's results.

Inputs are checked with the same rules as the Phase 5 planner (located, plannable,
same workspace) plus the optimization caps. Changing a plan's selection bumps its
``selection_version`` so earlier results can be shown as stale.
"""

from collections.abc import Sequence
from datetime import date, datetime, timedelta
from uuid import UUID
from zoneinfo import ZoneInfo

from sqlalchemy import delete, exists, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.errors import AppError, conflict, not_found
from app.domain import (
    ACTIVE_JOB_STATUSES,
    DISPATCHED_PLAN_STATUSES,
    JobStatus,
    PlanStatus,
    RouteKind,
    StopSource,
    VehicleStatus,
)
from app.models import (
    Delivery,
    Driver,
    OptimizationJob,
    OptimizedRoute,
    RoutePlan,
    RoutePlanDelivery,
    RoutePlanVehicle,
    RouteStop,
    UnassignedDelivery,
    Vehicle,
)
from app.repositories import activity
from app.schemas.route_plans import (
    ComparisonOut,
    JobOut,
    PlanIn,
    PlanOut,
    PlanPatch,
    ResultsOut,
    RouteOut,
    RouteSetOut,
    StopOut,
    Triple,
    UnassignedOut,
)
from app.services import planner_routing
from app.services.context import WorkspaceContext

# --- validation ----------------------------------------------------------------------


async def load_vehicles(
    db: AsyncSession, workspace_id: UUID, vehicle_ids: Sequence[UUID]
) -> list[Vehicle]:
    """The plan's vehicles in the given order; 404 for unknown, 422 if not available."""
    if len(set(vehicle_ids)) != len(vehicle_ids):
        raise AppError(422, "DUPLICATE_VEHICLES", "Each vehicle can appear only once.")
    rows = await db.scalars(
        select(Vehicle).where(
            Vehicle.workspace_id == workspace_id,
            Vehicle.deleted_at.is_(None),
            Vehicle.id.in_(vehicle_ids),
        )
    )
    found = {v.id: v for v in rows}
    if len(found) != len(vehicle_ids):
        raise not_found("Vehicle")
    ordered = [found[i] for i in vehicle_ids]
    blocked = [v.name for v in ordered if v.status != VehicleStatus.AVAILABLE]
    if blocked:
        raise AppError(
            422,
            "VEHICLE_NOT_AVAILABLE",
            "These vehicles aren't available: " + ", ".join(blocked),
            {"vehicles": blocked},
        )
    return ordered


async def check_selection(
    db: AsyncSession,
    ctx: WorkspaceContext,
    settings: Settings,
    warehouse_id: UUID,
    delivery_ids: list[UUID],
    vehicle_ids: list[UUID],
) -> None:
    if len(delivery_ids) > settings.max_stops_per_optimization:
        raise AppError(
            422,
            "TOO_MANY_STOPS",
            f"A plan can hold up to {settings.max_stops_per_optimization} deliveries.",
        )
    if len(vehicle_ids) > settings.max_vehicles_per_optimization:
        raise AppError(
            422,
            "TOO_MANY_VEHICLES",
            f"A plan can use up to {settings.max_vehicles_per_optimization} vehicles.",
        )
    await planner_routing.load_stops(db, ctx, warehouse_id, delivery_ids)
    await load_vehicles(db, ctx.workspace.id, vehicle_ids)


# --- reads -----------------------------------------------------------------------------


async def get_plan(
    db: AsyncSession, ctx: WorkspaceContext, plan_id: UUID, lock: bool = False
) -> RoutePlan:
    """A plan of this workspace. ``lock`` takes the plan row first: every change to a
    plan's state (edit, optimize, publish, unpublish, assign, start, stop) does, so
    they run one at a time per plan (lock order: plan → route → stop)."""
    query = select(RoutePlan).where(
        RoutePlan.id == plan_id, RoutePlan.workspace_id == ctx.workspace.id
    )
    plan = await db.scalar(query.with_for_update() if lock else query)
    if plan is None:
        raise not_found("Route plan")
    return plan


async def selection(db: AsyncSession, plan: RoutePlan) -> tuple[list[UUID], list[UUID]]:
    deliveries = await db.scalars(
        select(RoutePlanDelivery.delivery_id)
        .where(RoutePlanDelivery.route_plan_id == plan.id)
        .order_by(RoutePlanDelivery.seq)
    )
    vehicles = await db.scalars(
        select(RoutePlanVehicle.vehicle_id)
        .where(RoutePlanVehicle.route_plan_id == plan.id)
        .order_by(RoutePlanVehicle.seq)
    )
    return list(deliveries), list(vehicles)


def job_out(job: OptimizationJob) -> JobOut:
    limit = job.solver_params.get("time_limit_s")
    return JobOut(
        id=job.id,
        route_plan_id=job.route_plan_id,
        status=job.status,
        stage=job.stage,
        error_code=job.error_code,
        error_message=job.error_detail,
        time_limit_s=limit if isinstance(limit, int) else None,
        created_at=job.created_at,
        started_at=job.started_at,
        finished_at=job.finished_at,
    )


async def plan_out(db: AsyncSession, plan: RoutePlan) -> PlanOut:
    delivery_ids, vehicle_ids = await selection(db, plan)
    jobs = list(
        await db.scalars(
            select(OptimizationJob)
            .where(OptimizationJob.route_plan_id == plan.id)
            .order_by(OptimizationJob.created_at.desc(), OptimizationJob.id.desc())
            .limit(5)
        )
    )
    active = next((j for j in jobs if j.status in ACTIVE_JOB_STATUSES), None)
    sample = plan.published_job_id is not None and bool(
        await db.scalar(
            select(
                exists()
                .where(RouteStop.route_id == OptimizedRoute.id)
                .where(OptimizedRoute.job_id == plan.published_job_id)
                .where(RouteStop.source == StopSource.SAMPLE)
            )
        )
    )
    last = next((j for j in jobs if j.status not in ACTIVE_JOB_STATUSES), None)
    return PlanOut(
        id=plan.id,
        name=plan.name,
        warehouse_id=plan.warehouse_id,
        allow_drops=plan.allow_drops,
        objective=plan.objective,
        status=plan.status,
        delivery_ids=delivery_ids,
        vehicle_ids=vehicle_ids,
        active_job=job_out(active) if active else None,
        last_job=job_out(last) if last else None,
        plan_date=plan.plan_date,
        published_at=plan.published_at,
        created_at=plan.created_at,
        updated_at=plan.updated_at,
        sample=sample,
    )


async def list_plans(db: AsyncSession, ctx: WorkspaceContext) -> list[RoutePlan]:
    rows = await db.scalars(
        select(RoutePlan)
        .where(RoutePlan.workspace_id == ctx.workspace.id)
        .order_by(RoutePlan.created_at.desc(), RoutePlan.id.desc())
        .limit(20)
    )
    return list(rows)


# --- writes ----------------------------------------------------------------------------


def today_in(timezone: str) -> date:
    return datetime.now(ZoneInfo(timezone)).date()


def check_plan_date(plan_date: date, timezone: str) -> None:
    today = today_in(timezone)
    if not today - timedelta(days=1) <= plan_date <= today + timedelta(days=60):
        raise AppError(
            422, "PLAN_DATE_OUT_OF_RANGE", "Pick a date from yesterday to 60 days ahead."
        )


async def _replace_selection(
    db: AsyncSession, plan: RoutePlan, delivery_ids: list[UUID], vehicle_ids: list[UUID]
) -> None:
    await db.execute(delete(RoutePlanDelivery).where(RoutePlanDelivery.route_plan_id == plan.id))
    await db.execute(delete(RoutePlanVehicle).where(RoutePlanVehicle.route_plan_id == plan.id))
    db.add_all(
        RoutePlanDelivery(
            workspace_id=plan.workspace_id, route_plan_id=plan.id, delivery_id=d, seq=i
        )
        for i, d in enumerate(delivery_ids)
    )
    db.add_all(
        RoutePlanVehicle(workspace_id=plan.workspace_id, route_plan_id=plan.id, vehicle_id=v, seq=i)
        for i, v in enumerate(vehicle_ids)
    )


def _log(db: AsyncSession, ctx: WorkspaceContext, action: str, plan_id: UUID) -> None:
    activity.record(
        db,
        workspace_id=ctx.workspace.id,
        actor_user_id=ctx.user.id,
        action=f"route_plan.{action}",
        resource_type="route_plan",
        resource_id=plan_id,
    )


async def create_plan(
    db: AsyncSession, ctx: WorkspaceContext, settings: Settings, data: PlanIn
) -> RoutePlan:
    await check_selection(db, ctx, settings, data.warehouse_id, data.delivery_ids, data.vehicle_ids)
    plan_date = data.plan_date or today_in(ctx.workspace.timezone)
    check_plan_date(plan_date, ctx.workspace.timezone)
    plan = RoutePlan(
        workspace_id=ctx.workspace.id,
        name=data.name,
        warehouse_id=data.warehouse_id,
        allow_drops=data.allow_drops,
        objective=data.objective,
        plan_date=plan_date,
        status=PlanStatus.DRAFT,
        selection_version=1,
        created_by=ctx.user.id,
    )
    db.add(plan)
    await db.flush()
    await _replace_selection(db, plan, data.delivery_ids, data.vehicle_ids)
    _log(db, ctx, "created", plan.id)
    await db.commit()
    await db.refresh(plan)
    return plan


async def has_active_job(db: AsyncSession, plan_id: UUID) -> bool:
    found = await db.scalar(
        select(OptimizationJob.id).where(
            OptimizationJob.route_plan_id == plan_id,
            OptimizationJob.status.in_(ACTIVE_JOB_STATUSES),
        )
    )
    return found is not None


async def update_plan(
    db: AsyncSession, ctx: WorkspaceContext, settings: Settings, plan: RoutePlan, data: PlanPatch
) -> RoutePlan:
    if await has_active_job(db, plan.id):
        raise conflict("PLAN_BUSY", "This plan is being optimized. Cancel the run to change it.")
    delivery_ids, vehicle_ids = await selection(db, plan)
    new_deliveries = data.delivery_ids if data.delivery_ids is not None else delivery_ids
    new_vehicles = data.vehicle_ids if data.vehicle_ids is not None else vehicle_ids
    new_depot = data.warehouse_id or plan.warehouse_id
    new_drops = plan.allow_drops if data.allow_drops is None else data.allow_drops
    new_date = data.plan_date or plan.plan_date
    new_objective = data.objective or plan.objective
    changed = (
        new_deliveries != delivery_ids
        or new_vehicles != vehicle_ids
        or new_depot != plan.warehouse_id
        or new_drops != plan.allow_drops
        or new_date != plan.plan_date
        or new_objective != plan.objective
    )
    if changed and plan.status in DISPATCHED_PLAN_STATUSES:
        raise conflict("PLAN_PUBLISHED", "Published plans can't be changed — unpublish first.")
    if changed:
        await check_selection(db, ctx, settings, new_depot, new_deliveries, new_vehicles)
        if new_date is not None and new_date != plan.plan_date:
            check_plan_date(new_date, ctx.workspace.timezone)
        await _replace_selection(db, plan, new_deliveries, new_vehicles)
        plan.warehouse_id = new_depot
        plan.allow_drops = new_drops
        plan.plan_date = new_date
        plan.objective = new_objective
        plan.selection_version += 1
        plan.status = PlanStatus.DRAFT
    if data.name is not None:
        plan.name = data.name
    _log(db, ctx, "updated", plan.id)
    await db.commit()
    await db.refresh(plan)
    return plan


# --- results ---------------------------------------------------------------------------


async def latest_completed_job(db: AsyncSession, plan_id: UUID) -> OptimizationJob | None:
    job: OptimizationJob | None = await db.scalar(
        select(OptimizationJob)
        .where(
            OptimizationJob.route_plan_id == plan_id,
            OptimizationJob.status == JobStatus.COMPLETED,
        )
        .order_by(OptimizationJob.finished_at.desc(), OptimizationJob.id.desc())
        .limit(1)
    )
    return job


def _triple(baseline: int, optimized: int) -> Triple:
    return Triple(baseline=baseline, optimized=optimized, delta=optimized - baseline)


async def get_results(db: AsyncSession, plan: RoutePlan) -> ResultsOut:
    job = await latest_completed_job(db, plan.id)
    if job is None:
        raise AppError(404, "NO_RESULTS", "This plan hasn't been optimized yet.")

    routes = list(
        await db.scalars(
            select(OptimizedRoute)
            .where(OptimizedRoute.job_id == job.id)
            .order_by(OptimizedRoute.kind, OptimizedRoute.seq)
        )
    )
    stops = list(
        await db.scalars(
            select(RouteStop)
            .where(RouteStop.route_id.in_([r.id for r in routes]))
            .order_by(RouteStop.route_id, RouteStop.seq)
        )
    )
    unassigned = list(
        await db.scalars(select(UnassignedDelivery).where(UnassignedDelivery.job_id == job.id))
    )
    delivery_ids = {s.delivery_id for s in stops} | {u.delivery_id for u in unassigned}
    rows = await db.execute(
        select(
            Delivery.id,
            Delivery.reference,
            Delivery.lat,
            Delivery.lng,
            Delivery.window_start,
            Delivery.window_end,
        ).where(Delivery.id.in_(delivery_ids))
    )
    info = {row.id: row for row in rows}
    references = {k: v.reference for k, v in info.items()}
    drivers = {
        d.id: d.name
        for d in await db.scalars(
            select(Driver).where(Driver.id.in_({r.driver_id for r in routes if r.driver_id}))
        )
    }
    vehicles = {
        v.id: v
        for v in await db.scalars(
            select(Vehicle).where(Vehicle.id.in_({r.vehicle_id for r in routes}))
        )
    }

    def route_set(kind: RouteKind) -> RouteSetOut:
        out = []
        for r in (r for r in routes if r.kind == kind):
            vehicle = vehicles[r.vehicle_id]
            out.append(
                RouteOut(
                    route_id=r.id,
                    vehicle_id=r.vehicle_id,
                    vehicle_name=vehicle.name,
                    capacity_kg=float(vehicle.capacity_kg),
                    distance_m=r.distance_m,
                    drive_s=r.drive_s,
                    service_s=r.service_s,
                    load_kg=r.load_g / 1000,
                    fuel_l=r.fuel_ml / 1000,
                    cost_centavos=r.cost_centavos,
                    geometry=r.geometry,
                    geometry_source=r.geometry_source,
                    driver_id=r.driver_id,
                    driver_name=drivers.get(r.driver_id) if r.driver_id else None,
                    status=r.status,
                    started_at=r.started_at,
                    completed_at=r.completed_at,
                    planned_start=r.planned_start,
                    planned_end=r.planned_end,
                    stops=[
                        StopOut(
                            stop_id=s.id,
                            delivery_id=s.delivery_id,
                            reference=references.get(s.delivery_id, "?"),
                            seq=s.seq,
                            leg_distance_m=s.leg_distance_m,
                            leg_duration_s=s.leg_duration_s,
                            load_after_kg=s.load_after_g / 1000,
                            planned_arrival=s.planned_arrival,
                            window_start=info[s.delivery_id].window_start,
                            window_end=info[s.delivery_id].window_end,
                            lat=info[s.delivery_id].lat or 0.0,
                            lng=info[s.delivery_id].lng or 0.0,
                            status=s.status,
                            failure_reason=s.failure_reason,
                            note=s.note,
                            completed_at=s.completed_at,
                        )
                        for s in stops
                        if s.route_id == r.id
                    ],
                )
            )
        return RouteSetOut(
            distance_m=sum(r.distance_m for r in out),
            duration_s=sum(r.drive_s + r.service_s for r in out),
            cost_centavos=sum(r.cost_centavos for r in out),
            served=sum(len(r.stops) for r in out),
            routes=out,
        )

    def unassigned_out(kind: RouteKind) -> list[UnassignedOut]:
        return [
            UnassignedOut(
                delivery_id=u.delivery_id,
                reference=references.get(u.delivery_id, "?"),
                reason_code=u.reason_code,
                detail=u.detail,
            )
            for u in unassigned
            if u.kind == kind
        ]

    optimized = route_set(RouteKind.OPTIMIZED)
    baseline = route_set(RouteKind.BASELINE)
    limit = job.solver_params.get("time_limit_s")
    return ResultsOut(
        job_id=job.id,
        stale=job.plan_selection_version != plan.selection_version,
        solver_status=job.solver_status,
        time_limit_s=limit if isinstance(limit, int) else None,
        wall_ms=job.wall_ms,
        finished_at=job.finished_at,
        optimized=optimized,
        baseline=baseline,
        comparison=ComparisonOut(
            distance_m=_triple(baseline.distance_m, optimized.distance_m),
            duration_s=_triple(baseline.duration_s, optimized.duration_s),
            cost_centavos=_triple(baseline.cost_centavos, optimized.cost_centavos),
            served=_triple(baseline.served, optimized.served),
            like_for_like=baseline.served == optimized.served,
        ),
        unassigned=unassigned_out(RouteKind.OPTIMIZED),
        baseline_unassigned=unassigned_out(RouteKind.BASELINE),
    )
