"""The MetroSwift demo template: built once by the real solver path, then cloned."""

from collections.abc import AsyncIterator, Callable
from contextlib import AbstractAsyncContextManager, asynccontextmanager
from datetime import timedelta
from zoneinfo import ZoneInfo

import pytest
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.db.base import new_id
from app.demo import seed as seed_module
from app.demo.template import ensure_template
from app.domain import JobStatus, PlanStatus, RouteKind, RouteStatus, StopSource, StopStatus
from app.integrations.routing.estimate import EstimateRouter
from app.models import (
    Delivery,
    OptimizationJob,
    OptimizedRoute,
    RoutePlan,
    RouteStop,
    Warehouse,
    Workspace,
)
from app.services.optimization_jobs import _now

SessionFactory = Callable[[], AbstractAsyncContextManager[AsyncSession]]


@pytest.fixture
def sessions(db_session: AsyncSession) -> SessionFactory:
    @asynccontextmanager
    async def shared() -> AsyncIterator[AsyncSession]:
        yield db_session

    return shared


@pytest.fixture
def fast(settings: Settings) -> Settings:
    return settings.model_copy(update={"solver_max_time_limit_s": 1})


async def build(sessions: SessionFactory, settings: Settings) -> Workspace:
    template_id = await ensure_template(sessions, EstimateRouter(), settings)
    assert template_id is not None
    async with sessions() as db:
        ws = await db.get(Workspace, template_id)
        assert ws is not None
        return ws


async def plans_of(db: AsyncSession, ws: Workspace) -> list[RoutePlan]:
    return list(
        await db.scalars(
            select(RoutePlan).where(RoutePlan.workspace_id == ws.id).order_by(RoutePlan.plan_date)
        )
    )


async def test_template_builds_real_routes(
    sessions: SessionFactory, fast: Settings, db_session: AsyncSession
) -> None:
    ws = await build(sessions, fast)

    assert ws.demo_ready_at is not None
    assert ws.demo_template_version == seed_module.DEMO_SEED_VERSION
    plans = await plans_of(db_session, ws)
    assert len(plans) == 8
    today = _now().astimezone(ZoneInfo(ws.timezone)).date()
    history = [p for p in plans if p.plan_date != today]
    assert [p.plan_date for p in history] == [today - timedelta(days=n) for n in range(7, 0, -1)]
    assert all(p.status == PlanStatus.COMPLETED for p in history)
    for plan in plans:
        job = await db_session.get(OptimizationJob, plan.published_job_id)
        assert job is not None
        assert job.status == JobStatus.COMPLETED
        assert job.solver_status is not None
        routes = (
            await db_session.scalars(
                select(OptimizedRoute).where(
                    OptimizedRoute.job_id == job.id, OptimizedRoute.kind == RouteKind.OPTIMIZED
                )
            )
        ).all()
        assert routes, f"plan {plan.name} has no solver routes"


async def test_sample_outcomes_are_marked(
    sessions: SessionFactory, fast: Settings, db_session: AsyncSession
) -> None:
    ws = await build(sessions, fast)
    today = _now().astimezone(ZoneInfo(ws.timezone)).date()

    history_jobs = [
        p.published_job_id for p in await plans_of(db_session, ws) if p.plan_date != today
    ]
    stops = (
        await db_session.scalars(
            select(RouteStop)
            .join(OptimizedRoute, OptimizedRoute.id == RouteStop.route_id)
            .where(
                OptimizedRoute.job_id.in_(history_jobs),
                OptimizedRoute.kind == RouteKind.OPTIMIZED,
            )
        )
    ).all()

    assert stops
    assert all(s.status in (StopStatus.DELIVERED, StopStatus.FAILED) for s in stops)
    assert all(s.source == StopSource.SAMPLE for s in stops)
    assert all(s.failure_reason is not None for s in stops if s.status == StopStatus.FAILED)
    assert any(s.status == StopStatus.FAILED for s in stops)


async def test_morning_run_is_in_progress_and_today_is_pending(
    sessions: SessionFactory, fast: Settings, db_session: AsyncSession
) -> None:
    ws = await build(sessions, fast)
    today = _now().astimezone(ZoneInfo(ws.timezone)).date()
    morning = next(p for p in await plans_of(db_session, ws) if p.plan_date == today)

    route = await db_session.scalar(
        select(OptimizedRoute).where(
            OptimizedRoute.job_id == morning.published_job_id,
            OptimizedRoute.kind == RouteKind.OPTIMIZED,
        )
    )
    assert morning.status == PlanStatus.IN_PROGRESS
    assert route is not None and route.status == RouteStatus.IN_PROGRESS
    stops = (
        await db_session.scalars(select(RouteStop).where(RouteStop.route_id == route.id))
    ).all()
    assert len(stops) == 6
    assert sum(s.status == StopStatus.DELIVERED for s in stops) == 2
    pending = await db_session.scalar(
        select(func.count())
        .select_from(Delivery)
        .where(Delivery.workspace_id == ws.id, Delivery.status == "pending")
    )
    assert pending == 25


async def test_template_idempotent(sessions: SessionFactory, fast: Settings) -> None:
    first = await build(sessions, fast)
    second = await build(sessions, fast)

    assert first.id == second.id


async def test_template_rebuilds_on_new_version(
    sessions: SessionFactory,
    fast: Settings,
    db_session: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    old = await build(sessions, fast)
    monkeypatch.setattr(seed_module, "DEMO_SEED_VERSION", seed_module.DEMO_SEED_VERSION + 1)

    new = await build(sessions, fast)

    assert new.id != old.id
    assert new.demo_template_version == seed_module.DEMO_SEED_VERSION
    db_session.expire_all()
    assert await db_session.get(Workspace, old.id) is None


async def test_template_jobs_bypass_queue(
    sessions: SessionFactory, fast: Settings, db_session: AsyncSession
) -> None:
    # A visitor's job queued before the build must still be queued afterwards:
    # the builder runs its own jobs and never claims from the shared queue.
    other = Workspace(id=new_id(), name="Visitor Co", slug=f"visitor-{new_id()}")
    db_session.add(other)
    await db_session.flush()
    depot = Warehouse(workspace_id=other.id, name="Hub", address="Pasig", lat=14.5794, lng=121.0819)
    db_session.add(depot)
    await db_session.flush()
    plan = RoutePlan(
        workspace_id=other.id,
        name="Visitor plan",
        warehouse_id=depot.id,
        status=PlanStatus.OPTIMIZING,
        selection_version=1,
    )
    db_session.add(plan)
    await db_session.flush()
    waiting = OptimizationJob(
        workspace_id=other.id,
        route_plan_id=plan.id,
        plan_selection_version=1,
        idempotency_key="visitor-job",
        status=JobStatus.QUEUED,
        attempts=0,
        cancel_requested=False,
        solver_params={"time_limit_s": 1},
    )
    db_session.add(waiting)
    await db_session.commit()

    await build(sessions, fast)

    await db_session.refresh(waiting)
    assert waiting.status == JobStatus.QUEUED
    assert waiting.attempts == 0
