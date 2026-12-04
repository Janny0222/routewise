"""One-click demo: sandbox clones of the MetroSwift template, switching, limits, purge."""

from collections.abc import AsyncIterator, Callable
from contextlib import AbstractAsyncContextManager, asynccontextmanager
from datetime import UTC, date, datetime, timedelta
from typing import Any
from uuid import UUID
from zoneinfo import ZoneInfo

import pytest
from fastapi import FastAPI
from httpx import AsyncClient
from pydantic import SecretStr
from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.errors import AppError
from app.core.rate_limit import FixedWindowLimiter
from app.demo import clone as clone_module
from app.demo.purge import purge_expired
from app.demo.template import ensure_template
from app.domain import JobStatus
from app.integrations.routing.estimate import EstimateRouter
from app.models import OptimizationJob, User, Workspace
from app.services.optimization_jobs import run_one_job
from app.services.routing import RoutingGateway
from tests.conftest import create_workspace, csrf_headers, make_client, register

SessionFactory = Callable[[], AbstractAsyncContextManager[AsyncSession]]

TENANT_TABLES = [
    "warehouses",
    "drivers",
    "vehicles",
    "deliveries",
    "delivery_status_history",
    "route_plans",
    "route_plan_deliveries",
    "route_plan_vehicles",
    "optimization_jobs",
    "optimized_routes",
    "route_stops",
    "unassigned_deliveries",
    "workspace_settings",
    "workspace_members",
]
#: Columns that point at another tenant row (not users).
REF_COLUMNS = {
    "warehouse_id",
    "driver_id",
    "vehicle_id",
    "delivery_id",
    "route_plan_id",
    "published_job_id",
    "job_id",
    "route_id",
}


PROXY_SECRET = "p" * 32


@pytest.fixture
def settings(settings: Settings) -> Settings:
    # Behind the proxy, so each test "visitor" can come from its own client IP.
    return settings.model_copy(
        update={"trust_proxy": True, "proxy_secret": SecretStr(PROXY_SECRET)}
    )


@pytest.fixture
def sessions(db_session: AsyncSession) -> SessionFactory:
    @asynccontextmanager
    async def shared() -> AsyncIterator[AsyncSession]:
        yield db_session

    return shared


@pytest.fixture
async def template(sessions: SessionFactory, settings: Settings) -> UUID:
    fast = settings.model_copy(update={"solver_max_time_limit_s": 1})
    template_id = await ensure_template(sessions, EstimateRouter(), fast)
    assert template_id is not None
    return template_id


async def start(client: AsyncClient, ip: str = "203.0.113.10") -> Any:
    return await client.post(
        "/api/v1/demo",
        headers={"x-routewise-client-ip": ip, "x-proxy-secret": PROXY_SECRET},
    )


