"""Reports from real records (Phase 7c).

Deliveries and fleet count the routes of *dispatched* plans (published, in progress,
completed) by plan date, through each plan's `published_job_id`, so an optimized-but-
never-published plan isn't counted as operations. Optimization counts runs by when
they were started. Every query is an aggregate over one workspace.
"""

from collections import defaultdict
from datetime import UTC, date, datetime, time, timedelta
from typing import Any
from uuid import UUID
from zoneinfo import ZoneInfo

from sqlalchemy import Float, and_, cast, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppError
from app.domain import (
    DISPATCHED_PLAN_STATUSES,
    JobStatus,
    RouteKind,
    RouteStatus,
    StopSource,
    StopStatus,
)
from app.models import (
    Delivery,
    OptimizationJob,
    OptimizedRoute,
    RoutePlan,
    RouteStop,
    UnassignedDelivery,
    Vehicle,
)
from app.schemas.reports import (
    Count,
    DeliveriesReport,
    DeliveryDay,
    DeliveryTotals,
    FleetReport,
    FleetRow,
    OnTime,
    OptimizationReport,
    Runs,
    Savings,
)

MAX_DAYS = 92
DEFAULT_DAYS = 7


def parse_range(from_: date | None, to: date | None, today: date) -> tuple[date, date]:
    """Inclusive date range; default the last 7 days ending today; at most 92 days."""
    end = to or today
    start = from_ or end - timedelta(days=DEFAULT_DAYS - 1)
    if start > end or (end - start).days + 1 > MAX_DAYS:
        raise AppError(
            422, "RANGE_INVALID", f"Pick a start on or before the end, up to {MAX_DAYS} days."
        )
    return start, end


def local_today(timezone: str) -> date:
    return datetime.now(ZoneInfo(timezone)).date()


def _days(start: date, end: date) -> list[date]:
    return [start + timedelta(days=i) for i in range((end - start).days + 1)]


def _dispatched(workspace_id: UUID, start: date, end: date) -> Any:
    """Optimized routes of dispatched plans dated in the range (join condition + filter)."""
    return and_(
        RoutePlan.workspace_id == workspace_id,
        RoutePlan.status.in_(DISPATCHED_PLAN_STATUSES),
        RoutePlan.plan_date >= start,
        RoutePlan.plan_date <= end,
        OptimizedRoute.job_id == RoutePlan.published_job_id,
        OptimizedRoute.kind == RouteKind.OPTIMIZED,
    )


def _counts(rows: Any) -> list[Count]:
    return sorted(
        (Count(key=str(k), count=int(c)) for k, c in rows if k is not None),
        key=lambda c: (-c.count, c.key),
    )


async def deliveries(
    db: AsyncSession, workspace_id: UUID, start: date, end: date
) -> DeliveriesReport:
    delivered = RouteStop.status == StopStatus.DELIVERED
    failed = RouteStop.status == StopStatus.FAILED
    pending = RouteStop.status == StopStatus.PENDING
    has_window = or_(Delivery.window_start.is_not(None), Delivery.window_end.is_not(None))
    on_time = or_(Delivery.window_end.is_(None), RouteStop.completed_at <= Delivery.window_end)
    base = (
        select()
        .select_from(RouteStop)
        .join(OptimizedRoute, OptimizedRoute.id == RouteStop.route_id)
        .join(RoutePlan, _dispatched(workspace_id, start, end))
        .join(Delivery, Delivery.id == RouteStop.delivery_id)
    )
    per_day = await db.execute(
        base.add_columns(
            RoutePlan.plan_date,
            func.count().filter(delivered),
            func.count().filter(failed),
            func.count().filter(pending),
            func.count().filter(delivered, has_window),
            func.count().filter(delivered, has_window, on_time),
            func.count().filter(RouteStop.source == StopSource.SAMPLE),
        ).group_by(RoutePlan.plan_date)
    )
    days: dict[date, tuple[int, int, int]] = {}
    with_window = timely = sample = 0
    for day, d, f, p, w, t, s in per_day:
        days[day] = (d, f, p)
        with_window += w
        timely += t
        sample += s
    reasons = await db.execute(
        base.add_columns(RouteStop.failure_reason, func.count())
        .where(failed)
        .group_by(RouteStop.failure_reason)
    )
    totals = DeliveryTotals(
        delivered=sum(v[0] for v in days.values()),
        failed=sum(v[1] for v in days.values()),
        pending=sum(v[2] for v in days.values()),
        stops=sum(sum(v) for v in days.values()),
    )
    return DeliveriesReport(
        from_=start,
        to=end,
        totals=totals,
        completion_rate=totals.delivered / totals.stops if totals.stops else None,
        on_time=OnTime(with_window=with_window, on_time=timely),
        by_day=[
            DeliveryDay(day=day, delivered=v[0], failed=v[1], pending=v[2])
            for day in _days(start, end)
            for v in [days.get(day, (0, 0, 0))]
        ],
        failure_reasons=_counts((r.value if r else None, c) for r, c in reasons),
        includes_sample=sample > 0,
    )


