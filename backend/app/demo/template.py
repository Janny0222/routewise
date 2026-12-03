"""Builds the MetroSwift template workspace that every demo sandbox is cloned from.

Every route in it comes from the real optimization path (`run_job_now` → `_process`)
on the configured router. Only the *outcomes* of the past week are sample records,
and each one is marked `source = sample` so every view can say so. The template is
invisible to everyone (`demo_template_version` is set) and is cloned only once
`demo_ready_at` is set, which happens last.
"""

import itertools
from collections.abc import Sequence
from datetime import date, datetime, time, timedelta
from uuid import UUID
from zoneinfo import ZoneInfo

import structlog
from sqlalchemy import delete, exists, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.db.base import new_id
from app.demo import seed
from app.domain import (
    DeliveryStatus,
    DriverStatus,
    GeoSource,
    JobStatus,
    LocationStatus,
    Objective,
    PlanStatus,
    RouteKind,
    RouteStatus,
    StopSource,
    StopStatus,
)
from app.integrations.routing.base import RoutingProvider
from app.models import (
    Delivery,
    DeliveryStatusHistory,
    Driver,
    OptimizationJob,
    OptimizedRoute,
    RoutePlan,
    RoutePlanDelivery,
    RoutePlanVehicle,
    RouteStop,
    User,
    Vehicle,
    Warehouse,
    Workspace,
    WorkspaceMember,
    WorkspaceSettings,
)
from app.permissions import Role
from app.services.auth import UNUSABLE_PASSWORD, guest_email
from app.services.optimization_jobs import SessionFactory, _now, run_job_now

log = structlog.get_logger(__name__)

EMPTY_LINE: dict[str, object] = {"type": "LineString", "coordinates": []}


class TemplateBuildError(RuntimeError):
    pass


async def ensure_template(
    sessions: SessionFactory, router: RoutingProvider, settings: Settings
) -> UUID | None:
    """The ready template for the current seed version, building it if needed.
    Older or half-built templates are removed (older ones only once the new one
    is ready, so sandboxes can keep being created during a rebuild)."""
    version = seed.DEMO_SEED_VERSION
    async with sessions() as db:
        ready = await db.scalar(
            select(Workspace.id).where(
                Workspace.demo_template_version == version,
                Workspace.demo_ready_at.is_not(None),
            )
        )
        if ready is not None:
            await drop_templates(db, keep=ready)
            return ready
        partial = list(
            await db.scalars(
                select(Workspace.id).where(
                    Workspace.demo_template_version == version,
                    Workspace.demo_ready_at.is_(None),
                )
            )
        )
        if partial:
            await _delete_workspaces(db, partial)
            await db.commit()

    log.info("demo.template_building", version=version)
    template_id = await _build(sessions, router, settings, version)
    async with sessions() as db:
        await drop_templates(db, keep=template_id)
    log.info("demo.template_ready", version=version, workspace_id=str(template_id))
    return template_id


async def drop_templates(db: AsyncSession, keep: UUID) -> None:
    others = list(
        await db.scalars(
            select(Workspace.id).where(
                Workspace.demo_template_version.is_not(None), Workspace.id != keep
            )
        )
    )
    if others:
        await _delete_workspaces(db, others)
        await db.commit()


async def _delete_workspaces(db: AsyncSession, ids: Sequence[UUID]) -> None:
    await db.execute(delete(Workspace).where(Workspace.id.in_(ids)))
    await delete_orphan_guests(db)


async def delete_orphan_guests(db: AsyncSession) -> int:
    """Guests belong to exactly one sandbox (or template); once it's gone, so are they."""
    result = await db.execute(
        delete(User)
        .where(
            User.is_guest.is_(True),
            ~exists().where(WorkspaceMember.user_id == User.id),
        )
        .execution_options(synchronize_session=False)
    )
    return int(getattr(result, "rowcount", 0) or 0)


def _at(day: date, at: time, tz: str) -> datetime:
    return datetime.combine(day, at, tzinfo=ZoneInfo(tz))


