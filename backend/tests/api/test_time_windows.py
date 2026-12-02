"""Phase 7b, Task 2: plan dates, objectives and planned times through the stack."""

from collections.abc import AsyncIterator, Callable
from contextlib import AbstractAsyncContextManager, AsyncExitStack, asynccontextmanager
from datetime import datetime, timedelta, timezone
from typing import Any

import pytest
from fastapi import FastAPI
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.services.optimization_jobs import run_one_job
from tests.api.dispatch_helpers import driver_member, driver_record, publish, today, world
from tests.api.test_route_plans import body
from tests.conftest import csrf_headers
from tests.fakes import FakeRoadRouter

SessionFactory = Callable[[], AbstractAsyncContextManager[AsyncSession]]
PH = timezone(timedelta(hours=8))


@pytest.fixture
def sessions(db_session: AsyncSession) -> SessionFactory:
    @asynccontextmanager
    async def shared() -> AsyncIterator[AsyncSession]:
        yield db_session

    return shared


@pytest.fixture
async def s(client: AsyncClient) -> dict[str, Any]:
    return await world(client)


def url(s: dict[str, Any], path: str) -> str:
    return f"/api/v1/workspaces/{s['ws']}{path}"


def clock(hh: int, mm: int = 0, days: int = 0) -> str:
    d = today() + timedelta(days=days)
    return datetime(d.year, d.month, d.day, hh, mm, tzinfo=PH).isoformat()


async def set_window(
    client: AsyncClient, s: dict[str, Any], ref: str, start: str, end: str
) -> None:
    response = await client.patch(
        url(s, f"/deliveries/{s['ids'][ref]}"),
        json={"window_start": start, "window_end": end},
        headers=csrf_headers(client),
    )
    assert response.status_code == 200, response.text


async def plan_and_run(
    app: FastAPI, client: AsyncClient, sessions: SessionFactory, s: dict[str, Any], **extra: Any
) -> dict[str, Any]:
    created = await client.post(
        url(s, "/route-plans"),
        json=body(s, vehicle_ids=s["vans"][:1], **extra),
        headers=csrf_headers(client),
    )
    assert created.status_code == 201, created.text
    plan: dict[str, Any] = created.json()
    await client.post(
        url(s, f"/route-plans/{plan['id']}/optimize"),
        headers={**csrf_headers(client), "Idempotency-Key": f"k-{plan['id']}"},
    )
    await run_one_job(sessions, FakeRoadRouter(), app.state.settings)
    return plan


async def results(client: AsyncClient, s: dict[str, Any], plan_id: str) -> Any:
    return await client.get(url(s, f"/route-plans/{plan_id}/results"))


def parse(value: str) -> datetime:
    return datetime.fromisoformat(value).astimezone(PH)


async def test_plan_defaults_today_and_distance(client: AsyncClient, s: dict[str, Any]) -> None:
    created = (
        await client.post(url(s, "/route-plans"), json=body(s), headers=csrf_headers(client))
    ).json()

    assert created["plan_date"] == str(today())
    assert created["objective"] == "distance"
    too_late = await client.post(
        url(s, "/route-plans"),
        json=body(s, plan_date=str(today() + timedelta(days=61))),
        headers=csrf_headers(client),
    )
    assert too_late.status_code == 422
    assert too_late.json()["error"]["code"] == "PLAN_DATE_OUT_OF_RANGE"


async def test_windows_are_respected_end_to_end(
    app: FastAPI, client: AsyncClient, sessions: SessionFactory, s: dict[str, Any]
) -> None:
    await set_window(client, s, "RP-2", clock(10), clock(11))
    plan = await plan_and_run(app, client, sessions, s, objective="time")

    out = (await results(client, s, plan["id"])).json()
    route = out["optimized"]["routes"][0]
    assert parse(route["planned_start"]).date() == today()
    assert parse(route["planned_start"]) <= parse(route["planned_end"])
    stop = next(st for st in route["stops"] if st["reference"] == "RP-2")
    arrival = parse(stop["planned_arrival"])
    assert parse(clock(10)) <= arrival <= parse(clock(11))
    assert parse(stop["window_start"]) == parse(clock(10))
    arrivals = [parse(st["planned_arrival"]) for st in route["stops"]]
    assert arrivals == sorted(arrivals)


async def test_window_on_another_date_is_listed(
    app: FastAPI, client: AsyncClient, sessions: SessionFactory, s: dict[str, Any]
) -> None:
    await set_window(client, s, "RP-3", clock(9, days=1), clock(10, days=1))
    plan = await plan_and_run(app, client, sessions, s)

    out = (await results(client, s, plan["id"])).json()
    assert [(u["reference"], u["reason_code"]) for u in out["unassigned"]] == [
        ("RP-3", "WINDOW_NOT_ON_PLAN_DATE")
    ]
    assert out["comparison"]["like_for_like"] is True