async def fleet(db: AsyncSession, workspace_id: UUID, start: date, end: date) -> FleetReport:
    capacity_g = Vehicle.capacity_kg * 1000
    load_share = func.avg(
        cast(OptimizedRoute.load_g, Float) / cast(capacity_g, Float) * 100
    ).filter(Vehicle.capacity_kg > 0)
    routes = select(OptimizedRoute.id).join(RoutePlan, _dispatched(workspace_id, start, end))
    stop_counts = (
        select(RouteStop.route_id, func.count().label("n"))
        .where(RouteStop.route_id.in_(routes))
        .group_by(RouteStop.route_id)
        .subquery()
    )
    rows = await db.execute(
        select(
            OptimizedRoute.vehicle_id,
            func.max(Vehicle.name),
            func.count(),
            func.count().filter(OptimizedRoute.status == RouteStatus.COMPLETED),
            func.coalesce(func.sum(stop_counts.c.n), 0),
            func.sum(OptimizedRoute.distance_m),
            func.sum(OptimizedRoute.drive_s + OptimizedRoute.service_s),
            load_share,
            func.sum(OptimizedRoute.cost_centavos),
            func.count().filter(Vehicle.capacity_kg > 0),
        )
        .select_from(OptimizedRoute)
        .join(RoutePlan, _dispatched(workspace_id, start, end))
        .outerjoin(Vehicle, Vehicle.id == OptimizedRoute.vehicle_id)
        .outerjoin(stop_counts, stop_counts.c.route_id == OptimizedRoute.id)
        .group_by(OptimizedRoute.vehicle_id)
    )
    vehicles: list[FleetRow] = []
    weighted = 0.0
    with_capacity = 0
    for vid, name, n, done, stops, dist, dur, load, cost, capped in rows:
        vehicles.append(
            FleetRow(
                vehicle_id=vid,
                name=name or "Removed vehicle",
                routes=n,
                completed_routes=done,
                stops=int(stops),
                planned_distance_m=int(dist or 0),
                planned_duration_s=int(dur or 0),
                avg_load_pct=float(load) if load is not None else None,
                estimated_cost_centavos=int(cost or 0),
            )
        )
        if load is not None:
            weighted += float(load) * capped
            with_capacity += capped
    vehicles.sort(key=lambda v: (-v.planned_distance_m, v.name))
    totals = FleetRow(
        vehicle_id=None,
        name="All vehicles",
        routes=sum(v.routes for v in vehicles),
        completed_routes=sum(v.completed_routes for v in vehicles),
        stops=sum(v.stops for v in vehicles),
        planned_distance_m=sum(v.planned_distance_m for v in vehicles),
        planned_duration_s=sum(v.planned_duration_s for v in vehicles),
        avg_load_pct=weighted / with_capacity if with_capacity else None,
        estimated_cost_centavos=sum(v.estimated_cost_centavos for v in vehicles),
    )
    sample = await db.scalar(
        select(RouteStop.id)
        .where(RouteStop.route_id.in_(routes), RouteStop.source == StopSource.SAMPLE)
        .limit(1)
    )
    return FleetReport(
        from_=start, to=end, vehicles=vehicles, totals=totals, includes_sample=sample is not None
    )


