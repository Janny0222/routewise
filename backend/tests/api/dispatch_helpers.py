"""Shared setup for dispatch tests: an optimized plan plus driver members and records."""

from contextlib import AsyncExitStack
from datetime import date
from typing import Any
from zoneinfo import ZoneInfo

from fastapi import FastAPI
from httpx import AsyncClient

from app.services.optimization_jobs import run_one_job
from tests.api.test_route_plans import body, make_vehicle, seed
from tests.conftest import csrf_headers, make_client, register
from tests.fakes import FakeRoadRouter


def today() -> date:
    from datetime import datetime

    return datetime.now(ZoneInfo("Asia/Manila")).date()


async def driver_member(
    app: FastAPI, owner: AsyncClient, ws: str, email: str, stack: AsyncExitStack
) -> tuple[AsyncClient, str]:
    """Invite and accept a Driver-role member; returns their client and user id."""
    invite = await owner.post(
        f"/api/v1/workspaces/{ws}/invitations",
        json={"email": email, "role": "driver"},
        headers=csrf_headers(owner),
    )
    assert invite.status_code == 201, invite.text
    token = invite.json()["accept_url"].rsplit("/", 1)[1]
    client = await stack.enter_async_context(make_client(app))
    await register(client, email=email)
    accepted = await client.post(
        f"/api/v1/invitations/{token}/accept", headers=csrf_headers(client)
    )
    assert accepted.status_code < 300, accepted.text
    members = (await owner.get(f"/api/v1/workspaces/{ws}/members")).json()
    user_id = next(m["user_id"] for m in members if m["email"] == email)
    return client, str(user_id)


async def driver_record(owner: AsyncClient, ws: str, name: str, user_id: str | None) -> str:
    response = await owner.post(
        f"/api/v1/workspaces/{ws}/drivers",
        json={"name": name, "user_id": user_id},
        headers=csrf_headers(owner),
    )
    assert response.status_code == 201, response.text
    return str(response.json()["id"])


async def optimized_plan(
    app: FastAPI,
    owner: AsyncClient,
    sessions: Any,
    s: dict[str, Any],
    vehicle_ids: list[str],
) -> dict[str, Any]:
    """Create a plan over all seeded deliveries, optimize it, and run the job."""
    response = await owner.post(
        f"/api/v1/workspaces/{s['ws']}/route-plans",
        json=body(s, vehicle_ids=vehicle_ids),
        headers=csrf_headers(owner),
    )
    assert response.status_code == 201, response.text
    plan: dict[str, Any] = response.json()
    submitted = await owner.post(
        f"/api/v1/workspaces/{s['ws']}/route-plans/{plan['id']}/optimize",
        headers={**csrf_headers(owner), "Idempotency-Key": f"k-{plan['id']}"},
    )
    assert submitted.status_code == 202, submitted.text
    await run_one_job(sessions, FakeRoadRouter(), app.state.settings)
    results = (
        await owner.get(f"/api/v1/workspaces/{s['ws']}/route-plans/{plan['id']}/results")
    ).json()
    plan["routes"] = results["optimized"]["routes"]
    return plan


async def world(owner: AsyncClient, email: str = "planner@example.com") -> dict[str, Any]:
    """Seeded workspace (depot, RP-1..3 at 10 kg, two 500 kg vans) with a 1 s solver."""
    s = await seed(owner, email=email)
    settings = await owner.patch(
        f"/api/v1/workspaces/{s['ws']}/settings",
        json={"solver_time_limit_s": 1},
        headers=csrf_headers(owner),
    )
    assert settings.status_code == 200, settings.text
    return s


async def tiny_vans(owner: AsyncClient, ws: str, n: int) -> list[str]:
    """Vans that fit one 10 kg delivery each — forces one route per van."""
    return [await make_vehicle(owner, ws, f"T{i}", capacity_kg="15") for i in range(n)]


async def publish(
    owner: AsyncClient, ws: str, plan_id: str, assignments: list[dict[str, str]], **extra: Any
) -> Any:
    return await owner.post(
        f"/api/v1/workspaces/{ws}/route-plans/{plan_id}/publish",
        json={"plan_date": str(today()), "assignments": assignments, **extra},
        headers=csrf_headers(owner),
    )
