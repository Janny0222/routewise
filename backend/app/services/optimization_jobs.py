"""Background optimization jobs (architecture doc §C): a Postgres-backed queue.

submit → `queued` (idempotency key; one active job per plan). A worker claims with
FOR UPDATE SKIP LOCKED and a lease, then runs the stages
matrix → solving → geometry → saving. Results are written in one transaction at the
end, so a crash never leaves a partial plan. A heartbeat renews the lease during the
solve and carries Cancel requests into the solver. Expired leases are requeued once,
then failed as WORKER_LOST.
"""

import asyncio
import threading
from collections.abc import Callable
from contextlib import AbstractAsyncContextManager
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any
from uuid import UUID
from zoneinfo import ZoneInfo

import structlog
from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.errors import AppError, conflict, not_found
from app.db.base import new_id
from app.domain import (
    ACTIVE_JOB_STATUSES,
    DISPATCHED_PLAN_STATUSES,
    EDITABLE_DELIVERY_STATUSES,
    GeometrySource,
    JobStage,
    JobStatus,
    LocationStatus,
    NotificationType,
    PlanStatus,
    RouteKind,
    VehicleStatus,
)
from app.integrations.routing.base import LngLat, RoutingProvider
from app.models import (
    Delivery,
    Driver,
    OptimizationJob,
    OptimizedRoute,
    RoutePlan,
    RouteStop,
    UnassignedDelivery,
    Vehicle,
    Warehouse,
    Workspace,
    WorkspaceSettings,
)
from app.optimization.baseline import baseline
from app.optimization.cost import route_cost
from app.optimization.model import Problem, Route, Solution, Stop, Unassigned
from app.optimization.model import Vehicle as SolverVehicle
from app.optimization.solver import solve
from app.optimization.validator import ResultInvalid, validate
from app.repositories import activity
from app.services import quotas, route_plans
from app.services.context import WorkspaceContext
from app.services.dispatch import fingerprint
from app.services.notifications import notify
from app.services.routing import RoutingGateway
from app.services.timing import at, day_bounds, window_seconds

log = structlog.get_logger(__name__)

SessionFactory = Callable[[], AbstractAsyncContextManager[AsyncSession]]

FIX_HINT = "Allow dropping deliveries or add a vehicle."
MESSAGES = {
    "INFEASIBLE": "These deliveries don't fit the selected vehicles. " + FIX_HINT,
    "NO_SOLUTION_FOUND": "No workable routes were found within the time limit. " + FIX_HINT,
    "RESULT_VALIDATION_FAILED": (
        "The optimizer's routes failed our safety check, so they weren't saved. Try again."
    ),
    "WORKER_LOST": "The optimizer stopped unexpectedly (server restart). Run it again.",
    "NO_VEHICLES": "None of this plan's vehicles is available any more.",
    "DEPOT_NOT_LOCATED": "The plan's depot was removed or has no location.",
    "INTERNAL_ERROR": "Something went wrong while optimizing. Try again.",
}


def _now() -> datetime:
    return datetime.now(UTC)


# --- API side ----------------------------------------------------------------------------


async def get_job(db: AsyncSession, ctx: WorkspaceContext, job_id: UUID) -> OptimizationJob:
    job = await db.scalar(
        select(OptimizationJob).where(
            OptimizationJob.id == job_id, OptimizationJob.workspace_id == ctx.workspace.id
        )
    )
    if job is None:
        raise not_found("Optimization job")
    return job


async def _by_key(db: AsyncSession, workspace_id: UUID, key: str) -> OptimizationJob | None:
    job: OptimizationJob | None = await db.scalar(
        select(OptimizationJob).where(
            OptimizationJob.workspace_id == workspace_id, OptimizationJob.idempotency_key == key
        )
    )
    return job