def _utc_bounds(start: date, end: date, timezone: str) -> tuple[datetime, datetime]:
    """[start 00:00, end+1 00:00) in the workspace's zone, as UTC instants."""
    zone = ZoneInfo(timezone)
    lo = datetime.combine(start, time(), zone).astimezone(UTC)
    hi = datetime.combine(end + timedelta(days=1), time(), zone).astimezone(UTC)
    return lo, hi


async def optimization(
    db: AsyncSession, workspace_id: UUID, timezone: str, start: date, end: date
) -> OptimizationReport:
    lo, hi = _utc_bounds(start, end, timezone)
    in_range = and_(
        OptimizationJob.workspace_id == workspace_id,
        OptimizationJob.created_at >= lo,
        OptimizationJob.created_at < hi,
    )
    status = OptimizationJob.status
    runs_row = (
        await db.execute(
            select(
                func.count(),
                func.count().filter(status == JobStatus.COMPLETED),
                func.count().filter(status == JobStatus.FAILED),
                func.count().filter(status == JobStatus.CANCELLED),
                func.avg(OptimizationJob.wall_ms).filter(status == JobStatus.COMPLETED),
            ).where(in_range)
        )
    ).one()
    failures = await db.execute(
        select(OptimizationJob.error_code, func.count())
        .where(in_range, status == JobStatus.FAILED)
        .group_by(OptimizationJob.error_code)
    )
    objective = func.coalesce(OptimizationJob.solver_params["objective"].astext, "not_recorded")
    objectives = await db.execute(
        select(objective, func.count()).where(in_range).group_by(objective)
    )

    completed = select(OptimizationJob.id).where(in_range, status == JobStatus.COMPLETED)
    sums = await db.execute(
        select(
            OptimizedRoute.job_id,
            OptimizedRoute.kind,
            func.sum(OptimizedRoute.distance_m),
            func.sum(OptimizedRoute.drive_s + OptimizedRoute.service_s),
            func.sum(OptimizedRoute.cost_centavos),
        )
        .where(OptimizedRoute.job_id.in_(completed))
        .group_by(OptimizedRoute.job_id, OptimizedRoute.kind)
    )
    served = await db.execute(
        select(OptimizedRoute.job_id, OptimizedRoute.kind, func.count(RouteStop.id))
        .join(RouteStop, RouteStop.route_id == OptimizedRoute.id)
        .where(OptimizedRoute.job_id.in_(completed))
        .group_by(OptimizedRoute.job_id, OptimizedRoute.kind)
    )
    totals: dict[UUID, dict[RouteKind, tuple[int, int, int]]] = defaultdict(dict)
    for job_id, kind, dist, dur, cost in sums:
        totals[job_id][kind] = (int(dist or 0), int(dur or 0), int(cost or 0))
    counts: dict[UUID, dict[RouteKind, int]] = defaultdict(dict)
    for job_id, kind, n in served:
        counts[job_id][kind] = int(n)
    compared = skipped = 0
    saved = [0, 0, 0]
    for job_id in await db.scalars(completed):
        opt, base = RouteKind.OPTIMIZED, RouteKind.BASELINE
        if counts[job_id].get(opt, 0) != counts[job_id].get(base, 0):
            skipped += 1
            continue
        compared += 1
        o = totals[job_id].get(opt, (0, 0, 0))
        b = totals[job_id].get(base, (0, 0, 0))
        for i in range(3):
            saved[i] += b[i] - o[i]
    unassigned = await db.execute(
        select(UnassignedDelivery.reason_code, func.count())
        .where(
            UnassignedDelivery.job_id.in_(completed),
            UnassignedDelivery.kind == RouteKind.OPTIMIZED,
        )
        .group_by(UnassignedDelivery.reason_code)
    )
    total, done, failed, cancelled, avg_ms = runs_row
    return OptimizationReport(
        from_=start,
        to=end,
        runs=Runs(total=total, completed=done, failed=failed, cancelled=cancelled),
        avg_solve_ms=round(avg_ms) if avg_ms is not None else None,
        failure_codes=_counts(failures),
        savings=Savings(
            compared_runs=compared,
            skipped_runs=skipped,
            distance_m=saved[0],
            duration_s=saved[1],
            cost_centavos=saved[2],
        ),
        unassigned_reasons=_counts(unassigned),
        objectives=_counts(objectives),
    )
