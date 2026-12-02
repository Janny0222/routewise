"""Optimization jobs end to end: submit → worker run → results (Phase 6, Task 3).

The worker loop is not started in tests; each test drives `run_one_job` directly
with a session factory bound to the test transaction.
"""

import time
import uuid
from collections.abc import AsyncIterator, Callable
from contextlib import AbstractAsyncContextManager, asynccontextmanager
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from fastapi import FastAPI
from httpx import AsyncClient
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.domain import JobStatus
from app.models import OptimizationJob, OptimizedRoute
from app.optimization.model import Route, Solution
from app.services import optimization_jobs
from app.services.optimization_jobs import recover_expired, run_one_job
from tests.api.test_route_plans import body, make_vehicle, seed
from tests.conftest import csrf_headers, register
from tests.fakes import FakeRoadRouter

SessionFactory = Callable[[], AbstractAsyncContextManager[AsyncSession]]


@pytest.fixture
def sessions(db_session: AsyncSession) -> SessionFactory:
    @asynccontextmanager
    async def shared() -> AsyncIterator[AsyncSession]:
        yield db_session

    return shared


@pytest.fixture
async def s(client: AsyncClient) -> dict[str, Any]:
    data = await seed(client)
    response = await client.patch(
        f"/api/v1/workspaces/{data['ws']}/settings",
        json={"solver_time_limit_s": 1},
        headers=csrf_headers(client),
    )
    assert response.status_code == 200, response.text
    return data


async def new_plan(client: AsyncClient, s: dict[str, Any], **extra: Any) -> dict[str, Any]:
    response = await client.post(
        f"/api/v1/workspaces/{s['ws']}/route-plans",
        json=body(s, **extra),
        headers=csrf_headers(client),
    )
    assert response.status_code == 201, response.text
    plan: dict[str, Any] = response.json()
    return plan


async def optimize(
    client: AsyncClient, s: dict[str, Any], plan_id: str, key: str | None = None
) -> Any:
    headers = csrf_headers(client)
    if key != "":
        headers["Idempotency-Key"] = key or str(uuid.uuid4())
    return await client.post(
        f"/api/v1/workspaces/{s['ws']}/route-plans/{plan_id}/optimize", headers=headers
    )


async def job(client: AsyncClient, s: dict[str, Any], job_id: str) -> dict[str, Any]:
    got: dict[str, Any] = (
        await client.get(f"/api/v1/workspaces/{s['ws']}/optimization-jobs/{job_id}")
    ).json()
    return got


async def results(client: AsyncClient, s: dict[str, Any], plan_id: str) -> Any:
    return await client.get(f"/api/v1/workspaces/{s['ws']}/route-plans/{plan_id}/results")


async def run(app: FastAPI, sessions: SessionFactory, router: Any = None) -> Any:
    return await run_one_job(sessions, router or FakeRoadRouter(), app.state.settings)


async def test_optimize_end_to_end(
    app: FastAPI, client: AsyncClient, s: dict[str, Any], sessions: SessionFactory
) -> None:
    plan = await new_plan(client, s)
    submitted = await optimize(client, s, plan["id"])
    assert submitted.status_code == 202, submitted.text
    assert submitted.json()["status"] == "queued"
    planned = (await client.get(f"/api/v1/workspaces/{s['ws']}/route-plans/{plan['id']}")).json()
    assert planned["status"] == "optimizing"
    assert planned["active_job"]["id"] == submitted.json()["id"]

    assert await run(app, sessions) is not None

    done = await job(client, s, submitted.json()["id"])
    assert done["status"] == "completed", done
    assert done["time_limit_s"] == 1
    out = (await results(client, s, plan["id"])).json()
    placed = [st["delivery_id"] for r in out["optimized"]["routes"] for st in r["stops"]]
    placed += [u["delivery_id"] for u in out["unassigned"]]
    assert sorted(placed) == sorted(s["ids"].values())
    assert all(r["load_kg"] <= r["capacity_kg"] for r in out["optimized"]["routes"])
    assert all(r["geometry_source"] == "road" for r in out["optimized"]["routes"])
    assert out["baseline"]["routes"], "baseline is stored for the comparison"
    assert all(r["geometry_source"] == "straight_line_estimate" for r in out["baseline"]["routes"])
    cmp = out["comparison"]
    assert (
        cmp["distance_m"]["delta"] == cmp["distance_m"]["optimized"] - cmp["distance_m"]["baseline"]
    )
    assert cmp["like_for_like"] is True
    assert out["stale"] is False
    assert out["optimized"]["cost_centavos"] > 0
    ready = (await client.get(f"/api/v1/workspaces/{s['ws']}/route-plans/{plan['id']}")).json()
    assert ready["status"] == "ready"
    assert ready["active_job"] is None and ready["last_job"]["status"] == "completed"