async def test_conflicting_windows_fail_with_hint(
    app: FastAPI, client: AsyncClient, sessions: SessionFactory, s: dict[str, Any]
) -> None:
    # Each alone is reachable by 08:04; both on one van are not (5 min service each).
    await set_window(client, s, "RP-1", clock(8), clock(8, 4))
    await set_window(client, s, "RP-2", clock(8), clock(8, 4))
    plan = await plan_and_run(app, client, sessions, s)

    job = (await client.get(url(s, f"/route-plans/{plan['id']}"))).json()["last_job"]
    assert job["status"] == "failed"
    assert job["error_code"] in {"INFEASIBLE", "NO_SOLUTION_FOUND"}
    assert "allow dropping deliveries or add a vehicle" in job["error_message"].lower()


async def test_date_or_objective_change_makes_results_stale(
    app: FastAPI, client: AsyncClient, sessions: SessionFactory, s: dict[str, Any]
) -> None:
    plan = await plan_and_run(app, client, sessions, s)
    assert (await results(client, s, plan["id"])).json()["stale"] is False

    await client.patch(
        url(s, f"/route-plans/{plan['id']}"),
        json={"objective": "time"},
        headers=csrf_headers(client),
    )
    assert (await results(client, s, plan["id"])).json()["stale"] is True

    plan = await plan_and_run(app, client, sessions, s)
    await client.patch(
        url(s, f"/route-plans/{plan['id']}"),
        json={"plan_date": str(today() + timedelta(days=1))},
        headers=csrf_headers(client),
    )
    assert (await results(client, s, plan["id"])).json()["stale"] is True


async def test_publish_with_other_date_409(
    app: FastAPI, client: AsyncClient, sessions: SessionFactory, s: dict[str, Any]
) -> None:
    plan = await plan_and_run(app, client, sessions, s)
    driver = await driver_record(client, s["ws"], "Ana", None)
    assignment = [{"vehicle_id": s["vans"][0], "driver_id": driver}]

    other = await publish(
        client, s["ws"], plan["id"], assignment, plan_date=str(today() + timedelta(days=1))
    )
    assert other.status_code == 409
    assert other.json()["error"]["code"] == "PLAN_DATE_CHANGED"

    no_date = await client.post(
        url(s, f"/route-plans/{plan['id']}/publish"),
        json={"assignments": assignment},
        headers=csrf_headers(client),
    )
    assert no_date.status_code == 200, no_date.text
    assert no_date.json()["plan_date"] == str(today())


async def test_driver_route_has_planned_arrival_and_window(
    app: FastAPI, client: AsyncClient, sessions: SessionFactory, s: dict[str, Any]
) -> None:
    await set_window(client, s, "RP-1", clock(9), clock(12))
    plan = await plan_and_run(app, client, sessions, s)
    async with AsyncExitStack() as stack:
        ana, ana_user = await driver_member(app, client, s["ws"], "ana@example.com", stack)
        driver = await driver_record(client, s["ws"], "Ana", ana_user)
        await publish(
            client, s["ws"], plan["id"], [{"vehicle_id": s["vans"][0], "driver_id": driver}]
        )

        mine = (await ana.get(url(s, f"/me/routes?date={today()}"))).json()

    stop = next(st for st in mine[0]["stops"] if st["reference"] == "RP-1")
    assert parse(clock(9)) <= parse(stop["planned_arrival"]) <= parse(clock(12))
    assert parse(stop["window_end"]) == parse(clock(12))
    others = [st for st in mine[0]["stops"] if st["reference"] != "RP-1"]
    assert all(st["window_start"] is None and st["planned_arrival"] for st in others)


async def test_vehicle_without_working_hours_fails_clearly(
    app: FastAPI, client: AsyncClient, sessions: SessionFactory, s: dict[str, Any]
) -> None:
    # Shift 18:00-22:00 never overlaps the depot's 08:00-17:00.
    await client.patch(
        url(s, f"/warehouses/{s['depot']}"),
        json={"opens_at": "08:00:00", "closes_at": "17:00:00"},
        headers=csrf_headers(client),
    )
    await client.patch(
        url(s, f"/vehicles/{s['vans'][0]}"),
        json={"shift_start": "18:00:00", "shift_end": "22:00:00"},
        headers=csrf_headers(client),
    )
    plan = await plan_and_run(app, client, sessions, s)

    job = (await client.get(url(s, f"/route-plans/{plan['id']}"))).json()["last_job"]
    assert job["status"] == "failed"
    assert job["error_code"] == "VEHICLE_NO_WORKING_HOURS"
    assert "Van V1" in job["error_message"]
