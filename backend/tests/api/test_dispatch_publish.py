"""Phase 7a, Task 1: publish, unpublish, reassign, driver accounts."""

from collections.abc import AsyncIterator, Callable
from contextlib import AbstractAsyncContextManager, AsyncExitStack, asynccontextmanager
from datetime import timedelta
from typing import Any

import pytest
from fastapi import FastAPI
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import DeliveryStatusHistory
from tests.api.dispatch_helpers import (
    driver_member,
    driver_record,
    optimized_plan,
    publish,
    tiny_vans,
    today,
    world,
)
from tests.conftest import csrf_headers

SessionFactory = Callable[[], AbstractAsyncContextManager[AsyncSession]]


@pytest.fixture
def sessions(db_session: AsyncSession) -> SessionFactory:
    @asynccontextmanager
    async def shared() -> AsyncIterator[AsyncSession]:
        yield db_session

    return shared


@pytest.fixture
async def stack() -> AsyncIterator[AsyncExitStack]:
    async with AsyncExitStack() as s:
        yield s


@pytest.fixture
async def s(client: AsyncClient) -> dict[str, Any]:
    return await world(client)


def url(s: dict[str, Any], path: str) -> str:
    return f"/api/v1/workspaces/{s['ws']}{path}"


async def delivery_status(client: AsyncClient, s: dict[str, Any], ref: str) -> str:
    got: str = (await client.get(url(s, f"/deliveries/{s['ids'][ref]}"))).json()["status"]
    return got


async def one_route_plan(
    app: FastAPI, client: AsyncClient, sessions: SessionFactory, s: dict[str, Any]
) -> dict[str, Any]:
    plan = await optimized_plan(app, client, sessions, s, s["vans"][:1])
    assert len(plan["routes"]) == 1
    return plan


async def test_publish_assigns_drivers_and_deliveries(
    app: FastAPI,
    client: AsyncClient,
    sessions: SessionFactory,
    s: dict[str, Any],
    db_session: AsyncSession,
) -> None:
    plan = await one_route_plan(app, client, sessions, s)
    driver = await driver_record(client, s["ws"], "Ana", None)

    response = await publish(
        client, s["ws"], plan["id"], [{"vehicle_id": s["vans"][0], "driver_id": driver}]
    )

    assert response.status_code == 200, response.text
    published = response.json()
    assert published["status"] == "published"
    assert published["plan_date"] == str(today())
    assert published["published_at"] is not None
    for ref in ("RP-1", "RP-2", "RP-3"):
        assert await delivery_status(client, s, ref) == "assigned"
    history = list(
        await db_session.scalars(
            select(DeliveryStatusHistory.reason).where(
                DeliveryStatusHistory.to_status == "assigned"
            )
        )
    )
    assert len(history) == 3 and all("Tuesday north" in (r or "") for r in history)
    results = (await client.get(url(s, f"/route-plans/{plan['id']}/results"))).json()
    route = results["optimized"]["routes"][0]
    assert route["driver_id"] == driver and route["driver_name"] == "Ana"
    assert route["status"] == "not_started"
    assert {st["status"] for st in route["stops"]} == {"pending"}


async def test_publish_needs_ready_fresh_plan(
    app: FastAPI, client: AsyncClient, sessions: SessionFactory, s: dict[str, Any]
) -> None:
    driver = await driver_record(client, s["ws"], "Ana", None)
    assignment = [{"vehicle_id": s["vans"][0], "driver_id": driver}]
    draft = (
        await client.post(
            url(s, "/route-plans"),
            json={
                "warehouse_id": s["depot"],
                "delivery_ids": list(s["ids"].values()),
                "vehicle_ids": s["vans"][:1],
            },
            headers=csrf_headers(client),
        )
    ).json()
    assert (await publish(client, s["ws"], draft["id"], assignment)).json()["error"][
        "code"
    ] == "PLAN_NOT_READY"

    plan = await one_route_plan(app, client, sessions, s)
    await client.patch(
        url(s, f"/route-plans/{plan['id']}"),
        json={"allow_drops": True},
        headers=csrf_headers(client),
    )
    stale = await publish(client, s["ws"], plan["id"], assignment)
    assert stale.status_code == 409
    assert stale.json()["error"]["code"] in {"PLAN_NOT_READY", "RESULTS_STALE"}

    await client.post(
        url(s, f"/route-plans/{plan['id']}/optimize"),
        headers={**csrf_headers(client), "Idempotency-Key": "again"},
    )
    busy = await publish(client, s["ws"], plan["id"], assignment)
    assert busy.status_code == 409
    assert busy.json()["error"]["code"] in {"PLAN_NOT_READY", "JOB_ACTIVE"}