async def test_idempotent_submit(
    client: AsyncClient, s: dict[str, Any], db_session: AsyncSession
) -> None:
    plan = await new_plan(client, s)

    first = await optimize(client, s, plan["id"], key="same-key")
    again = await optimize(client, s, plan["id"], key="same-key")

    assert first.status_code == again.status_code == 202
    assert first.json()["id"] == again.json()["id"]
    count = len(list(await db_session.scalars(select(OptimizationJob.id))))
    assert count == 1


async def test_second_active_job_conflicts(client: AsyncClient, s: dict[str, Any]) -> None:
    plan = await new_plan(client, s)
    await optimize(client, s, plan["id"])

    second = await optimize(client, s, plan["id"])

    assert second.status_code == 409
    assert second.json()["error"]["code"] == "JOB_ACTIVE"


async def test_missing_idempotency_key_400(client: AsyncClient, s: dict[str, Any]) -> None:
    plan = await new_plan(client, s)

    response = await optimize(client, s, plan["id"], key="")

    assert response.status_code == 400
    assert response.json()["error"]["code"] == "IDEMPOTENCY_KEY_REQUIRED"


async def test_infeasible_fails_with_suggestion(
    app: FastAPI, client: AsyncClient, s: dict[str, Any], sessions: SessionFactory
) -> None:
    tiny = await make_vehicle(client, s["ws"], "T1", capacity_kg="15")
    plan = await new_plan(client, s, vehicle_ids=[tiny])
    submitted = (await optimize(client, s, plan["id"])).json()

    await run(app, sessions)

    failed = await job(client, s, submitted["id"])
    assert failed["status"] == "failed"
    assert failed["error_code"] in {"INFEASIBLE", "NO_SOLUTION_FOUND"}
    assert "allow dropping deliveries or add a vehicle" in failed["error_message"].lower()
    assert (await results(client, s, plan["id"])).status_code == 404
    after = (await client.get(f"/api/v1/workspaces/{s['ws']}/route-plans/{plan['id']}")).json()
    assert after["status"] == "draft"


async def test_drops_listed_as_unassigned(
    app: FastAPI, client: AsyncClient, s: dict[str, Any], sessions: SessionFactory
) -> None:
    tiny = await make_vehicle(client, s["ws"], "T1", capacity_kg="15")
    plan = await new_plan(client, s, vehicle_ids=[tiny], allow_drops=True)
    await optimize(client, s, plan["id"])

    await run(app, sessions)

    out = (await results(client, s, plan["id"])).json()
    assert out["optimized"]["served"] == 1
    assert {u["reason_code"] for u in out["unassigned"]} == {"DROPPED_CAPACITY"}
    assert len(out["unassigned"]) == 2
    assert all(u["reference"].startswith("RP-") for u in out["unassigned"])


async def test_cancel_queued(
    app: FastAPI, client: AsyncClient, s: dict[str, Any], sessions: SessionFactory
) -> None:
    plan = await new_plan(client, s)
    submitted = (await optimize(client, s, plan["id"])).json()

    cancelled = await client.post(
        f"/api/v1/workspaces/{s['ws']}/optimization-jobs/{submitted['id']}/cancel",
        headers=csrf_headers(client),
    )

    assert cancelled.status_code == 202
    assert cancelled.json()["status"] == "cancelled"
    assert await run(app, sessions) is None, "nothing left to claim"
    after = (await client.get(f"/api/v1/workspaces/{s['ws']}/route-plans/{plan['id']}")).json()
    assert after["status"] == "draft"