async def submit(
    db: AsyncSession, ctx: WorkspaceContext, settings: Settings, plan: RoutePlan, key: str
) -> OptimizationJob:
    existing = await _by_key(db, ctx.workspace.id, key)
    if existing is not None:
        if existing.route_plan_id != plan.id:
            raise AppError(
                422, "IDEMPOTENCY_KEY_REUSED", "This request key was used for another plan."
            )
        return existing
    if plan.status in DISPATCHED_PLAN_STATUSES:
        raise conflict("PLAN_PUBLISHED", "Published plans can't be changed — unpublish first.")
    if await route_plans.has_active_job(db, plan.id):
        raise conflict("JOB_ACTIVE", "This plan is already being optimized.")
    # One free worker serves everyone: a workspace queues one job at a time, so no
    # single team (or demo visitor) can fill the queue.
    busy = await db.scalar(
        select(OptimizationJob.id).where(
            OptimizationJob.workspace_id == ctx.workspace.id,
            OptimizationJob.status.in_(ACTIVE_JOB_STATUSES),
        )
    )
    if busy is not None:
        raise conflict(
            "JOB_ACTIVE",
            "Another plan in this workspace is being optimized. Try again when it ends.",
        )
    await quotas.check_optimizations(db, ctx, settings)
    delivery_ids, vehicle_ids = await route_plans.selection(db, plan)
    await route_plans.check_selection(
        db, ctx, settings, plan.warehouse_id, delivery_ids, vehicle_ids
    )
    ws_settings = await db.get(WorkspaceSettings, ctx.workspace.id)
    limit = min(
        ws_settings.solver_time_limit_s if ws_settings else 10, settings.solver_max_time_limit_s
    )
    if ctx.workspace.demo_expires_at is not None:
        limit = min(limit, settings.demo_solver_time_limit_s)
    job = OptimizationJob(
        workspace_id=ctx.workspace.id,
        route_plan_id=plan.id,
        plan_selection_version=plan.selection_version,
        idempotency_key=key,
        status=JobStatus.QUEUED,
        attempts=0,
        cancel_requested=False,
        solver_params={
            "time_limit_s": limit,
            "allow_drops": plan.allow_drops,
            # Edits are refused while a job is active (PLAN_BUSY), so this is the
            # objective the worker solves with.
            "objective": plan.objective.value,
            "first_solution": "PATH_CHEAPEST_ARC",
            "metaheuristic": "GUIDED_LOCAL_SEARCH",
        },
        created_by=ctx.user.id,
    )
    db.add(job)
    plan.status = PlanStatus.OPTIMIZING
    try:
        await db.flush()
    except IntegrityError:
        # Lost a race: the same key or another active job landed first.
        await db.rollback()
        raced = await _by_key(db, ctx.workspace.id, key)
        if raced is not None and raced.route_plan_id == plan.id:
            return raced
        raise conflict("JOB_ACTIVE", "This plan is already being optimized.") from None
    activity.record(
        db,
        workspace_id=ctx.workspace.id,
        actor_user_id=ctx.user.id,
        action="route_plan.optimize",
        resource_type="route_plan",
        resource_id=plan.id,
    )
    await db.commit()
    await db.refresh(job)
    return job


async def cancel(db: AsyncSession, job: OptimizationJob) -> OptimizationJob:
    """Cancel a queued job outright; ask a running one to stop.

    Decided by conditional updates on the row itself, not on a copy read earlier: a
    worker may claim the job between the read and this call.
    """
    cancelled = await db.scalar(
        update(OptimizationJob)
        .where(OptimizationJob.id == job.id, OptimizationJob.status == JobStatus.QUEUED)
        .values(
            status=JobStatus.CANCELLED,
            stage=None,
            lease_expires_at=None,
            finished_at=_now(),
            error_code=None,
            error_detail=None,
        )
        .returning(OptimizationJob.id)
    )
    if cancelled is not None:
        await _settle_plan(db, job.route_plan_id, completed=False)
    else:
        await db.execute(
            update(OptimizationJob)
            .where(OptimizationJob.id == job.id, OptimizationJob.status == JobStatus.PROCESSING)
            .values(cancel_requested=True)
        )
    await db.commit()
    await db.refresh(job)
    return job


# --- worker side -------------------------------------------------------------------------