class _Builder:
    def __init__(
        self, sessions: SessionFactory, router: RoutingProvider, settings: Settings, version: int
    ) -> None:
        self.sessions = sessions
        self.router = router
        self.settings = settings
        self.version = version
        self.tz = seed.TIMEZONE
        self.today = _now().astimezone(ZoneInfo(self.tz)).date()
        self.ws_id = new_id()
        self.owner_id = new_id()
        self.depot_id = new_id()
        self.vehicles: dict[str, UUID] = {}
        self.drivers: list[UUID] = []

    async def company(self) -> None:
        async with self.sessions() as db:
            db.add(
                User(
                    id=self.owner_id,
                    email=guest_email(self.owner_id),
                    password_hash=UNUSABLE_PASSWORD,
                    full_name="MetroSwift template",
                    is_guest=True,
                )
            )
            db.add(
                Workspace(
                    id=self.ws_id,
                    name=seed.COMPANY_NAME,
                    slug=f"metroswift-template-v{self.version}-{self.ws_id.hex[:8]}",
                    timezone=self.tz,
                    currency=seed.CURRENCY,
                    created_by=self.owner_id,
                    demo_template_version=self.version,
                )
            )
            await db.flush()
            db.add(WorkspaceMember(workspace_id=self.ws_id, user_id=self.owner_id, role=Role.OWNER))
            db.add(
                WorkspaceSettings(
                    workspace_id=self.ws_id,
                    solver_time_limit_s=min(
                        seed.SOLVER_TIME_LIMIT_S, self.settings.solver_max_time_limit_s
                    ),
                )
            )
            db.add(
                Warehouse(
                    id=self.depot_id,
                    workspace_id=self.ws_id,
                    name=seed.DEPOT.customer,
                    address=seed.DEPOT.address,
                    lat=seed.DEPOT.lat,
                    lng=seed.DEPOT.lng,
                    geocode_source=GeoSource.MANUAL,
                    opens_at=seed.DEPOT_HOURS[0],
                    closes_at=seed.DEPOT_HOURS[1],
                    is_default=True,
                )
            )
            for name in seed.DRIVERS:
                driver_id = new_id()
                self.drivers.append(driver_id)
                db.add(
                    Driver(
                        id=driver_id,
                        workspace_id=self.ws_id,
                        name=name,
                        status=DriverStatus.AVAILABLE,
                        shift_start=seed.SHIFT[0],
                        shift_end=seed.SHIFT[1],
                    )
                )
            for v in seed.VEHICLES:
                vehicle_id = new_id()
                self.vehicles[v.code] = vehicle_id
                db.add(
                    Vehicle(
                        id=vehicle_id,
                        workspace_id=self.ws_id,
                        name=v.name,
                        code=v.code,
                        plate_number=v.plate,
                        type=v.type,
                        capacity_kg=v.capacity_kg,
                        km_per_liter=v.km_per_liter,
                        fuel_type=v.fuel,
                    )
                )
            await db.commit()

    def _deliveries(
        self, db: AsyncSession, items: Sequence[seed.SeedDelivery], day: date
    ) -> list[UUID]:
        ids = []
        created = _at(day - timedelta(days=1), time(17, 0), self.tz)
        for d in items:
            delivery_id = new_id()
            ids.append(delivery_id)
            db.add(
                Delivery(
                    id=delivery_id,
                    workspace_id=self.ws_id,
                    reference=d.reference,
                    customer_name=d.place.customer,
                    address=d.place.address,
                    lat=d.place.lat,
                    lng=d.place.lng,
                    location_status=LocationStatus.VERIFIED,
                    geocode_source=GeoSource.MANUAL,
                    weight_kg=d.weight_kg,
                    window_start=_at(day, d.window[0], self.tz) if d.window else None,
                    window_end=_at(day, d.window[1], self.tz) if d.window else None,
                    service_minutes=d.service_minutes,
                    status=DeliveryStatus.PENDING,
                    created_at=created,
                    updated_at=created,
                )
            )
        return ids

    async def solve(
        self,
        name: str,
        day: date,
        items: Sequence[seed.SeedDelivery],
        vehicle_codes: Sequence[str],
    ) -> tuple[UUID, UUID, list[UUID]]:
        """A plan for `day`, optimized by the real job path. Returns plan, job, deliveries."""
        async with self.sessions() as db:
            delivery_ids = self._deliveries(db, items, day)
            plan_id, job_id = new_id(), new_id()
            db.add(
                RoutePlan(
                    id=plan_id,
                    workspace_id=self.ws_id,
                    name=name,
                    warehouse_id=self.depot_id,
                    allow_drops=True,
                    objective=Objective.DISTANCE,
                    plan_date=day,
                    status=PlanStatus.OPTIMIZING,
                    selection_version=1,
                    created_by=self.owner_id,
                )
            )
            await db.flush()
            db.add_all(
                RoutePlanDelivery(
                    workspace_id=self.ws_id, route_plan_id=plan_id, delivery_id=d, seq=i
                )
                for i, d in enumerate(delivery_ids)
            )
            db.add_all(
                RoutePlanVehicle(
                    workspace_id=self.ws_id,
                    route_plan_id=plan_id,
                    vehicle_id=self.vehicles[code],
                    seq=i,
                )
                for i, code in enumerate(vehicle_codes)
            )
            limit = min(seed.SOLVER_TIME_LIMIT_S, self.settings.solver_max_time_limit_s)
            db.add(
                OptimizationJob(
                    id=job_id,
                    workspace_id=self.ws_id,
                    route_plan_id=plan_id,
                    plan_selection_version=1,
                    idempotency_key=f"demo-template-{plan_id}",
                    status=JobStatus.QUEUED,
                    attempts=0,
                    cancel_requested=False,
                    solver_params={
                        "time_limit_s": limit,
                        "allow_drops": True,
                        "objective": Objective.DISTANCE.value,
                        "first_solution": "PATH_CHEAPEST_ARC",
                        "metaheuristic": "GUIDED_LOCAL_SEARCH",
                    },
                    created_by=self.owner_id,
                )
            )
            await db.commit()
        status = await run_job_now(self.sessions, self.router, self.settings, job_id)
        if status != JobStatus.COMPLETED:
            raise TemplateBuildError(f"template plan {name} ended {status}")
        return plan_id, job_id, delivery_ids

    async def publish(
        self,
        plan_id: UUID,
        job_id: UUID,
        delivery_ids: list[UUID],
        day: date,
        outcomes: dict[UUID, seed.Outcome],
        *,
        in_progress: bool,
    ) -> None:
        """Write the published state directly (publish() refuses past dates) and the
        sample outcomes. `outcomes` covers the stops that are finished."""
        async with self.sessions() as db:
            plan = await db.get(RoutePlan, plan_id)
            job = await db.get(OptimizationJob, job_id)
            if plan is None or job is None:
                raise TemplateBuildError("template plan or job disappeared")
            start = _at(day, time(6, 0), self.tz)
            job.created_at = start
            job.started_at = start
            job.finished_at = start + timedelta(milliseconds=job.wall_ms or 0)
            plan.status = PlanStatus.IN_PROGRESS if in_progress else PlanStatus.COMPLETED
            plan.published_job_id = job_id
            plan.published_at = _at(day, time(6, 30), self.tz)
            plan.published_by = self.owner_id

            routes = list(
                await db.scalars(
                    select(OptimizedRoute)
                    .where(OptimizedRoute.job_id == job_id)
                    .order_by(OptimizedRoute.kind, OptimizedRoute.seq)
                )
            )
            drivers = itertools.cycle(self.drivers)
            deliveries = {
                d.id: d
                for d in await db.scalars(select(Delivery).where(Delivery.id.in_(delivery_ids)))
            }
            served: set[UUID] = set()
            for route in routes:
                if route.kind != RouteKind.OPTIMIZED:
                    if not in_progress:
                        route.geometry = EMPTY_LINE  # size: only optimized routes are drawn
                    continue
                route.driver_id = next(drivers)
                route.started_at = _at(day, time(8, 0), self.tz)
                stops = list(
                    await db.scalars(
                        select(RouteStop)
                        .where(RouteStop.route_id == route.id)
                        .order_by(RouteStop.seq)
                    )
                )
                last = route.started_at
                for stop in stops:
                    served.add(stop.delivery_id)
                    delivery = deliveries[stop.delivery_id]
                    self._history(db, delivery, DeliveryStatus.ASSIGNED, plan.published_at)
                    self._history(db, delivery, DeliveryStatus.IN_TRANSIT, route.started_at)
                    outcome = outcomes.get(stop.delivery_id)
                    if outcome is None:
                        continue
                    done_at = stop.planned_arrival or last + timedelta(minutes=20)
                    last = done_at
                    stop.status = StopStatus.DELIVERED if outcome.delivered else StopStatus.FAILED
                    stop.failure_reason = outcome.reason
                    stop.completed_at = done_at
                    stop.source = StopSource.SAMPLE
                    self._history(
                        db,
                        delivery,
                        DeliveryStatus.DELIVERED if outcome.delivered else DeliveryStatus.FAILED,
                        done_at,
                        None if outcome.delivered else (outcome.reason or "").replace("_", " "),
                    )
                route.status = RouteStatus.IN_PROGRESS if in_progress else RouteStatus.COMPLETED
                route.completed_at = None if in_progress else last
            # Stops the solver dropped never ran in the sample week: close them out.
            for delivery_id in set(delivery_ids) - served:
                self._history(
                    db,
                    deliveries[delivery_id],
                    DeliveryStatus.CANCELLED,
                    plan.published_at,
                    "Not served in the sample week",
                )
            await db.commit()

    def _history(
        self,
        db: AsyncSession,
        delivery: Delivery,
        to: DeliveryStatus,
        at: datetime | None,
        reason: str | None = None,
    ) -> None:
        db.add(
            DeliveryStatusHistory(
                id=new_id(),
                workspace_id=self.ws_id,
                delivery_id=delivery.id,
                from_status=delivery.status,
                to_status=to,
                reason=reason,
                actor_user_id=self.owner_id,
                created_at=at,
            )
        )
        delivery.status = to
        delivery.updated_at = at or delivery.updated_at

    async def history(self) -> None:
        for day_seed in seed.HISTORY:
            day = self.today + timedelta(days=day_seed.day_offset)
            plan_id, job_id, delivery_ids = await self.solve(
                f"{day:%a %d %b} deliveries", day, day_seed.deliveries, day_seed.vehicle_codes
            )
            outcomes = dict(zip(delivery_ids, day_seed.outcomes, strict=True))
            await self.publish(plan_id, job_id, delivery_ids, day, outcomes, in_progress=False)

    async def morning_run(self) -> None:
        plan_id, job_id, delivery_ids = await self.solve(
            "Morning run", self.today, seed.MORNING_RUN, (seed.MORNING_RUN_VEHICLE,)
        )
        async with self.sessions() as db:
            route = await db.scalar(
                select(OptimizedRoute).where(
                    OptimizedRoute.job_id == job_id, OptimizedRoute.kind == RouteKind.OPTIMIZED
                )
            )
            if route is None:
                raise TemplateBuildError("the morning run has no route")
            first = list(
                await db.scalars(
                    select(RouteStop.delivery_id)
                    .where(RouteStop.route_id == route.id)
                    .order_by(RouteStop.seq)
                    .limit(seed.MORNING_RUN_DONE)
                )
            )
        outcomes = {d: seed.Outcome(True, None) for d in first}
        self.drivers = [self.drivers[0]]  # the linked driver takes the morning run
        await self.publish(plan_id, job_id, delivery_ids, self.today, outcomes, in_progress=True)

    async def today_backlog(self) -> None:
        async with self.sessions() as db:
            self._deliveries(db, seed.TODAY, self.today)
            await db.commit()

    async def ready(self) -> None:
        async with self.sessions() as db:
            ws = await db.get(Workspace, self.ws_id)
            if ws is None:
                raise TemplateBuildError("template workspace disappeared")
            ws.demo_ready_at = _now()
            await db.commit()


async def _build(
    sessions: SessionFactory, router: RoutingProvider, settings: Settings, version: int
) -> UUID:
    builder = _Builder(sessions, router, settings, version)
    try:
        await builder.company()
        await builder.history()
        await builder.morning_run()
        await builder.today_backlog()
        await builder.ready()
    except Exception:
        async with sessions() as db:
            await db.rollback()
            await _delete_workspaces(db, [builder.ws_id])
            await db.commit()
        raise
    return builder.ws_id
