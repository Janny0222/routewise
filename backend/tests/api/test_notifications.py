"""Phase 7c, Task 1: in-app notifications for dispatch and optimization events."""

from collections.abc import AsyncIterator, Callable
from contextlib import AbstractAsyncContextManager, AsyncExitStack, asynccontextmanager
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID

import pytest
from fastapi import FastAPI
from httpx import AsyncClient
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Notification
from app.services.optimization_jobs import run_one_job
from tests.api.dispatch_helpers import (
    driver_member,
    driver_record,
    optimized_plan,
    publish,
    tiny_vans,
    today,
    world,
)
from tests.api.test_route_plans import body, make_vehicle
from tests.conftest import create_workspace, csrf_headers
from tests.fakes import FakeRoadRouter

SessionFactory = Callable[[], AbstractAsyncContextManager[AsyncSession]]


@pytest.fixture
def sessions(db_session: AsyncSession) -> SessionFactory:
    @asynccontextmanager
    async def shared() -> AsyncIterator[AsyncSession]:
        yield db_session

    return shared


@pytest.fixture
async def n(
    app: FastAPI, client: AsyncClient, sessions: SessionFactory
) -> AsyncIterator[dict[str, Any]]:
    """An optimized (not yet published) plan of three one-stop routes, and drivers
    Ana and Ben (linked accounts), Dee (linked, spare) and Cy (no account)."""
    async with AsyncExitStack() as stack:
        s = await world(client)
        ana, ana_user = await driver_member(app, client, s["ws"], "ana@example.com", stack)
        ben, ben_user = await driver_member(app, client, s["ws"], "ben@example.com", stack)
        dee, dee_user = await driver_member(app, client, s["ws"], "dee@example.com", stack)
        drivers = {
            "Ana": await driver_record(client, s["ws"], "Ana", ana_user),
            "Ben": await driver_record(client, s["ws"], "Ben", ben_user),
            "Cy": await driver_record(client, s["ws"], "Cy", None),
            "Dee": await driver_record(client, s["ws"], "Dee", dee_user),
        }
        vans = await tiny_vans(client, s["ws"], 3)
        plan = await optimized_plan(app, client, sessions, s, vans)
        yield {
            **s,
            "owner": client,
            "ana": ana,
            "ben": ben,
            "dee": dee,
            "drivers": drivers,
            "plan": plan,
            "sessions": sessions,
        }


def url(n: dict[str, Any], path: str) -> str:
    return f"/api/v1/workspaces/{n['ws']}{path}"


async def inbox(c: AsyncClient, n: dict[str, Any], unread: bool = False) -> dict[str, Any]:
    response = await c.get(url(n, f"/notifications?unread={str(unread).lower()}"))
    assert response.status_code == 200, response.text
    got: dict[str, Any] = response.json()
    return got


def of_type(box: dict[str, Any], kind: str) -> list[dict[str, Any]]:
    return [i for i in box["items"] if i["type"] == kind]


async def publish_all(n: dict[str, Any]) -> dict[str, dict[str, Any]]:
    """Publish route 0 → Ana, 1 → Ben, 2 → Cy; returns the results routes by driver."""
    names = ["Ana", "Ben", "Cy"]
    published = await publish(
        n["owner"],
        n["ws"],
        n["plan"]["id"],
        [
            {"vehicle_id": r["vehicle_id"], "driver_id": n["drivers"][names[i]]}
            for i, r in enumerate(n["plan"]["routes"])
        ],
    )
    assert published.status_code == 200, published.text
    results = (await n["owner"].get(url(n, f"/route-plans/{n['plan']['id']}/results"))).json()
    return {r["driver_name"]: r for r in results["optimized"]["routes"]}


async def test_publish_notifies_linked_drivers(n: dict[str, Any]) -> None:
    routes = await publish_all(n)

    ana = of_type(await inbox(n["ana"], n), "route_assigned")
    assert len(ana) == 1
    payload = ana[0]["payload"]
    assert payload["plan_id"] == n["plan"]["id"]
    assert payload["plan_name"] == "Tuesday north"
    assert payload["route_id"] == routes["Ana"]["route_id"]
    assert payload["vehicle_name"] == routes["Ana"]["vehicle_name"]
    assert payload["stops"] == 1
    assert payload["plan_date"] == str(today())
    assert ana[0]["read_at"] is None
    assert len(of_type(await inbox(n["ben"], n), "route_assigned")) == 1
    assert of_type(await inbox(n["owner"], n), "route_assigned") == [], "not to the publisher"