async def _finish(
    db: AsyncSession,
    job: OptimizationJob,
    status: JobStatus,
    code: str | None = None,
    message: str | None = None,
) -> None:
    job.status = status
    job.stage = None
    job.lease_expires_at = None
    job.finished_at = _now()
    job.error_code = code
    job.error_detail = (message or MESSAGES.get(code or "", ""))[:500] or None
    await _settle_plan(db, job.route_plan_id, completed=status == JobStatus.COMPLETED)
    await _tell_creator(db, job)


async def _tell_creator(db: AsyncSession, job: OptimizationJob) -> None:
    """Completed or failed runs notify whoever pressed Optimize (cancelled ones don't:
    they did it). Added to the finishing transaction, never committed on its own."""
    if job.status not in (JobStatus.COMPLETED, JobStatus.FAILED):
        return
    plan = await db.get(RoutePlan, job.route_plan_id)
    payload: dict[str, Any] = {
        "plan_id": str(job.route_plan_id),
        "plan_name": plan.name if plan else "",
    }
    if job.status == JobStatus.COMPLETED:
        kind = RouteKind.OPTIMIZED
        payload["routes"] = await db.scalar(
            select(func.count())
            .select_from(OptimizedRoute)
            .where(OptimizedRoute.job_id == job.id, OptimizedRoute.kind == kind)
        )
        payload["unassigned"] = await db.scalar(
            select(func.count())
            .select_from(UnassignedDelivery)
            .where(UnassignedDelivery.job_id == job.id, UnassignedDelivery.kind == kind)
        )
        notify(
            db, job.workspace_id, [job.created_by], NotificationType.OPTIMIZATION_COMPLETED, payload
        )
    else:
        payload["error_code"] = job.error_code
        notify(
            db, job.workspace_id, [job.created_by], NotificationType.OPTIMIZATION_FAILED, payload
        )


async def _settle_plan(db: AsyncSession, plan_id: UUID, completed: bool) -> None:
    """A finished run leaves the plan ready (it has results) or back in draft."""
    plan = await db.get(RoutePlan, plan_id)
    if plan is None or plan.status in DISPATCHED_PLAN_STATUSES:
        return
    if completed:
        plan.status = PlanStatus.READY
    else:
        earlier = await route_plans.latest_completed_job(db, plan.id)
        plan.status = PlanStatus.READY if earlier is not None else PlanStatus.DRAFT


async def recover_expired(db: AsyncSession) -> None:
    """Requeue jobs whose worker vanished (lease expired) once; then fail them."""
    expired = await db.scalars(
        select(OptimizationJob)
        .where(
            OptimizationJob.status == JobStatus.PROCESSING,
            OptimizationJob.lease_expires_at < _now(),
        )
        .with_for_update(skip_locked=True)
    )
    for job in list(expired):
        if job.attempts < 2:
            job.status = JobStatus.QUEUED
            job.stage = None
            job.lease_expires_at = None
            log.warning("optimization.requeued", job_id=str(job.id), attempts=job.attempts)
        else:
            await _finish(db, job, JobStatus.FAILED, "WORKER_LOST")
            log.error("optimization.worker_lost", job_id=str(job.id))
    await db.commit()


async def claim(db: AsyncSession, settings: Settings) -> OptimizationJob | None:
    job = await db.scalar(
        select(OptimizationJob)
        .where(OptimizationJob.status == JobStatus.QUEUED)
        .order_by(OptimizationJob.created_at, OptimizationJob.id)
        .limit(1)
        .with_for_update(skip_locked=True)
    )
    if job is None:
        return None
    job.status = JobStatus.PROCESSING
    job.attempts += 1
    job.started_at = job.started_at or _now()
    job.lease_expires_at = _now() + timedelta(seconds=settings.job_lease_s)
    await db.commit()
    return job


async def run_one_job(
    sessions: SessionFactory, router: RoutingProvider, settings: Settings
) -> UUID | None:
    """Claim and fully process at most one queued job. Returns its id, or None."""
    async with sessions() as db:
        job = await claim(db, settings)
        if job is None:
            return None
        job_id, attempts = job.id, job.attempts
    log.info("optimization.claimed", job_id=str(job_id))
    await _run_claimed(sessions, router, settings, job_id, attempts)
    return job_id


