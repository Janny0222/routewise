"""Phase 7a, Task 2: drivers run their own routes; transitions are validated."""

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
async def d(
    app: FastAPI, client: AsyncClient, sessions: SessionFactory
) -> AsyncIterator[dict[str, Any]]:
    """Three one-stop routes published to Ana (linked), Ben (linked) and Cy (no account)."""
    async with AsyncExitStack() as stack:
        s = await world(client)
        ana, ana_user = await driver_member(app, client, s["ws"], "ana@example.com", stack)
        ben, ben_user = await driver_member(app, client, s["ws"], "ben@example.com", stack)
        drivers = {
            "Ana": await driver_record(client, s["ws"], "Ana", ana_user),
            "Ben": await driver_record(client, s["ws"], "Ben", ben_user),
            "Cy": await driver_record(client, s["ws"], "Cy", None),
        }
        vans = await tiny_vans(client, s["ws"], 3)
        plan = await optimized_plan(app, client, sessions, s, vans)
        names = ["Ana", "Ben", "Cy"]
        published = await publish(
            client,
            s["ws"],
            plan["id"],
            [
                {"vehicle_id": r["vehicle_id"], "driver_id": drivers[names[i]]}
                for i, r in enumerate(plan["routes"])
            ],
        )
        assert published.status_code == 200, published.text
        results = (
            await client.get(f"/api/v1/workspaces/{s['ws']}/route-plans/{plan['id']}/results")
        ).json()
        routes = {r["driver_name"]: r for r in results["optimized"]["routes"]}
        yield {
            **s,
            "ana": ana,
            "ben": ben,
            "drivers": drivers,
            "plan": plan["id"],
            "routes": routes,
            "ana_user": ana_user,
        }


def url(d: dict[str, Any], path: str) -> str:
    return f"/api/v1/workspaces/{d['ws']}{path}"


async def start(c: AsyncClient, d: dict[str, Any], route_id: str) -> Any:
    return await c.post(url(d, f"/routes/{route_id}/start"), headers=csrf_headers(c))


async def mark(c: AsyncClient, d: dict[str, Any], stop_id: str, **body: Any) -> Any:
    return await c.post(
        url(d, f"/route-stops/{stop_id}/status"), json=body, headers=csrf_headers(c)
    )


def stop_of(d: dict[str, Any], driver: str) -> str:
    stop_id: str = d["routes"][driver]["stops"][0]["stop_id"]
    return stop_id


async def plan_status(client: AsyncClient, d: dict[str, Any]) -> str:
    got: str = (await client.get(url(d, f"/route-plans/{d['plan']}"))).json()["status"]
    return got


async def test_driver_sees_only_own_routes_for_the_date(d: dict[str, Any]) -> None:
    mine = (await d["ana"].get(url(d, f"/me/routes?date={today()}"))).json()
    yesterday = (
        await d["ana"].get(url(d, f"/me/routes?date={today() - timedelta(days=1)}"))
    ).json()

    assert [r["route_id"] for r in mine] == [d["routes"]["Ana"]["route_id"]]
    route = mine[0]
    assert route["driver_name"] == "Ana" and route["status"] == "not_started"
    assert route["plan_date"] == str(today())
    assert route["depot"]["name"] == "Hub"
    stop = route["stops"][0]
    assert stop["reference"].startswith("RP-") and stop["status"] == "pending"
    assert {"customer_name", "address", "lat", "lng", "weight_kg", "contact_phone"} <= set(stop)
    assert yesterday == [], "a plan for today isn't on yesterday's list"


async def test_driver_cannot_read_or_touch_another_route_404(d: dict[str, Any]) -> None:
    bens = d["routes"]["Ben"]

    assert (await d["ana"].get(url(d, f"/routes/{bens['route_id']}"))).status_code == 404
    assert (await start(d["ana"], d, bens["route_id"])).status_code == 404
    assert (await mark(d["ana"], d, stop_of(d, "Ben"), status="delivered")).status_code == 404


async def test_driver_cannot_list_deliveries(d: dict[str, Any]) -> None:
    assert (await d["ana"].get(url(d, "/deliveries"))).status_code == 403


async def test_start_moves_deliveries_in_transit_and_plan_in_progress(
    client: AsyncClient, d: dict[str, Any]
) -> None:
    response = await start(d["ana"], d, d["routes"]["Ana"]["route_id"])

    assert response.status_code == 200, response.text
    assert response.json()["status"] == "in_progress"
    assert response.json()["started_at"] is not None
    delivery = d["routes"]["Ana"]["stops"][0]["delivery_id"]
    assert (await client.get(url(d, f"/deliveries/{delivery}"))).json()["status"] == "in_transit"
    assert await plan_status(client, d) == "in_progress"
    again = await start(d["ana"], d, d["routes"]["Ana"]["route_id"])
    assert again.status_code == 409 and again.json()["error"]["details"]["current"] == "in_progress"


async def test_stop_before_start_is_409(d: dict[str, Any]) -> None:
    response = await mark(d["ana"], d, stop_of(d, "Ana"), status="delivered")

    assert response.status_code == 409
    assert response.json()["error"]["code"] == "INVALID_TRANSITION"


async def test_failed_needs_reason_and_other_needs_note(d: dict[str, Any]) -> None:
    await start(d["ana"], d, d["routes"]["Ana"]["route_id"])

    no_reason = await mark(d["ana"], d, stop_of(d, "Ana"), status="failed")
    other_no_note = await mark(d["ana"], d, stop_of(d, "Ana"), status="failed", reason="other")
    ok = await mark(
        d["ana"], d, stop_of(d, "Ana"), status="failed", reason="other", note="Gate locked"
    )

    assert no_reason.status_code == 422
    assert other_no_note.status_code == 422
    assert ok.status_code == 200, ok.text
    stop = ok.json()["stops"][0]
    assert (stop["status"], stop["failure_reason"], stop["note"]) == (
        "failed",
        "other",
        "Gate locked",
    )
    assert stop["completed_at"] is not None


