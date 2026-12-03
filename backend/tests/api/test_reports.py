"""Phase 7c, Task 2: reports from real records."""

from collections.abc import AsyncIterator, Callable
from contextlib import AbstractAsyncContextManager, asynccontextmanager
from datetime import timedelta
from typing import Any

import pytest
from fastapi import FastAPI
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.services.optimization_jobs import run_one_job
from tests.api.dispatch_helpers import (
    driver_record,
    optimized_plan,
    publish,
    tiny_vans,
    today,
    world,
)
from tests.api.test_route_plans import body, make_vehicle
from tests.conftest import create_workspace, csrf_headers, make_client, register
from tests.fakes import FakeRoadRouter

SessionFactory = Callable[[], AbstractAsyncContextManager[AsyncSession]]


@pytest.fixture
def sessions(db_session: AsyncSession) -> SessionFactory:
    @asynccontextmanager
    async def shared() -> AsyncIterator[AsyncSession]:
        yield db_session

    return shared


@pytest.fixture
async def r(app: FastAPI, client: AsyncClient, sessions: SessionFactory) -> dict[str, Any]:
    """RP-1 (with a delivery window covering today), RP-2, RP-3 on three one-stop
    routes; optimized, not yet published."""
    s = await world(client)
    window = await client.patch(
        f"/api/v1/workspaces/{s['ws']}/deliveries/{s['ids']['RP-1']}",
        json={
            "window_start": f"{today()}T08:00:00+08:00",
            "window_end": f"{today()}T23:59:00+08:00",
        },
        headers=csrf_headers(client),
    )
    assert window.status_code == 200, window.text
    drivers = [await driver_record(client, s["ws"], f"D{i}", None) for i in range(3)]
    vans = await tiny_vans(client, s["ws"], 3)
    plan = await optimized_plan(app, client, sessions, s, vans)
    return {**s, "owner": client, "plan": plan, "drivers": drivers, "sessions": sessions}


def url(r: dict[str, Any], path: str) -> str:
    return f"/api/v1/workspaces/{r['ws']}{path}"


async def report(c: AsyncClient, r: dict[str, Any], name: str, **q: str) -> dict[str, Any]:
    query = "&".join(f"{k}={v}" for k, v in q.items())
    response = await c.get(url(r, f"/reports/{name}?{query}"))
    assert response.status_code == 200, response.text
    got: dict[str, Any] = response.json()
    return got


async def publish_and_run(r: dict[str, Any]) -> dict[str, dict[str, Any]]:
    """Publish; deliver RP-1, fail RP-2 (customer absent), leave RP-3. Returns the
    published routes by their stop's reference."""
    owner = r["owner"]
    published = await publish(
        owner,
        r["ws"],
        r["plan"]["id"],
        [
            {"vehicle_id": route["vehicle_id"], "driver_id": r["drivers"][i]}
            for i, route in enumerate(r["plan"]["routes"])
        ],
    )
    assert published.status_code == 200, published.text
    results = (await owner.get(url(r, f"/route-plans/{r['plan']['id']}/results"))).json()
    by_ref = {route["stops"][0]["reference"]: route for route in results["optimized"]["routes"]}
    for ref, outcome in (
        ("RP-1", {"status": "delivered"}),
        ("RP-2", {"status": "failed", "reason": "customer_absent"}),
    ):
        route = by_ref[ref]
        started = await owner.post(
            url(r, f"/routes/{route['route_id']}/start"), headers=csrf_headers(owner)
        )
        assert started.status_code == 200, started.text
        marked = await owner.post(
            url(r, f"/route-stops/{route['stops'][0]['stop_id']}/status"),
            json=outcome,
            headers=csrf_headers(owner),
        )
        assert marked.status_code == 200, marked.text
    return by_ref


async def test_deliveries_report_counts_recorded_outcomes(r: dict[str, Any]) -> None:
    await publish_and_run(r)

    got = await report(r["owner"], r, "deliveries")

    assert got["from"] == str(today() - timedelta(days=6)) and got["to"] == str(today())
    assert got["totals"] == {"stops": 3, "delivered": 1, "failed": 1, "pending": 1}
    assert got["completion_rate"] == pytest.approx(1 / 3)
    assert got["on_time"] == {"with_window": 1, "on_time": 1}
    assert got["failure_reasons"] == [{"key": "customer_absent", "count": 1}]
    assert len(got["by_day"]) == 7
    assert got["by_day"][-1] == {"day": str(today()), "delivered": 1, "failed": 1, "pending": 1}
    assert all(d["delivered"] == d["failed"] == d["pending"] == 0 for d in got["by_day"][:-1])