async def test_reassign_notifies_new_and_old_driver(n: dict[str, Any]) -> None:
    routes = await publish_all(n)
    route_id = routes["Ana"]["route_id"]

    moved = await n["owner"].post(
        url(n, f"/routes/{route_id}/assign"),
        json={"driver_id": n["drivers"]["Dee"]},
        headers=csrf_headers(n["owner"]),
    )
    assert moved.status_code == 200, moved.text
    again = await n["owner"].post(
        url(n, f"/routes/{route_id}/assign"),
        json={"driver_id": n["drivers"]["Dee"]},
        headers=csrf_headers(n["owner"]),
    )
    assert again.status_code == 200, again.text

    dee = of_type(await inbox(n["dee"], n), "route_assigned")
    assert [i["payload"]["route_id"] for i in dee] == [route_id], "same driver again sends nothing"
    gone = of_type(await inbox(n["ana"], n), "route_unassigned")
    assert len(gone) == 1
    assert gone[0]["payload"]["vehicle_name"] == routes["Ana"]["vehicle_name"]
    assert gone[0]["payload"]["plan_name"] == "Tuesday north"


async def test_unpublish_notifies_drivers(n: dict[str, Any]) -> None:
    await publish_all(n)

    response = await n["owner"].post(
        url(n, f"/route-plans/{n['plan']['id']}/unpublish"), headers=csrf_headers(n["owner"])
    )
    assert response.status_code == 200, response.text

    for who in ("ana", "ben"):
        gone = of_type(await inbox(n[who], n), "route_unassigned")
        assert len(gone) == 1, who
        assert gone[0]["payload"]["plan_id"] == n["plan"]["id"]


async def test_failed_stop_and_route_completed_notify_publisher(n: dict[str, Any]) -> None:
    routes = await publish_all(n)
    ana = n["ana"]
    route = routes["Ana"]
    started = await ana.post(
        url(n, f"/routes/{route['route_id']}/start"), headers=csrf_headers(ana)
    )
    assert started.status_code == 200, started.text

    failed = await ana.post(
        url(n, f"/route-stops/{route['stops'][0]['stop_id']}/status"),
        json={"status": "failed", "reason": "customer_absent"},
        headers=csrf_headers(ana),
    )
    assert failed.status_code == 200, failed.text

    owner = await inbox(n["owner"], n)
    stop = of_type(owner, "stop_failed")
    assert len(stop) == 1
    assert stop[0]["payload"]["reference"] == route["stops"][0]["reference"]
    assert stop[0]["payload"]["reason"] == "customer_absent"
    assert stop[0]["payload"]["route_id"] == route["route_id"]
    done = of_type(owner, "route_completed")
    assert len(done) == 1
    assert done[0]["payload"]["vehicle_name"] == route["vehicle_name"]
    assert (done[0]["payload"]["delivered"], done[0]["payload"]["failed"]) == (0, 1)
    mine = await inbox(ana, n)
    assert of_type(mine, "stop_failed") == [] and of_type(mine, "route_completed") == []


async def test_job_completed_and_failed_notify_creator(app: FastAPI, n: dict[str, Any]) -> None:
    done = of_type(await inbox(n["owner"], n), "optimization_completed")
    assert len(done) == 1
    assert done[0]["payload"] == {
        "plan_id": n["plan"]["id"],
        "plan_name": "Tuesday north",
        "routes": 3,
        "unassigned": 0,
    }

    tiny = await make_vehicle(n["owner"], n["ws"], "ONE", capacity_kg="15")
    plan = (
        await n["owner"].post(
            url(n, "/route-plans"),
            json=body(n, vehicle_ids=[tiny], name="Too small"),
            headers=csrf_headers(n["owner"]),
        )
    ).json()
    submitted = await n["owner"].post(
        url(n, f"/route-plans/{plan['id']}/optimize"),
        headers={**csrf_headers(n["owner"]), "Idempotency-Key": "fail-1"},
    )
    assert submitted.status_code == 202, submitted.text
    await run_one_job(n["sessions"], FakeRoadRouter(), app.state.settings)

    failed = of_type(await inbox(n["owner"], n), "optimization_failed")
    assert len(failed) == 1
    assert failed[0]["payload"]["plan_id"] == plan["id"]
    assert failed[0]["payload"]["plan_name"] == "Too small"
    assert failed[0]["payload"]["error_code"] in {"INFEASIBLE", "NO_SOLUTION_FOUND"}