async def test_stop_status_twice_is_409_and_one_history_row(
    d: dict[str, Any], db_session: AsyncSession
) -> None:
    await start(d["ana"], d, d["routes"]["Ana"]["route_id"])

    first = await mark(d["ana"], d, stop_of(d, "Ana"), status="delivered")
    second = await mark(d["ana"], d, stop_of(d, "Ana"), status="delivered")

    assert first.status_code == 200
    assert second.status_code == 409
    rows = list(
        await db_session.scalars(
            select(DeliveryStatusHistory.id).where(DeliveryStatusHistory.to_status == "delivered")
        )
    )
    assert len(rows) == 1


async def test_last_stop_completes_route_and_plan(client: AsyncClient, d: dict[str, Any]) -> None:
    await start(d["ana"], d, d["routes"]["Ana"]["route_id"])
    done = await mark(d["ana"], d, stop_of(d, "Ana"), status="delivered")
    assert done.json()["status"] == "completed" and done.json()["completed_at"] is not None
    assert await plan_status(client, d) == "in_progress"

    for name in ("Ben", "Cy"):
        await start(client, d, d["routes"][name]["route_id"])
        await mark(client, d, stop_of(d, name), status="failed", reason="customer_absent")

    assert await plan_status(client, d) == "completed"


async def test_reassigned_route_disappears_for_old_driver(
    client: AsyncClient, d: dict[str, Any]
) -> None:
    cys = d["routes"]["Cy"]["route_id"]
    reassigned = await client.post(
        url(d, f"/routes/{d['routes']['Ana']['route_id']}/assign"),
        json={"driver_id": d["drivers"]["Cy"]},
        headers=csrf_headers(client),
    )
    # Cy already drives another route of this plan.
    assert reassigned.status_code == 422
    await client.post(
        url(d, f"/routes/{cys}/assign"),
        json={"driver_id": d["drivers"]["Ana"]},
        headers=csrf_headers(client),
    )

    mine = (await d["ana"].get(url(d, f"/me/routes?date={today()}"))).json()
    assert {r["route_id"] for r in mine} == {d["routes"]["Ana"]["route_id"]}

    unlink = await client.patch(
        url(d, f"/drivers/{d['drivers']['Ana']}"),
        json={"user_id": None},
        headers=csrf_headers(client),
    )
    assert unlink.status_code == 200, unlink.text
    assert (await d["ana"].get(url(d, f"/me/routes?date={today()}"))).json() == []
    gone = await d["ana"].get(url(d, f"/routes/{d['routes']['Ana']['route_id']}"))
    assert gone.status_code == 404


async def test_dispatcher_can_act_on_any_route(
    client: AsyncClient, d: dict[str, Any], db_session: AsyncSession
) -> None:
    owner_id = (await client.get("/api/v1/auth/me")).json()["user"]["id"]

    assert (await start(client, d, d["routes"]["Ben"]["route_id"])).status_code == 200
    assert (await mark(client, d, stop_of(d, "Ben"), status="delivered")).status_code == 200

    actors = set(
        await db_session.scalars(
            select(DeliveryStatusHistory.actor_user_id).where(
                DeliveryStatusHistory.to_status == "delivered"
            )
        )
    )
    assert {str(a) for a in actors} == {owner_id}


async def test_results_show_progress(client: AsyncClient, d: dict[str, Any]) -> None:
    await start(d["ana"], d, d["routes"]["Ana"]["route_id"])
    await mark(d["ana"], d, stop_of(d, "Ana"), status="delivered")

    results = (await client.get(url(d, f"/route-plans/{d['plan']}/results"))).json()
    ana = next(r for r in results["optimized"]["routes"] if r["driver_name"] == "Ana")
    assert ana["status"] == "completed"
    assert ana["stops"][0]["status"] == "delivered"
    # The planner draws a dispatched plan's stops from here (they leave the plannable list).
    assert ana["stops"][0]["lat"] == pytest.approx(14.5850, abs=0.2)
    assert isinstance(ana["stops"][0]["lng"], float)


# --- final review fixes -------------------------------------------------------------


async def test_unfinished_route_from_an_earlier_date_stays_on_my_route(
    client: AsyncClient, d: dict[str, Any], db_session: AsyncSession
) -> None:
    from sqlalchemy import update

    from app.models import RoutePlan

    await db_session.execute(
        update(RoutePlan)
        .where(RoutePlan.id == d["plan"])
        .values(plan_date=today() - timedelta(days=1))
    )
    await start(d["ana"], d, d["routes"]["Ana"]["route_id"])

    mine = (await d["ana"].get(url(d, f"/me/routes?date={today()}"))).json()
    assert [r["route_id"] for r in mine] == [d["routes"]["Ana"]["route_id"]]

    await mark(d["ana"], d, stop_of(d, "Ana"), status="delivered")
    done = (await d["ana"].get(url(d, f"/me/routes?date={today()}"))).json()
    assert done == [], "a finished route from yesterday drops off today's list"


async def test_a_finishing_job_never_unpublishes_a_plan(
    client: AsyncClient, d: dict[str, Any], db_session: AsyncSession
) -> None:
    from uuid import UUID

    from app.models import RoutePlan
    from app.services.optimization_jobs import _settle_plan

    await _settle_plan(db_session, UUID(d["plan"]), completed=True)
    await _settle_plan(db_session, UUID(d["plan"]), completed=False)

    plan = await db_session.get(RoutePlan, UUID(d["plan"]))
    assert plan is not None and plan.status == "published"