async def run_job_now(
    sessions: SessionFactory, router: RoutingProvider, settings: Settings, job_id: UUID
) -> JobStatus:
    """Process one specific job right now, without going through the shared queue
    (the demo template builder: a visitor's Optimize never waits behind it).
    Returns the job's final status."""
    async with sessions() as db:
        job = await db.get(OptimizationJob, job_id)
        if job is None:
            raise RuntimeError(f"job {job_id} disappeared")
        job.status = JobStatus.PROCESSING
        job.attempts += 1
        job.started_at = job.started_at or _now()
        job.lease_expires_at = _now() + timedelta(seconds=settings.job_lease_s)
        attempts = job.attempts
        await db.commit()
    await _run_claimed(sessions, router, settings, job_id, attempts)
    async with sessions() as db:
        done = await db.get(OptimizationJob, job_id)
        if done is None:
            raise RuntimeError(f"job {job_id} disappeared")
        await db.refresh(done)
        return done.status


async def _run_claimed(
    sessions: SessionFactory,
    router: RoutingProvider,
    settings: Settings,
    job_id: UUID,
    attempts: int,
) -> None:
    try:
        await _process(sessions, router, settings, job_id)
    except _LeaseLost:
        log.warning("optimization.lease_lost", job_id=str(job_id))
    except Exception:
        log.exception("optimization.crashed", job_id=str(job_id))
        async with sessions() as db:
            await db.rollback()
            crashed = await db.get(OptimizationJob, job_id)
            if crashed is not None:
                try:
                    await _end(db, crashed, attempts, JobStatus.FAILED, "INTERNAL_ERROR")
                except _LeaseLost:
                    pass  # another worker owns it now


async def _heartbeat(
    sessions: SessionFactory,
    job_id: UUID,
    attempts: int,
    settings: Settings,
    cancel: threading.Event,
    stop: asyncio.Event,
) -> None:
    """Renew the lease now and every few seconds; pass Cancel requests to the solver."""
    while True:
        async with sessions() as db:
            requested = await db.scalar(
                update(OptimizationJob)
                .where(
                    OptimizationJob.id == job_id,
                    OptimizationJob.status == JobStatus.PROCESSING,
                    OptimizationJob.attempts == attempts,
                )
                .values(lease_expires_at=_now() + timedelta(seconds=settings.job_lease_s))
                .returning(OptimizationJob.cancel_requested)
            )
            await db.commit()
        if requested:
            cancel.set()
        try:
            await asyncio.wait_for(stop.wait(), settings.job_heartbeat_s)
            return
        except TimeoutError:
            continue


class _LeaseLost(Exception):
    """Another worker owns this job now (our lease expired); stop without writing."""


async def _own(db: AsyncSession, job: OptimizationJob, attempts: int) -> None:
    """Lock the job row and make sure this worker still owns it (fences every write)."""
    await db.refresh(job, with_for_update=True)
    if job.status != JobStatus.PROCESSING or job.attempts != attempts:
        await db.rollback()
        raise _LeaseLost


async def _checkpoint(
    db: AsyncSession,
    job: OptimizationJob,
    attempts: int,
    settings: Settings,
    stage: JobStage | None = None,
) -> None:
    """Confirm ownership and renew the lease; called at every stage and before each
    provider call, so slow road calls never let the lease lapse mid-job."""
    await _own(db, job, attempts)
    job.lease_expires_at = _now() + timedelta(seconds=settings.job_lease_s)
    if stage is not None:
        job.stage = stage
    await db.commit()


async def _end(
    db: AsyncSession,
    job: OptimizationJob,
    attempts: int,
    status: JobStatus,
    code: str | None = None,
    message: str | None = None,
) -> None:
    await _own(db, job, attempts)
    await _finish(db, job, status, code, message)
    await db.commit()