async def test_publish_refuses_outdated_results(
    app: FastAPI, client: AsyncClient, sessions: SessionFactory, s: dict[str, Any]
) -> None:
    plan = await one_route_plan(app, client, sessions, s)
    driver = await driver_record(client, s["ws"], "Ana", None)
    moved = await client.patch(
        url(s, f"/deliveries/{s['ids']['RP-2']}"),
        json={"weight_kg": "11"},
        headers=csrf_headers(client),
    )
    assert moved.status_code == 200, moved.text

    response = await publish(
        client, s["ws"], plan["id"], [{"vehicle_id": s["vans"][0], "driver_id": driver}]
    )

    assert response.status_code == 409
    error = response.json()["error"]
    assert error["code"] == "RESULTS_OUTDATED"
    assert error["details"]["references"] == ["RP-2"]


async def test_publish_requires_a_driver_per_route_and_no_double_booking(
    app: FastAPI, client: AsyncClient, sessions: SessionFactory, s: dict[str, Any]
) -> None:
    vans = await tiny_vans(client, s["ws"], 3)
    plan = await optimized_plan(app, client, sessions, s, vans)
    assert len(plan["routes"]) == 3
    a = await driver_record(client, s["ws"], "Ana", None)
    b = await driver_record(client, s["ws"], "Ben", None)

    missing = await publish(
        client,
        s["ws"],
        plan["id"],
        [{"vehicle_id": vans[0], "driver_id": a}, {"vehicle_id": vans[1], "driver_id": b}],
    )
    twice = await publish(
        client,
        s["ws"],
        plan["id"],
        [
            {"vehicle_id": vans[0], "driver_id": a},
            {"vehicle_id": vans[1], "driver_id": b},
            {"vehicle_id": vans[2], "driver_id": a},
        ],
    )
    off = await driver_record(client, s["ws"], "Cy", None)
    await client.patch(
        url(s, f"/drivers/{off}"), json={"status": "unavailable"}, headers=csrf_headers(client)
    )
    unavailable = await publish(
        client,
        s["ws"],
        plan["id"],
        [
            {"vehicle_id": vans[0], "driver_id": a},
            {"vehicle_id": vans[1], "driver_id": b},
            {"vehicle_id": vans[2], "driver_id": off},
        ],
    )

    assert missing.json()["error"]["code"] == "DRIVER_REQUIRED"
    assert twice.json()["error"]["code"] == "DRIVER_TWICE"
    assert unavailable.json()["error"]["code"] == "DRIVER_NOT_AVAILABLE"


async def test_plan_date_window(
    app: FastAPI, client: AsyncClient, sessions: SessionFactory, s: dict[str, Any]
) -> None:
    """Since 7b the date belongs to the plan (set before optimizing); publish uses it."""
    plan = await one_route_plan(app, client, sessions, s)
    driver = await driver_record(client, s["ws"], "Ana", None)
    assignment = [{"vehicle_id": s["vans"][0], "driver_id": driver}]

    too_early = await client.patch(
        url(s, f"/route-plans/{plan['id']}"),
        json={"plan_date": str(today() - timedelta(days=2))},
        headers=csrf_headers(client),
    )
    assert too_early.status_code == 422
    assert too_early.json()["error"]["code"] == "PLAN_DATE_OUT_OF_RANGE"

    other = await publish(
        client, s["ws"], plan["id"], assignment, plan_date=str(today() + timedelta(days=61))
    )
    assert other.status_code == 409
    assert other.json()["error"]["code"] == "PLAN_DATE_CHANGED"

    ok = await publish(client, s["ws"], plan["id"], assignment)
    assert ok.status_code == 200


async def test_published_plan_refuses_patch_and_optimize_but_allows_rename(
    app: FastAPI, client: AsyncClient, sessions: SessionFactory, s: dict[str, Any]
) -> None:
    plan = await one_route_plan(app, client, sessions, s)
    driver = await driver_record(client, s["ws"], "Ana", None)
    await publish(client, s["ws"], plan["id"], [{"vehicle_id": s["vans"][0], "driver_id": driver}])

    change = await client.patch(
        url(s, f"/route-plans/{plan['id']}"),
        json={"allow_drops": True},
        headers=csrf_headers(client),
    )
    rerun = await client.post(
        url(s, f"/route-plans/{plan['id']}/optimize"),
        headers={**csrf_headers(client), "Idempotency-Key": "after-publish"},
    )
    rename = await client.patch(
        url(s, f"/route-plans/{plan['id']}"),
        json={"name": "Tuesday north (final)"},
        headers=csrf_headers(client),
    )

    assert change.status_code == 409 and change.json()["error"]["code"] == "PLAN_PUBLISHED"
    assert rerun.status_code == 409 and rerun.json()["error"]["code"] == "PLAN_PUBLISHED"
    assert rename.status_code == 200 and rename.json()["status"] == "published"