async def test_cancelled_job_does_not_notify(app: FastAPI, n: dict[str, Any]) -> None:
    before = len((await inbox(n["owner"], n))["items"])
    plan = (
        await n["owner"].post(
            url(n, "/route-plans"), json=body(n, name="Cancel me"), headers=csrf_headers(n["owner"])
        )
    ).json()
    job = (
        await n["owner"].post(
            url(n, f"/route-plans/{plan['id']}/optimize"),
            headers={**csrf_headers(n["owner"]), "Idempotency-Key": "cancel-1"},
        )
    ).json()

    cancelled = await n["owner"].post(
        url(n, f"/optimization-jobs/{job['id']}/cancel"), headers=csrf_headers(n["owner"])
    )
    assert cancelled.status_code == 202, cancelled.text
    await run_one_job(n["sessions"], FakeRoadRouter(), app.state.settings)

    assert len((await inbox(n["owner"], n))["items"]) == before


async def test_failed_publish_creates_no_notification(
    n: dict[str, Any], db_session: AsyncSession
) -> None:
    first = n["plan"]["routes"][0]
    response = await publish(
        n["owner"],
        n["ws"],
        n["plan"]["id"],
        [{"vehicle_id": first["vehicle_id"], "driver_id": n["drivers"]["Ana"]}],
    )
    assert response.status_code == 422, response.text

    count = await db_session.scalar(
        select(func.count()).select_from(Notification).where(Notification.type == "route_assigned")
    )
    assert count == 0
    assert of_type(await inbox(n["ana"], n), "route_assigned") == []


async def owner_id(n: dict[str, Any]) -> UUID:
    members = (await n["owner"].get(url(n, "/members"))).json()
    return UUID(next(m["user_id"] for m in members if m["email"] == "planner@example.com"))


async def test_list_is_own_latest_50_with_unread_count(
    n: dict[str, Any], db_session: AsyncSession
) -> None:
    before = (await inbox(n["owner"], n))["unread_count"]
    me = await owner_id(n)
    start = datetime.now(UTC) + timedelta(hours=1)
    for i in range(55):
        db_session.add(
            Notification(
                workspace_id=UUID(n["ws"]),
                user_id=me,
                type="route_completed",
                payload={"i": i},
                created_at=start + timedelta(seconds=i),
            )
        )
    await db_session.flush()

    box = await inbox(n["owner"], n)

    assert len(box["items"]) == 50
    assert box["unread_count"] == before + 55
    assert [i["payload"]["i"] for i in box["items"][:3]] == [54, 53, 52], "newest first"
    assert of_type(await inbox(n["ana"], n), "route_completed") == [], "only your own"


async def test_read_and_read_all(n: dict[str, Any]) -> None:
    await publish_all(n)
    ana = n["ana"]
    item = (await inbox(ana, n, unread=True))["items"][0]

    read = await ana.post(url(n, f"/notifications/{item['id']}/read"), headers=csrf_headers(ana))

    assert read.status_code == 200, read.text
    assert read.json()["read_at"] is not None
    box = await inbox(ana, n, unread=True)
    assert box["unread_count"] == 0 and box["items"] == []
    assert len((await inbox(ana, n))["items"]) == 1, "read items still listed"

    owner = n["owner"]
    unread = (await inbox(owner, n))["unread_count"]
    assert unread >= 1
    all_read = await owner.post(url(n, "/notifications/read-all"), headers=csrf_headers(owner))
    assert all_read.status_code == 200, all_read.text
    assert all_read.json() == {"updated": unread}
    assert (await inbox(owner, n))["unread_count"] == 0
    again = await owner.post(url(n, "/notifications/read-all"), headers=csrf_headers(owner))
    assert again.json() == {"updated": 0}


async def test_cannot_read_someone_elses_notification(n: dict[str, Any]) -> None:
    owners = (await inbox(n["owner"], n, unread=True))["items"][0]

    response = await n["ana"].post(
        url(n, f"/notifications/{owners['id']}/read"), headers=csrf_headers(n["ana"])
    )

    assert response.status_code == 404
    still = (await inbox(n["owner"], n, unread=True))["items"]
    assert owners["id"] in [i["id"] for i in still]


async def test_notifications_are_workspace_scoped(n: dict[str, Any]) -> None:
    other = str((await create_workspace(n["owner"], "Second Co"))["id"])
    mine = (await inbox(n["owner"], n))["items"][0]

    listed = await n["owner"].get(f"/api/v1/workspaces/{other}/notifications")
    crossed = await n["owner"].post(
        f"/api/v1/workspaces/{other}/notifications/{mine['id']}/read",
        headers=csrf_headers(n["owner"]),
    )

    assert listed.status_code == 200
    assert listed.json() == {"items": [], "unread_count": 0}
    assert crossed.status_code == 404