async def test_cancel_during_solve(
    app: FastAPI,
    client: AsyncClient,
    s: dict[str, Any],
    sessions: SessionFactory,
    db_session: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    plan = await new_plan(client, s)
    submitted = (await optimize(client, s, plan["id"])).json()
    seen_cancel: list[bool] = []

    def slow_solve(problem: Any, should_cancel: Callable[[], bool]) -> Solution:
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline:
            if should_cancel():
                seen_cancel.append(True)
                return Solution("CANCELLED", [], [], None, 0)
            time.sleep(0.02)
        return Solution("NO_SOLUTION_FOUND", [], [], None, 0)

    class CancelAfterMatrix(FakeRoadRouter):
        async def matrix(self, points: Any) -> Any:
            # The user presses Cancel while road distances are being fetched.
            await db_session.execute(
                update(OptimizationJob)
                .where(OptimizationJob.id == uuid.UUID(submitted["id"]))
                .values(cancel_requested=True)
            )
            return await super().matrix(points)

    monkeypatch.setattr(optimization_jobs, "solve", slow_solve)

    await run(app, sessions, CancelAfterMatrix())

    assert seen_cancel == [True], "the solver itself was told to stop"
    assert (await job(client, s, submitted["id"]))["status"] == "cancelled"
    assert (await results(client, s, plan["id"])).status_code == 404


async def test_delivery_cancelled_after_submit_is_unassigned(
    app: FastAPI, client: AsyncClient, s: dict[str, Any], sessions: SessionFactory
) -> None:
    plan = await new_plan(client, s)
    await optimize(client, s, plan["id"])
    await client.post(
        f"/api/v1/workspaces/{s['ws']}/deliveries/{s['ids']['RP-2']}/cancel",
        json={},
        headers=csrf_headers(client),
    )

    await run(app, sessions)

    out = (await results(client, s, plan["id"])).json()
    assert [(u["reference"], u["reason_code"]) for u in out["unassigned"]] == [
        ("RP-2", "NO_LONGER_PLANNABLE")
    ]
    assert out["optimized"]["served"] == 2
    assert out["comparison"]["like_for_like"] is True


async def _expire(db: AsyncSession, job_id: str, attempts: int) -> None:
    await db.execute(
        update(OptimizationJob)
        .where(OptimizationJob.id == uuid.UUID(job_id))
        .values(
            status=JobStatus.PROCESSING,
            attempts=attempts,
            lease_expires_at=datetime.now(UTC) - timedelta(seconds=1),
        )
    )


async def test_expired_lease_requeues_once(
    client: AsyncClient, s: dict[str, Any], db_session: AsyncSession
) -> None:
    plan = await new_plan(client, s)
    submitted = (await optimize(client, s, plan["id"])).json()
    await _expire(db_session, submitted["id"], attempts=1)

    await recover_expired(db_session)

    assert (await job(client, s, submitted["id"]))["status"] == "queued"


async def test_second_expiry_fails_worker_lost(
    client: AsyncClient, s: dict[str, Any], db_session: AsyncSession
) -> None:
    plan = await new_plan(client, s)
    submitted = (await optimize(client, s, plan["id"])).json()
    await _expire(db_session, submitted["id"], attempts=2)

    await recover_expired(db_session)

    lost = await job(client, s, submitted["id"])
    assert lost["status"] == "failed"
    assert lost["error_code"] == "WORKER_LOST"
    assert (await db_session.scalar(select(OptimizedRoute.id))) is None
    after = (await client.get(f"/api/v1/workspaces/{s['ws']}/route-plans/{plan['id']}")).json()
    assert after["status"] == "draft"


async def test_geometry_falls_back_labeled_when_budget_exhausted(
    app: FastAPI,
    client: AsyncClient,
    s: dict[str, Any],
    sessions: SessionFactory,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(app.state.settings, "routing_directions_workspace_daily_budget", 0)
    plan = await new_plan(client, s)
    submitted = (await optimize(client, s, plan["id"])).json()

    await run(app, sessions)

    assert (await job(client, s, submitted["id"]))["status"] == "completed"
    out = (await results(client, s, plan["id"])).json()
    assert {r["geometry_source"] for r in out["optimized"]["routes"]} == {"straight_line_estimate"}


async def test_validation_failure_fails_loudly(
    app: FastAPI,
    client: AsyncClient,
    s: dict[str, Any],
    sessions: SessionFactory,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    plan = await new_plan(client, s)
    submitted = (await optimize(client, s, plan["id"])).json()
    ids = [str(i) for i in s["ids"].values()]

    def overloaded(problem: Any, should_cancel: Callable[[], bool]) -> Solution:
        route = Route(problem.vehicles[0].id, ids, 1, 1, 1, 10**12)
        return Solution("SOLVED", [route], [], 1, 1)

    monkeypatch.setattr(optimization_jobs, "solve", overloaded)

    await run(app, sessions)

    failed = await job(client, s, submitted["id"])
    assert failed["status"] == "failed"
    assert failed["error_code"] == "RESULT_VALIDATION_FAILED"
    assert (await results(client, s, plan["id"])).status_code == 404


async def test_results_stale_after_selection_change(
    app: FastAPI, client: AsyncClient, s: dict[str, Any], sessions: SessionFactory
) -> None:
    plan = await new_plan(client, s)
    await optimize(client, s, plan["id"])
    await run(app, sessions)

    await client.patch(
        f"/api/v1/workspaces/{s['ws']}/route-plans/{plan['id']}",
        json={"delivery_ids": [s["ids"]["RP-1"]]},
        headers=csrf_headers(client),
    )

    out = (await results(client, s, plan["id"])).json()
    assert out["stale"] is True


async def test_plan_busy_while_job_active(client: AsyncClient, s: dict[str, Any]) -> None:
    plan = await new_plan(client, s)
    await optimize(client, s, plan["id"])

    response = await client.patch(
        f"/api/v1/workspaces/{s['ws']}/route-plans/{plan['id']}",
        json={"allow_drops": True},
        headers=csrf_headers(client),
    )

    assert response.status_code == 409
    assert response.json()["error"]["code"] == "PLAN_BUSY"


async def test_job_of_other_workspace_404(
    client: AsyncClient, other_client: AsyncClient, s: dict[str, Any]
) -> None:
    plan = await new_plan(client, s)
    submitted = (await optimize(client, s, plan["id"])).json()
    await register(other_client, email="intruder@example.com")
    other = (
        await other_client.post(
            "/api/v1/workspaces", json={"name": "Other"}, headers=csrf_headers(other_client)
        )
    ).json()["id"]

    for method, path in (("GET", ""), ("POST", "/cancel")):
        response = await other_client.request(
            method,
            f"/api/v1/workspaces/{other}/optimization-jobs/{submitted['id']}{path}",
            headers=csrf_headers(other_client),
        )
        assert response.status_code == 404, (method, path)


# --- final review fixes -------------------------------------------------------------


async def test_reclaimed_job_is_not_overwritten(
    app: FastAPI,
    client: AsyncClient,
    s: dict[str, Any],
    sessions: SessionFactory,
    db_session: AsyncSession,
) -> None:
    """If another worker took the job over (lease expired), this one must not save."""
    plan = await new_plan(client, s)
    submitted = (await optimize(client, s, plan["id"])).json()

    class ReclaimedDuringMatrix(FakeRoadRouter):
        async def matrix(self, points: Any) -> Any:
            await db_session.execute(
                update(OptimizationJob)
                .where(OptimizationJob.id == uuid.UUID(submitted["id"]))
                .values(attempts=OptimizationJob.attempts + 1)
            )
            return await super().matrix(points)

    await run(app, sessions, ReclaimedDuringMatrix())

    assert (await db_session.scalar(select(OptimizedRoute.id))) is None
    assert (await job(client, s, submitted["id"]))["status"] == "processing"


async def test_lease_is_renewed_before_each_road_call(
    app: FastAPI,
    client: AsyncClient,
    s: dict[str, Any],
    sessions: SessionFactory,
    db_session: AsyncSession,
) -> None:
    """Geometry is one directions call per route; each may be slow. The lease must be
    renewed before every call, not only while solving."""
    small = [await make_vehicle(client, s["ws"], f"S{i}", capacity_kg="15") for i in range(3)]
    plan = await new_plan(client, s, vehicle_ids=small)  # 3 × 10 kg → one stop per van
    submitted = (await optimize(client, s, plan["id"])).json()
    job_id = uuid.UUID(submitted["id"])
    leases: list[datetime] = []

    class SlowDirections(FakeRoadRouter):
        async def route(self, waypoints: Any) -> Any:
            value = await db_session.scalar(
                select(OptimizationJob.lease_expires_at).where(OptimizationJob.id == job_id)
            )
            assert value is not None
            leases.append(value)
            # Pretend this call took almost the whole lease.
            await db_session.execute(
                update(OptimizationJob)
                .where(OptimizationJob.id == job_id)
                .values(lease_expires_at=datetime.now(UTC) + timedelta(seconds=1))
            )
            return await super().route(waypoints)

    await run(app, sessions, SlowDirections())

    assert (await job(client, s, submitted["id"]))["status"] == "completed"
    assert len(leases) == 3
    lease_s = app.state.settings.job_lease_s
    for at in leases:
        assert at > datetime.now(UTC) + timedelta(seconds=lease_s - 15)


async def test_cancel_does_not_overwrite_a_job_a_worker_just_claimed(
    client: AsyncClient, s: dict[str, Any], db_session: AsyncSession
) -> None:
    plan = await new_plan(client, s)
    submitted = (await optimize(client, s, plan["id"])).json()
    stale = await db_session.get(OptimizationJob, uuid.UUID(submitted["id"]))
    assert stale is not None and stale.status == JobStatus.QUEUED
    # A worker claims it after the API read the row (the read copy still says queued).
    await db_session.execute(
        update(OptimizationJob)
        .where(OptimizationJob.id == stale.id)
        .values(status=JobStatus.PROCESSING, attempts=1)
        .execution_options(synchronize_session=False)
    )

    await optimization_jobs.cancel(db_session, stale)

    row = (
        await db_session.execute(
            select(OptimizationJob.status, OptimizationJob.cancel_requested).where(
                OptimizationJob.id == stale.id
            )
        )
    ).one()
    assert row.status == JobStatus.PROCESSING
    assert row.cancel_requested is True