async def test_unpublished_plans_are_not_counted(r: dict[str, Any]) -> None:
    deliveries = await report(r["owner"], r, "deliveries")
    fleet = await report(r["owner"], r, "fleet")

    assert deliveries["totals"]["stops"] == 0
    assert deliveries["completion_rate"] is None
    assert fleet["vehicles"] == [] and fleet["totals"]["routes"] == 0


async def test_fleet_report_sums_planned_figures(r: dict[str, Any]) -> None:
    by_ref = await publish_and_run(r)
    routes = list(by_ref.values())

    got = await report(r["owner"], r, "fleet")

    assert len(got["vehicles"]) == 3
    totals = got["totals"]
    assert totals["routes"] == 3 and totals["stops"] == 3
    assert totals["completed_routes"] == 2
    assert totals["planned_distance_m"] == sum(x["distance_m"] for x in routes)
    assert totals["planned_duration_s"] == sum(x["drive_s"] + x["service_s"] for x in routes)
    assert totals["estimated_cost_centavos"] == sum(x["cost_centavos"] for x in routes)
    row = next(v for v in got["vehicles"] if v["vehicle_id"] == by_ref["RP-1"]["vehicle_id"])
    assert row["name"] == by_ref["RP-1"]["vehicle_name"]
    assert row["routes"] == 1 and row["completed_routes"] == 1 and row["stops"] == 1
    assert row["avg_load_pct"] == pytest.approx(10 / 15 * 100)
    assert totals["avg_load_pct"] == pytest.approx(10 / 15 * 100)


async def test_optimization_report_runs_and_like_for_like_savings(
    app: FastAPI, r: dict[str, Any]
) -> None:
    owner = r["owner"]
    results = (await owner.get(url(r, f"/route-plans/{r['plan']['id']}/results"))).json()
    tiny = await make_vehicle(owner, r["ws"], "ONE", capacity_kg="15")
    plan = (
        await owner.post(
            url(r, "/route-plans"),
            json=body(r, vehicle_ids=[tiny], name="Too small"),
            headers=csrf_headers(owner),
        )
    ).json()
    submitted = await owner.post(
        url(r, f"/route-plans/{plan['id']}/optimize"),
        headers={**csrf_headers(owner), "Idempotency-Key": "too-small"},
    )
    assert submitted.status_code == 202, submitted.text
    await run_one_job(r["sessions"], FakeRoadRouter(), app.state.settings)

    got = await report(owner, r, "optimization")

    assert got["runs"] == {"total": 2, "completed": 1, "failed": 1, "cancelled": 0}
    assert got["avg_solve_ms"] == results["wall_ms"]
    assert len(got["failure_codes"]) == 1
    assert got["failure_codes"][0]["key"] in {"INFEASIBLE", "NO_SOLUTION_FOUND"}
    comparison = results["comparison"]
    savings = got["savings"]
    if comparison["like_for_like"]:
        assert (savings["compared_runs"], savings["skipped_runs"]) == (1, 0)
        assert savings["distance_m"] == -comparison["distance_m"]["delta"]
        assert savings["duration_s"] == -comparison["duration_s"]["delta"]
        assert savings["cost_centavos"] == -comparison["cost_centavos"]["delta"]
    else:
        assert (savings["compared_runs"], savings["skipped_runs"]) == (0, 1)
        assert savings["distance_m"] == 0
    assert got["unassigned_reasons"] == []
    assert got["objectives"] == [{"key": "distance", "count": 2}]


async def test_savings_skip_runs_that_served_different_stops(
    r: dict[str, Any], db_session: AsyncSession
) -> None:
    from sqlalchemy import delete, select

    from app.domain import RouteKind
    from app.models import OptimizedRoute, RouteStop

    # Make the baseline serve one stop fewer than the optimized routes.
    baseline = await db_session.scalars(
        select(OptimizedRoute.id).where(OptimizedRoute.kind == RouteKind.BASELINE).limit(1)
    )
    route_id = baseline.one()
    await db_session.execute(delete(RouteStop).where(RouteStop.route_id == route_id))
    await db_session.flush()

    got = await report(r["owner"], r, "optimization")

    assert got["savings"] == {
        "compared_runs": 0,
        "skipped_runs": 1,
        "distance_m": 0,
        "duration_s": 0,
        "cost_centavos": 0,
    }


async def test_objective_used_is_recorded(app: FastAPI, r: dict[str, Any]) -> None:
    owner = r["owner"]
    vans = [route["vehicle_id"] for route in r["plan"]["routes"]]
    plan = (
        await owner.post(
            url(r, "/route-plans"),
            json=body(r, vehicle_ids=vans, name="Fast", objective="time"),
            headers=csrf_headers(owner),
        )
    ).json()
    submitted = await owner.post(
        url(r, f"/route-plans/{plan['id']}/optimize"),
        headers={**csrf_headers(owner), "Idempotency-Key": "fast"},
    )
    assert submitted.status_code == 202, submitted.text
    await run_one_job(r["sessions"], FakeRoadRouter(), app.state.settings)

    got = await report(owner, r, "optimization")

    assert sorted(got["objectives"], key=lambda c: c["key"]) == [
        {"key": "distance", "count": 1},
        {"key": "time", "count": 1},
    ]