def _plannable(d: Delivery | None) -> bool:
    return (
        d is not None
        and d.deleted_at is None
        and d.status in EDITABLE_DELIVERY_STATUSES
        and d.location_status == LocationStatus.VERIFIED
        and d.lat is not None
        and d.lng is not None
    )


def _line(points: list[LngLat]) -> dict[str, Any]:
    return {"type": "LineString", "coordinates": [list(p.as_tuple()) for p in points]}


async def _process(
    sessions: SessionFactory, router: RoutingProvider, settings: Settings, job_id: UUID
) -> None:
    async with sessions() as db:
        job = await db.get(OptimizationJob, job_id)
        plan = await db.get(RoutePlan, job.route_plan_id) if job else None
        if job is None or plan is None:
            raise RuntimeError(f"job {job_id} or its plan disappeared")
        ws = job.workspace_id
        attempts = job.attempts  # our claim; every later write is fenced on it

        # Re-load and re-check everything: the world may have changed since submit.
        delivery_ids, vehicle_ids = await route_plans.selection(db, plan)
        depot = await db.get(Warehouse, plan.warehouse_id)
        if depot is None or depot.deleted_at is not None or depot.lat is None or depot.lng is None:
            await _end(db, job, attempts, JobStatus.FAILED, "DEPOT_NOT_LOCATED")
            return
        rows = {
            d.id: d for d in await db.scalars(select(Delivery).where(Delivery.id.in_(delivery_ids)))
        }
        plannable = [rows[i] for i in delivery_ids if _plannable(rows.get(i))]
        gone = [
            Unassigned(str(i), "NO_LONGER_PLANNABLE")
            for i in delivery_ids
            if not _plannable(rows.get(i))
        ]
        # Times: seconds since 00:00 of the plan date in the workspace's zone.
        workspace = await db.get(Workspace, ws)
        tz = workspace.timezone if workspace else "Asia/Manila"
        plan_date = plan.plan_date or datetime.now(ZoneInfo(tz)).date()
        windows: dict[UUID, tuple[int, int] | None] = {}
        active = []
        for d in plannable:
            window = window_seconds(d.window_start, d.window_end, plan_date, tz)
            if window == "OFF_DATE":
                gone.append(Unassigned(str(d.id), "WINDOW_NOT_ON_PLAN_DATE"))
            else:
                windows[d.id] = window
                active.append(d)
        vrows = {
            v.id: v for v in await db.scalars(select(Vehicle).where(Vehicle.id.in_(vehicle_ids)))
        }
        vehicles = [
            vrows[i]
            for i in vehicle_ids
            if i in vrows
            and vrows[i].deleted_at is None
            and vrows[i].status == VehicleStatus.AVAILABLE
        ]
        if not vehicles:
            await _end(db, job, attempts, JobStatus.FAILED, "NO_VEHICLES")
            return
        default_drivers = {
            d.id: d
            for d in await db.scalars(
                select(Driver).where(Driver.id.in_({v.driver_id for v in vehicles if v.driver_id}))
            )
        }
        costs = await db.get(WorkspaceSettings, ws)
        fuel = costs.fuel_price_per_l if costs else Decimal(0)
        maint = costs.maint_cost_per_km if costs else Decimal(0)
        hourly = costs.driver_hourly_cost if costs else Decimal(0)

        def solver_vehicle(v: Vehicle) -> SolverVehicle:
            driver = default_drivers.get(v.driver_id) if v.driver_id else None
            start_s, end_s = day_bounds(
                depot.opens_at,
                depot.closes_at,
                v.shift_start,
                v.shift_end,
                driver.shift_start if driver else None,
                driver.shift_end if driver else None,
            )
            # Cost objective rates in thousandths of a centavo: per meter and per second.
            per_km_pesos = fuel / v.km_per_liter + maint
            return SolverVehicle(
                id=str(v.id),
                capacity_g=int(v.capacity_kg * 1000),
                max_stops=v.max_stops,
                start_s=start_s,
                end_s=end_s,
                max_route_s=v.max_route_minutes * 60 if v.max_route_minutes else None,
                centavos_per_m_milli=int(per_km_pesos * 100),
                centavos_per_s_milli=int(hourly * 100_000 / 3600),
            )

        # --- matrix
        await _checkpoint(db, job, attempts, settings, JobStage.MATRIX)
        depot_point = LngLat(depot.lng, depot.lat)
        points = [depot_point] + [LngLat(d.lng or 0.0, d.lat or 0.0) for d in active]
        gateway = RoutingGateway(db, router, settings)
        if active:
            try:
                matrix = await gateway.matrix(ws, points)
            except AppError as exc:
                await _end(db, job, attempts, JobStatus.FAILED, exc.code, exc.message)
                return
            distance_m, duration_s = matrix.distances_m, matrix.durations_s
        else:
            distance_m, duration_s = [[0]], [[0]]

        solver_vehicles = [solver_vehicle(v) for v in vehicles]
        if not any(v.start_s < v.end_s for v in solver_vehicles):
            names = ", ".join(v.name for v in vehicles)
            await _end(
                db,
                job,
                attempts,
                JobStatus.FAILED,
                "VEHICLE_NO_WORKING_HOURS",
                f"{names}: the shift doesn't overlap the depot's opening hours (or ends before "
                "it starts). Fix the hours in Fleet and optimize again.",
            )
            return

        problem = Problem(
            stops=[
                Stop(
                    id=str(d.id),
                    demand_g=int(d.weight_kg * 1000),
                    service_s=d.service_minutes * 60,
                    priority=d.priority.value,
                    window=windows[d.id],
                )
                for d in active
            ],
            vehicles=solver_vehicles,
            distance_m=distance_m,
            duration_s=duration_s,
            allow_drops=plan.allow_drops,
            time_limit_s=int(job.solver_params.get("time_limit_s", 10)),
            objective=plan.objective.value,
        )

        # --- solving (in a thread, so the heartbeat keeps the lease alive)
        await _checkpoint(db, job, attempts, settings, JobStage.SOLVING)
        cancel_flag = threading.Event()
        stop = asyncio.Event()
        beat = asyncio.create_task(
            _heartbeat(sessions, job_id, attempts, settings, cancel_flag, stop)
        )
        try:
            solution: Solution = await asyncio.to_thread(solve, problem, cancel_flag.is_set)
        finally:
            stop.set()
            await beat
        await db.refresh(job)
        if cancel_flag.is_set() or job.cancel_requested or solution.status == "CANCELLED":
            await _end(db, job, attempts, JobStatus.CANCELLED)
            return
        if solution.status != "SOLVED":
            await _end(db, job, attempts, JobStatus.FAILED, solution.status)
            return
        base = baseline(problem)
        try:
            validate(problem, solution)
            validate(problem, base)
        except ResultInvalid as exc:
            log.error("optimization.invalid_result", job_id=str(job_id), problem=str(exc))
            await _end(db, job, attempts, JobStatus.FAILED, "RESULT_VALIDATION_FAILED")
            return

        # --- geometry (road lines for optimized routes; labeled straight lines otherwise)
        await _checkpoint(db, job, attempts, settings, JobStage.GEOMETRY)
        by_id = {str(d.id): d for d in active}
        geometries: list[tuple[dict[str, Any], GeometrySource]] = []
        for route in solution.routes:
            waypoints = (
                [depot_point]
                + [LngLat(by_id[s].lng or 0.0, by_id[s].lat or 0.0) for s in route.stop_ids]
                + [depot_point]
            )
            await _checkpoint(db, job, attempts, settings)
            try:
                geo = await gateway.route(ws, waypoints)
                source = (
                    GeometrySource.STRAIGHT_LINE_ESTIMATE if geo.estimated else GeometrySource.ROAD
                )
                geometries.append(
                    (
                        {"type": "LineString", "coordinates": [list(c) for c in geo.coordinates]},
                        source,
                    )
                )
            except AppError as exc:
                log.warning("optimization.geometry_fallback", job_id=str(job_id), code=exc.code)
                geometries.append((_line(waypoints), GeometrySource.STRAIGHT_LINE_ESTIMATE))

        # --- saving: everything in one transaction, with the job row locked as ours
        await _own(db, job, attempts)
        if job.cancel_requested:
            await _end(db, job, attempts, JobStatus.CANCELLED)
            return
        job.stage = JobStage.SAVING
        index = {s.id: i + 1 for i, s in enumerate(problem.stops)}
        demand = {s.id: s.demand_g for s in problem.stops}
        vehicle_rows = {str(v.id): v for v in vehicles}
        vehicle_order = {str(v.id): n for n, v in enumerate(vehicles)}

        def save_route(
            route: Route, kind: RouteKind, geometry: dict[str, Any], source: GeometrySource
        ) -> None:
            vehicle = vehicle_rows[route.vehicle_id]
            cost = route_cost(
                route.distance_m,
                route.drive_s,
                route.service_s,
                vehicle.km_per_liter,
                costs.fuel_price_per_l if costs else Decimal(0),
                costs.maint_cost_per_km if costs else Decimal(0),
                costs.driver_hourly_cost if costs else Decimal(0),
            )
            row = OptimizedRoute(
                id=new_id(),
                workspace_id=ws,
                job_id=job_id,
                vehicle_id=vehicle.id,
                kind=kind,
                seq=vehicle_order[route.vehicle_id],
                distance_m=route.distance_m,
                drive_s=route.drive_s,
                service_s=route.service_s,
                load_g=route.load_g,
                fuel_ml=cost.fuel_ml,
                cost_centavos=cost.cost_centavos,
                geometry=geometry,
                geometry_source=source,
                planned_start=at(plan_date, tz, route.start_s),
                planned_end=at(plan_date, tz, route.end_s),
            )
            db.add(row)
            previous, load = 0, 0
            for seq, stop_id in enumerate(route.stop_ids):
                node = index[stop_id]
                arc = problem.arc(previous, node)
                if arc is None:  # impossible after validate(); never write a guess
                    raise RuntimeError("validated route uses an arc with no road")
                load += demand[stop_id]
                db.add(
                    RouteStop(
                        workspace_id=ws,
                        route_id=row.id,
                        delivery_id=UUID(stop_id),
                        seq=seq,
                        leg_distance_m=arc[0],
                        leg_duration_s=arc[1],
                        load_after_g=load,
                        planned_arrival=at(plan_date, tz, route.arrivals_s[seq]),
                    )
                )
                previous = node

        for route, (geometry, source) in zip(solution.routes, geometries, strict=True):
            save_route(route, RouteKind.OPTIMIZED, geometry, source)
        for route in base.routes:
            line = _line(
                [depot_point]
                + [LngLat(by_id[s].lng or 0.0, by_id[s].lat or 0.0) for s in route.stop_ids]
                + [depot_point]
            )
            save_route(route, RouteKind.BASELINE, line, GeometrySource.STRAIGHT_LINE_ESTIMATE)
        for kind, missing in (
            (RouteKind.OPTIMIZED, solution.unassigned + gone),
            (RouteKind.BASELINE, base.unassigned + gone),
        ):
            db.add_all(
                UnassignedDelivery(
                    workspace_id=ws,
                    job_id=job_id,
                    kind=kind,
                    delivery_id=UUID(u.stop_id),
                    reason_code=u.reason,
                )
                for u in missing
            )
        job.solver_status = solution.status
        # What each delivery looked like when solved, so publishing can refuse results
        # whose deliveries changed since (new dict: JSONB changes need reassignment).
        job.solver_params = {
            **job.solver_params,
            "inputs": {str(d.id): fingerprint(d) for d in active},
        }
        job.objective_value = solution.objective
        job.wall_ms = solution.wall_ms
        await _finish(db, job, JobStatus.COMPLETED)
        await db.commit()
        log.info(
            "optimization.completed",
            job_id=str(job_id),
            routes=len(solution.routes),
            unassigned=len(solution.unassigned) + len(gone),
            wall_ms=solution.wall_ms,
        )