async def test_demo_health_ok(client: AsyncClient) -> None:
    response = await client.get("/api/v1/demo/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


async def test_demo_start_signs_in_owner_of_fresh_sandbox(
    client: AsyncClient, template: UUID, db_session: AsyncSession
) -> None:
    response = await start(client)

    assert response.status_code == 201, response.text
    body = response.json()
    me = (await client.get("/api/v1/auth/me")).json()
    assert me["user"]["is_guest"] is True
    assert [m["role"] for m in me["memberships"]] == ["owner"]
    assert me["memberships"][0]["workspace_id"] == body["workspace_id"]
    ws = await db_session.get(Workspace, UUID(body["workspace_id"]))
    assert ws is not None and ws.demo_expires_at is not None
    remaining = ws.demo_expires_at - datetime.now(UTC)
    assert timedelta(days=6, hours=23) < remaining <= timedelta(days=7)
    assert ws.id != template


async def test_clone_has_no_template_refs(
    client: AsyncClient, template: UUID, db_session: AsyncSession
) -> None:
    sandbox = UUID((await start(client)).json()["workspace_id"])

    for table in TENANT_TABLES:
        columns = {
            r[0]
            for r in await db_session.execute(
                text("select column_name from information_schema.columns where table_name = :t"),
                {"t": table},
            )
        }
        counts = [
            await db_session.scalar(
                text(f"select count(*) from {table} where workspace_id = :w"),  # noqa: S608
                {"w": ws},
            )
            for ws in (sandbox, template)
        ]
        if table == "workspace_members":
            assert counts == [2, 1], counts  # visitor + guest driver; template owner
        else:
            assert counts[0] == counts[1], f"{table}: {counts}"
        for col in (columns & REF_COLUMNS) | ({"id"} & columns):
            leaked = await db_session.scalar(
                text(
                    f"select count(*) from {table} s where s.workspace_id = :s and s.{col} in "  # noqa: S608
                    f"(select t.{col} from {table} t where t.workspace_id = :t)"
                ),
                {"s": sandbox, "t": template},
            )
            assert leaked == 0, f"{table}.{col} points into the template"


async def test_clone_dates_follow_workspace_today(
    client: AsyncClient,
    template: UUID,
    db_session: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # 16:30 UTC on Dec 2 is 00:30 on Dec 3 in Manila: "today" is the Manila day.
    frozen = datetime(2026, 12, 2, 16, 30, tzinfo=UTC)
    monkeypatch.setattr(clone_module, "_now", lambda: frozen)
    sandbox = (await start(client)).json()["workspace_id"]

    dates = [
        r[0]
        for r in await db_session.execute(
            text("select plan_date from route_plans where workspace_id = :s order by plan_date"),
            {"s": UUID(sandbox)},
        )
    ]
    assert dates[-1] == date(2026, 12, 3)
    assert dates[:-1] == [date(2026, 11, 26) + timedelta(days=n) for n in range(7)]
    report = (
        await client.get(
            f"/api/v1/workspaces/{sandbox}/reports/deliveries",
            params={"from": "2026-11-26", "to": "2026-12-02"},
        )
    ).json()
    assert report["totals"]["delivered"] > 0
    assert report["includes_sample"] is True


async def test_reports_flag_sample_history_only_on_sandboxes(
    client: AsyncClient, other_client: AsyncClient, template: UUID
) -> None:
    sandbox = (await start(client)).json()["workspace_id"]
    await register(other_client, email="real@example.com")
    real = (await create_workspace(other_client))["id"]

    demo_report = (await client.get(f"/api/v1/workspaces/{sandbox}/reports/deliveries")).json()
    real_report = (await other_client.get(f"/api/v1/workspaces/{real}/reports/deliveries")).json()

    assert demo_report["includes_sample"] is True
    assert real_report["includes_sample"] is False


async def test_switch_to_driver_shows_morning_run(client: AsyncClient, template: UUID) -> None:
    sandbox = (await start(client)).json()["workspace_id"]

    switched = await client.post("/api/v1/demo/switch", headers=csrf_headers(client))
    today = datetime.now(ZoneInfo("Asia/Manila")).date().isoformat()
    routes = (
        await client.get(f"/api/v1/workspaces/{sandbox}/me/routes", params={"date": today})
    ).json()
    back = await client.post("/api/v1/demo/switch", headers=csrf_headers(client))
    me = (await client.get("/api/v1/auth/me")).json()

    assert switched.status_code == 200, switched.text
    assert switched.json()["memberships"][0]["role"] == "driver"
    assert len(routes) == 1
    route = routes[0]
    assert route["status"] == "in_progress"
    assert route["sample"] is True
    assert sum(s["status"] == "delivered" for s in route["stops"]) == 2
    assert len(route["stops"]) == 6
    assert back.status_code == 200
    assert me["memberships"][0]["role"] == "owner"


async def test_switch_refused_for_real_user(client: AsyncClient) -> None:
    await register(client)

    response = await client.post("/api/v1/demo/switch", headers=csrf_headers(client))

    assert response.status_code == 403
    assert response.json()["error"]["code"] == "GUEST_NOT_ALLOWED"


async def test_demo_rate_limited_per_ip(app: FastAPI, template: UUID) -> None:
    statuses = []
    for _ in range(4):
        async with make_client(app) as c:
            statuses.append((await start(c, ip="198.51.100.7")).status_code)
    async with make_client(app) as c:
        other_ip = (await start(c, ip="198.51.100.8")).status_code

    assert statuses == [201, 201, 201, 429]
    assert other_ip == 201


async def test_demo_preparing_while_template_incomplete(
    client: AsyncClient, template: UUID, db_session: AsyncSession
) -> None:
    ws = await db_session.get(Workspace, template)
    assert ws is not None
    ws.demo_ready_at = None
    await db_session.commit()

    response = await start(client)

    assert response.status_code == 503
    assert response.json()["error"]["code"] == "DEMO_PREPARING"
    assert response.json()["error"]["details"]["retry_after_s"] == 10


async def test_demo_disabled_is_not_found(app: FastAPI, client: AsyncClient) -> None:
    app.state.settings = app.state.settings.model_copy(update={"demo_enabled": False})

    assert (await start(client)).status_code == 404


async def test_purge_removes_expired_only(
    app: FastAPI, template: UUID, db_session: AsyncSession
) -> None:
    async with make_client(app) as a, make_client(app) as b:
        old = UUID((await start(a, ip="198.51.100.30")).json()["workspace_id"])
        new = UUID((await start(b, ip="198.51.100.31")).json()["workspace_id"])
    expired = await db_session.get(Workspace, old)
    assert expired is not None
    expired.demo_expires_at = datetime.now(UTC) - timedelta(minutes=1)
    await db_session.commit()
    guests_before = await db_session.scalar(
        select(func.count()).select_from(User).where(User.is_guest.is_(True))
    )

    removed = await purge_expired(db_session, datetime.now(UTC))

    db_session.expire_all()
    assert removed == 1
    assert await db_session.get(Workspace, old) is None
    assert await db_session.get(Workspace, new) is not None
    assert await db_session.get(Workspace, template) is not None
    guests_after = await db_session.scalar(
        select(func.count()).select_from(User).where(User.is_guest.is_(True))
    )
    assert guests_before is not None and guests_after == guests_before - 2


async def test_purged_guest_session_is_401(
    client: AsyncClient, template: UUID, db_session: AsyncSession
) -> None:
    await start(client)

    await purge_expired(db_session, datetime.now(UTC) + timedelta(days=8))
    response = await client.get("/api/v1/auth/me")

    assert response.status_code == 401


async def test_visitor_optimize_runs_solver(
    app: FastAPI, client: AsyncClient, template: UUID, sessions: SessionFactory
) -> None:
    sandbox = (await start(client)).json()["workspace_id"]
    h = csrf_headers(client)
    deliveries = (
        await client.get(
            f"/api/v1/workspaces/{sandbox}/deliveries",
            params={"status": "pending", "page_size": 100},
        )
    ).json()["items"]
    vehicles = (await client.get(f"/api/v1/workspaces/{sandbox}/vehicles")).json()
    depot = (await client.get(f"/api/v1/workspaces/{sandbox}/warehouses")).json()[0]
    plan = await client.post(
        f"/api/v1/workspaces/{sandbox}/route-plans",
        json={
            "name": "Visitor plan",
            "warehouse_id": depot["id"],
            "delivery_ids": [d["id"] for d in deliveries][:20],
            "vehicle_ids": [v["id"] for v in vehicles if v["code"] in ("VAN2", "TRK1", "MOT1")],
            "allow_drops": True,
        },
        headers=h,
    )
    assert plan.status_code == 201, plan.text
    job = await client.post(
        f"/api/v1/workspaces/{sandbox}/route-plans/{plan.json()['id']}/optimize",
        headers={**h, "Idempotency-Key": "visitor-1"},
    )
    assert job.status_code in (200, 202), job.text

    await run_one_job(sessions, EstimateRouter(), app.state.settings)

    async with sessions() as db:
        done = await db.get(OptimizationJob, UUID(job.json()["id"]))
        assert done is not None and done.status == JobStatus.COMPLETED


# --- Security review (Phase 8, Task 8) -------------------------------------------------


async def test_demo_refuses_cross_site_posts(client: AsyncClient, template: UUID) -> None:
    async def post(headers: dict[str, str]) -> int:
        response = await client.post(
            "/api/v1/demo",
            headers={"x-routewise-client-ip": "203.0.113.50", "x-proxy-secret": PROXY_SECRET}
            | headers,
        )
        return response.status_code

    cross_site = await post({"sec-fetch-site": "cross-site"})
    foreign_origin = await post({"origin": "https://evil.example"})
    same_origin = await post({"sec-fetch-site": "same-origin", "origin": "http://localhost:5173"})

    assert (cross_site, foreign_origin, same_origin) == (403, 403, 201)


async def test_demo_recycles_oldest_sandbox_at_cap(
    app: FastAPI, template: UUID, db_session: AsyncSession
) -> None:
    app.state.settings = app.state.settings.model_copy(update={"demo_max_live": 1})
    async with make_client(app) as first, make_client(app) as second:
        old = UUID((await start(first, ip="198.51.100.40")).json()["workspace_id"])
        response = await start(second, ip="198.51.100.41")

    db_session.expire_all()
    assert response.status_code == 201
    assert await db_session.get(Workspace, old) is None


async def test_demo_busy_past_global_hourly_cap(app: FastAPI, template: UUID) -> None:
    app.state.limiters["demo_global"] = FixedWindowLimiter(1, 3600)
    async with make_client(app) as first, make_client(app) as second:
        ok = await start(first, ip="198.51.100.50")
        busy = await start(second, ip="198.51.100.51")

    assert ok.status_code == 201
    assert busy.status_code == 503
    assert busy.json()["error"]["code"] == "DEMO_BUSY"


async def test_waiting_for_the_template_does_not_use_up_the_rate_limit(
    client: AsyncClient, template: UUID, db_session: AsyncSession
) -> None:
    ws = await db_session.get(Workspace, template)
    assert ws is not None
    ready_at = ws.demo_ready_at
    ws.demo_ready_at = None
    await db_session.commit()
    waits = [(await start(client, ip="198.51.100.60")).status_code for _ in range(4)]
    ws.demo_ready_at = ready_at
    await db_session.commit()

    assert waits == [503] * 4
    assert (await start(client, ip="198.51.100.60")).status_code == 201


async def test_demo_sandboxes_get_small_provider_budgets(
    app: FastAPI, client: AsyncClient, template: UUID, db_session: AsyncSession
) -> None:
    sandbox = UUID((await start(client)).json()["workspace_id"])
    tight = app.state.settings.model_copy(
        update={
            "demo_routing_matrix_daily_budget": 0,
            "demo_routing_directions_daily_budget": 0,
            "demo_geocode_daily_budget": 0,
        }
    )
    app.state.settings = tight
    gateway = RoutingGateway(db_session, EstimateRouter(), tight)

    with pytest.raises(AppError) as matrix:
        await gateway._check_budget(sandbox, "matrix")
    await gateway._check_budget(template, "matrix")  # a non-sandbox keeps its share
    geocode = await client.post(
        f"/api/v1/workspaces/{sandbox}/geocode",
        json={"query": "SM Megamall"},
        headers=csrf_headers(client),
    )

    assert matrix.value.code == "ROUTING_BUDGET_EXHAUSTED"
    assert geocode.status_code == 503
    assert geocode.json()["error"]["code"] == "GEOCODING_BUDGET_EXHAUSTED"


async def _plan(client: AsyncClient, sandbox: str, name: str, codes: tuple[str, ...]) -> str:
    deliveries = (
        await client.get(
            f"/api/v1/workspaces/{sandbox}/deliveries",
            params={"status": "pending", "page_size": 5},
        )
    ).json()["items"]
    vehicles = (await client.get(f"/api/v1/workspaces/{sandbox}/vehicles")).json()
    depot = (await client.get(f"/api/v1/workspaces/{sandbox}/warehouses")).json()[0]
    plan = await client.post(
        f"/api/v1/workspaces/{sandbox}/route-plans",
        json={
            "name": name,
            "warehouse_id": depot["id"],
            "delivery_ids": [d["id"] for d in deliveries],
            "vehicle_ids": [v["id"] for v in vehicles if v["code"] in codes],
            "allow_drops": True,
        },
        headers=csrf_headers(client),
    )
    assert plan.status_code == 201, plan.text
    return str(plan.json()["id"])


async def test_one_queued_job_per_workspace_and_short_demo_solves(
    client: AsyncClient, template: UUID, db_session: AsyncSession
) -> None:
    sandbox = (await start(client)).json()["workspace_id"]
    patched = await client.patch(
        f"/api/v1/workspaces/{sandbox}/settings",
        json={"solver_time_limit_s": 30},
        headers=csrf_headers(client),
    )
    first = await _plan(client, sandbox, "First", ("VAN2",))
    second = await _plan(client, sandbox, "Second", ("TRK1",))
    h = csrf_headers(client)

    one = await client.post(
        f"/api/v1/workspaces/{sandbox}/route-plans/{first}/optimize",
        headers={**h, "Idempotency-Key": "first"},
    )
    two = await client.post(
        f"/api/v1/workspaces/{sandbox}/route-plans/{second}/optimize",
        headers={**h, "Idempotency-Key": "second"},
    )

    assert patched.status_code == 200, patched.text
    assert one.status_code == 202, one.text
    assert two.status_code == 409
    assert two.json()["error"]["code"] == "JOB_ACTIVE"
    job = await db_session.get(OptimizationJob, UUID(one.json()["id"]))
    assert job is not None and job.solver_params["time_limit_s"] <= 5


async def test_demo_sandbox_row_caps(app: FastAPI, client: AsyncClient, template: UUID) -> None:
    sandbox = (await start(client)).json()["workspace_id"]
    app.state.settings = app.state.settings.model_copy(update={"demo_max_vehicles": 5})

    response = await client.post(
        f"/api/v1/workspaces/{sandbox}/vehicles",
        json={
            "name": "Van 9",
            "code": "VAN9",
            "type": "van",
            "capacity_kg": "500",
            "km_per_liter": "9",
        },
        headers=csrf_headers(client),
    )

    assert response.status_code == 409
    assert response.json()["error"]["code"] == "WORKSPACE_LIMIT_REACHED"


async def test_workspace_row_caps_apply_to_real_workspaces(
    app: FastAPI, client: AsyncClient
) -> None:
    await register(client, email="caps@example.com")
    ws = (await create_workspace(client))["id"]
    app.state.settings = app.state.settings.model_copy(update={"max_vehicles_per_workspace": 1})
    h = csrf_headers(client)

    def vehicle(code: str) -> dict[str, str]:
        return {
            "name": code,
            "code": code,
            "type": "van",
            "capacity_kg": "500",
            "km_per_liter": "9",
        }

    one = await client.post(f"/api/v1/workspaces/{ws}/vehicles", json=vehicle("A1"), headers=h)
    two = await client.post(f"/api/v1/workspaces/{ws}/vehicles", json=vehicle("A2"), headers=h)

    assert one.status_code == 201, one.text
    assert two.status_code == 409


async def test_real_workspace_caps_count_only_open_deliveries(
    app: FastAPI, client: AsyncClient, db_session: AsyncSession
) -> None:
    """History must not lock a real tenant out: deleted and finished deliveries don't count."""
    await register(client, email="history@example.com")
    ws = (await create_workspace(client))["id"]
    app.state.settings = app.state.settings.model_copy(update={"max_deliveries_per_workspace": 1})
    h = csrf_headers(client)

    def body(ref: str) -> dict[str, str]:
        return {"reference": ref, "customer_name": "C", "address": "Somewhere, Pasig"}

    first = await client.post(f"/api/v1/workspaces/{ws}/deliveries", json=body("R-1"), headers=h)
    assert first.status_code == 201, first.text
    deleted = await client.delete(
        f"/api/v1/workspaces/{ws}/deliveries/{first.json()['id']}", headers=h
    )
    assert deleted.status_code == 204

    second = await client.post(f"/api/v1/workspaces/{ws}/deliveries", json=body("R-2"), headers=h)
    assert second.status_code == 201, second.text
    await db_session.execute(
        text("UPDATE deliveries SET status = 'delivered' WHERE id = :id"),
        {"id": second.json()["id"]},
    )

    third = await client.post(f"/api/v1/workspaces/{ws}/deliveries", json=body("R-3"), headers=h)
    assert third.status_code == 201, third.text
    fourth = await client.post(f"/api/v1/workspaces/{ws}/deliveries", json=body("R-4"), headers=h)
    assert fourth.status_code == 409


async def test_real_workspace_plan_cap_counts_the_last_30_days(
    app: FastAPI, client: AsyncClient, db_session: AsyncSession
) -> None:
    """Plans can't be deleted, so a lifetime cap would lock out a long-running tenant."""
    from tests.api.test_route_plans import body as plan_body
    from tests.api.test_route_plans import seed

    s = await seed(client, email="plans30@example.com")
    app.state.settings = app.state.settings.model_copy(update={"max_plans_per_workspace": 1})
    url = f"/api/v1/workspaces/{s['ws']}/route-plans"

    first = await client.post(url, json=plan_body(s), headers=csrf_headers(client))
    assert first.status_code == 201, first.text
    blocked = await client.post(url, json=plan_body(s), headers=csrf_headers(client))
    assert blocked.status_code == 409
    await db_session.execute(
        text("UPDATE route_plans SET created_at = now() - interval '31 days' WHERE id = :id"),
        {"id": first.json()["id"]},
    )

    again = await client.post(url, json=plan_body(s), headers=csrf_headers(client))
    assert again.status_code == 201, again.text


async def test_sandbox_optimization_runs_are_capped(
    app: FastAPI, client: AsyncClient, template: UUID
) -> None:
    """Every run adds routes, stops and geometry; a looping guest must hit a ceiling."""
    sandbox = (await start(client)).json()["workspace_id"]
    plan = await _plan(client, sandbox, "Loop", ("VAN2",))
    app.state.settings = app.state.settings.model_copy(update={"demo_max_optimizations": 1})

    response = await client.post(
        f"/api/v1/workspaces/{sandbox}/route-plans/{plan}/optimize",
        headers={**csrf_headers(client), "Idempotency-Key": "loop-1"},
    )

    assert response.status_code == 409, response.text
    assert response.json()["error"]["code"] == "WORKSPACE_LIMIT_REACHED"


async def test_real_workspace_optimizations_per_day_are_capped(
    app: FastAPI, client: AsyncClient, db_session: AsyncSession
) -> None:
    from tests.api.test_route_plans import body as plan_body
    from tests.api.test_route_plans import seed

    s = await seed(client, email="runs@example.com")
    app.state.settings = app.state.settings.model_copy(update={"max_optimizations_per_day": 1})
    url = f"/api/v1/workspaces/{s['ws']}/route-plans"
    plans = [
        (await client.post(url, json=plan_body(s), headers=csrf_headers(client))).json()["id"]
        for _ in range(2)
    ]

    def optimize(plan: str) -> Any:
        return client.post(
            f"{url}/{plan}/optimize",
            headers={**csrf_headers(client), "Idempotency-Key": f"run-{plan}"},
        )

    first = await optimize(plans[0])
    assert first.status_code == 202, first.text
    # Finish it, so the one-active-job rule isn't what refuses the second.
    await db_session.execute(text("UPDATE optimization_jobs SET status = 'failed'"))
    second = await optimize(plans[1])
    assert second.status_code == 409, second.text
    assert second.json()["error"]["code"] == "WORKSPACE_LIMIT_REACHED"


async def test_demo_switch_is_rate_limited(
    app: FastAPI, client: AsyncClient, template: UUID
) -> None:
    """Each switch writes a refresh-token row; an unbounded loop fills the database."""
    await start(client)
    app.state.limiters["demo_switch"] = FixedWindowLimiter(1, 3600)

    one = await client.post("/api/v1/demo/switch", headers=csrf_headers(client))
    two = await client.post("/api/v1/demo/switch", headers=csrf_headers(client))

    assert one.status_code == 200, one.text
    assert two.status_code == 429


async def test_fleet_report_flags_sample_history_on_sandboxes(
    client: AsyncClient, other_client: AsyncClient, template: UUID
) -> None:
    """Completed routes in the demo come from generated outcomes; the fleet report says so."""
    sandbox = (await start(client)).json()["workspace_id"]
    await register(other_client, email="fleet-real@example.com")
    real = (await create_workspace(other_client))["id"]

    demo_report = (await client.get(f"/api/v1/workspaces/{sandbox}/reports/fleet")).json()
    real_report = (await other_client.get(f"/api/v1/workspaces/{real}/reports/fleet")).json()

    assert demo_report["totals"]["completed_routes"] > 0
    assert demo_report["includes_sample"] is True
    assert real_report["includes_sample"] is False