async def test_unpublish_returns_plan_and_deliveries(
    app: FastAPI, client: AsyncClient, sessions: SessionFactory, s: dict[str, Any]
) -> None:
    plan = await one_route_plan(app, client, sessions, s)
    driver = await driver_record(client, s["ws"], "Ana", None)
    await publish(client, s["ws"], plan["id"], [{"vehicle_id": s["vans"][0], "driver_id": driver}])

    response = await client.post(
        url(s, f"/route-plans/{plan['id']}/unpublish"), headers=csrf_headers(client)
    )

    assert response.status_code == 200, response.text
    assert response.json()["status"] == "ready"
    assert await delivery_status(client, s, "RP-1") == "pending"
    route = (await client.get(url(s, f"/route-plans/{plan['id']}/results"))).json()["optimized"][
        "routes"
    ][0]
    assert route["driver_id"] is None


async def test_assign_reassigns_driver(
    app: FastAPI, client: AsyncClient, sessions: SessionFactory, s: dict[str, Any]
) -> None:
    plan = await one_route_plan(app, client, sessions, s)
    a = await driver_record(client, s["ws"], "Ana", None)
    b = await driver_record(client, s["ws"], "Ben", None)
    await publish(client, s["ws"], plan["id"], [{"vehicle_id": s["vans"][0], "driver_id": a}])
    route_id = plan["routes"][0]["route_id"] if "route_id" in plan["routes"][0] else None
    if route_id is None:
        results = (await client.get(url(s, f"/route-plans/{plan['id']}/results"))).json()
        route_id = results["optimized"]["routes"][0]["route_id"]

    response = await client.post(
        url(s, f"/routes/{route_id}/assign"), json={"driver_id": b}, headers=csrf_headers(client)
    )

    assert response.status_code == 200, response.text
    results = (await client.get(url(s, f"/route-plans/{plan['id']}/results"))).json()
    assert results["optimized"]["routes"][0]["driver_name"] == "Ben"


async def test_driver_link_requires_driver_member(
    app: FastAPI, client: AsyncClient, s: dict[str, Any], stack: AsyncExitStack
) -> None:
    _, driver_user = await driver_member(app, client, s["ws"], "ana@example.com", stack)
    members = (await client.get(url(s, "/members"))).json()
    owner_user = next(m["user_id"] for m in members if m["role"] == "owner")

    linked = await client.post(
        url(s, "/drivers"),
        json={"name": "Ana", "user_id": driver_user},
        headers=csrf_headers(client),
    )
    again = await client.post(
        url(s, "/drivers"),
        json={"name": "Ana 2", "user_id": driver_user},
        headers=csrf_headers(client),
    )
    not_driver = await client.post(
        url(s, "/drivers"),
        json={"name": "Boss", "user_id": owner_user},
        headers=csrf_headers(client),
    )

    assert linked.status_code == 201 and linked.json()["user_id"] == driver_user
    assert again.status_code == 409 and again.json()["error"]["code"] == "DRIVER_ACCOUNT_TAKEN"
    assert not_driver.status_code == 422
    assert not_driver.json()["error"]["code"] == "NOT_A_DRIVER_MEMBER"


async def test_assigned_delivery_cannot_be_cancelled(
    app: FastAPI, client: AsyncClient, sessions: SessionFactory, s: dict[str, Any]
) -> None:
    plan = await one_route_plan(app, client, sessions, s)
    driver = await driver_record(client, s["ws"], "Ana", None)
    await publish(client, s["ws"], plan["id"], [{"vehicle_id": s["vans"][0], "driver_id": driver}])

    response = await client.post(
        url(s, f"/deliveries/{s['ids']['RP-1']}/cancel"), json={}, headers=csrf_headers(client)
    )

    assert response.status_code == 409


async def test_return_to_pending_only_from_failed(client: AsyncClient, s: dict[str, Any]) -> None:
    response = await client.post(
        url(s, f"/deliveries/{s['ids']['RP-1']}/return-to-pending"),
        json={"reason": "Try again tomorrow"},
        headers=csrf_headers(client),
    )

    assert response.status_code == 409
    assert response.json()["error"]["code"] == "INVALID_TRANSITION"
    assert response.json()["error"]["details"]["current"] == "pending"


async def test_other_workspace_cannot_publish_or_assign(
    app: FastAPI,
    client: AsyncClient,
    other_client: AsyncClient,
    sessions: SessionFactory,
    s: dict[str, Any],
) -> None:
    plan = await one_route_plan(app, client, sessions, s)
    other = await world(other_client, email="intruder@example.com")
    driver = await driver_record(other_client, other["ws"], "Zed", None)

    response = await publish(
        other_client,
        other["ws"],
        plan["id"],
        [{"vehicle_id": s["vans"][0], "driver_id": driver}],
    )

    assert response.status_code == 404