async def test_range_is_inclusive_by_plan_date(r: dict[str, Any]) -> None:
    await publish_and_run(r)
    t = today()

    on = await report(r["owner"], r, "deliveries", **{"from": str(t), "to": str(t)})
    before = await report(
        r["owner"],
        r,
        "deliveries",
        **{"from": str(t - timedelta(days=3)), "to": str(t - timedelta(days=1))},
    )
    after = await report(
        r["owner"],
        r,
        "deliveries",
        **{"from": str(t + timedelta(days=1)), "to": str(t + timedelta(days=2))},
    )

    assert on["totals"]["stops"] == 3 and len(on["by_day"]) == 1
    assert before["totals"]["stops"] == 0 and len(before["by_day"]) == 3
    assert after["totals"]["stops"] == 0


async def test_range_invalid_422(r: dict[str, Any]) -> None:
    t = today()
    for frm, to in ((t - timedelta(days=92), t), (t, t - timedelta(days=1))):
        for name in ("deliveries", "fleet", "optimization"):
            response = await r["owner"].get(url(r, f"/reports/{name}?from={frm}&to={to}"))
            assert response.status_code == 422, (name, frm, to)
            assert response.json()["error"]["code"] == "RANGE_INVALID"
    ok = await r["owner"].get(url(r, f"/reports/fleet?from={t - timedelta(days=91)}&to={t}"))
    assert ok.status_code == 200, "92 days is allowed"


async def test_empty_workspace_reports_zeroes(app: FastAPI) -> None:
    async with make_client(app) as c:
        await register(c, email="empty@example.com")
        ws = str((await create_workspace(c, "Empty Co"))["id"])
        deliveries = (await c.get(f"/api/v1/workspaces/{ws}/reports/deliveries")).json()
        fleet = (await c.get(f"/api/v1/workspaces/{ws}/reports/fleet")).json()
        optimization = (await c.get(f"/api/v1/workspaces/{ws}/reports/optimization")).json()

    assert deliveries["totals"] == {"stops": 0, "delivered": 0, "failed": 0, "pending": 0}
    assert deliveries["completion_rate"] is None
    assert deliveries["on_time"] == {"with_window": 0, "on_time": 0}
    assert fleet["vehicles"] == []
    assert fleet["totals"]["avg_load_pct"] is None
    assert optimization["runs"] == {"total": 0, "completed": 0, "failed": 0, "cancelled": 0}
    assert optimization["avg_solve_ms"] is None
    assert optimization["savings"]["compared_runs"] == 0


async def test_reports_are_workspace_scoped(app: FastAPI, r: dict[str, Any]) -> None:
    await publish_and_run(r)
    async with make_client(app) as c:
        await register(c, email="other@example.com")
        ws = str((await create_workspace(c, "Other Co"))["id"])
        theirs = (await c.get(f"/api/v1/workspaces/{ws}/reports/deliveries")).json()
        runs = (await c.get(f"/api/v1/workspaces/{ws}/reports/optimization")).json()
        crossed = await c.get(url(r, "/reports/deliveries"))

    assert theirs["totals"]["stops"] == 0
    assert runs["runs"]["total"] == 0
    assert crossed.status_code == 404


async def join(c: AsyncClient, r: dict[str, Any], role: str, email: str) -> None:
    owner = r["owner"]
    invite = await owner.post(
        url(r, "/invitations"), json={"email": email, "role": role}, headers=csrf_headers(owner)
    )
    assert invite.status_code == 201, invite.text
    await register(c, email=email)
    token = invite.json()["accept_url"].rsplit("/", 1)[1]
    accepted = await c.post(f"/api/v1/invitations/{token}/accept", headers=csrf_headers(c))
    assert accepted.status_code < 300, accepted.text


async def test_driver_cannot_read_reports_403(app: FastAPI, r: dict[str, Any]) -> None:
    async with make_client(app) as c:
        await join(c, r, "driver", "drv@example.com")
        for name in ("deliveries", "fleet", "optimization"):
            assert (await c.get(url(r, f"/reports/{name}"))).status_code == 403


async def test_viewer_can_read_reports(app: FastAPI, r: dict[str, Any]) -> None:
    async with make_client(app) as c:
        await join(c, r, "viewer", "view@example.com")
        for name in ("deliveries", "fleet", "optimization"):
            assert (await c.get(url(r, f"/reports/{name}"))).status_code == 200
