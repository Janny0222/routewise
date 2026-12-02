"""Phase 7c, Task 2: the workspace's provider usage against daily budgets."""

from datetime import UTC, datetime, timedelta
from uuid import UUID

from fastapi import FastAPI
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import ApiUsageDaily
from app.services.geocoding import ENDPOINT
from tests.conftest import create_workspace, csrf_headers, make_client, register


async def setup(client: AsyncClient) -> str:
    await register(client, email="usage@example.com")
    return str((await create_workspace(client, "Usage Co"))["id"])


def row(ws: str | None, provider: str, day: int = 0, **counts: int) -> ApiUsageDaily:
    return ApiUsageDaily(
        workspace_id=UUID(ws) if ws else None,
        provider=provider,
        endpoint=ENDPOINT,
        day=datetime.now(UTC).date() - timedelta(days=day),
        requests=counts.get("requests", 0),
        cache_hits=counts.get("cache_hits", 0),
        errors=counts.get("errors", 0),
        rate_limited=counts.get("rate_limited", 0),
    )


async def usage(c: AsyncClient, ws: str) -> dict:  # type: ignore[type-arg]
    response = await c.get(f"/api/v1/workspaces/{ws}/usage")
    assert response.status_code == 200, response.text
    return response.json()  # type: ignore[no-any-return]


async def test_usage_days_and_today_status(
    app: FastAPI, client: AsyncClient, db_session: AsyncSession
) -> None:
    ws = await setup(client)
    other = await create_workspace(client, "Other Co")
    name = app.state.geocoder.name if hasattr(app.state, "geocoder") else "fixture"
    settings = app.state.settings
    budget = settings.geocode_workspace_daily_budget
    db_session.add_all(
        [
            row(ws, name, requests=int(budget * 0.8), cache_hits=5, errors=1),
            row(ws, name, day=2, requests=3),
            row(str(other["id"]), name, requests=7),
            row(ws, name, day=40, requests=9),  # outside the default 7 days
        ]
    )
    await db_session.flush()

    got = await usage(client, ws)

    today = datetime.now(UTC).date()
    assert got["to"] == str(today) and got["from"] == str(today - timedelta(days=6))
    assert [(d["day"], d["requests"]) for d in got["days"]] == [
        (str(today), int(budget * 0.8)),
        (str(today - timedelta(days=2)), 3),
    ], "this workspace only, newest first, inside the range"
    assert got["days"][0]["cache_hits"] == 5 and got["days"][0]["errors"] == 1
    geocode = next(t for t in got["today"] if t["endpoint"] == ENDPOINT)
    assert geocode["provider"] == name
    assert geocode["workspace_used"] == int(budget * 0.8)
    assert geocode["workspace_budget"] == budget
    assert geocode["global_used"] == int(budget * 0.8) + 7
    assert geocode["global_budget"] == settings.geocode_daily_budget
    assert geocode["status"] == "warning"

    db_session.add(row(None, name, requests=settings.geocode_daily_budget))
    await db_session.flush()
    exhausted = next(t for t in (await usage(client, ws))["today"] if t["endpoint"] == ENDPOINT)
    assert exhausted["status"] == "exhausted", "the shared global budget counts too"


async def test_usage_ok_when_quiet(client: AsyncClient) -> None:
    ws = await setup(client)

    got = await usage(client, ws)

    assert got["days"] == []
    assert all(t["status"] == "ok" and t["workspace_used"] == 0 for t in got["today"])
    assert {t["endpoint"] for t in got["today"]} >= {ENDPOINT}


async def test_viewer_cannot_read_usage_403(app: FastAPI, client: AsyncClient) -> None:
    ws = await setup(client)
    invite = await client.post(
        f"/api/v1/workspaces/{ws}/invitations",
        json={"email": "viewer@example.com", "role": "viewer"},
        headers=csrf_headers(client),
    )
    token = invite.json()["accept_url"].rsplit("/", 1)[1]
    async with make_client(app) as viewer:
        await register(viewer, email="viewer@example.com")
        await viewer.post(f"/api/v1/invitations/{token}/accept", headers=csrf_headers(viewer))

        assert (await viewer.get(f"/api/v1/workspaces/{ws}/usage")).status_code == 403


async def test_usage_range_invalid_422(client: AsyncClient) -> None:
    ws = await setup(client)
    today = datetime.now(UTC).date()

    response = await client.get(
        f"/api/v1/workspaces/{ws}/usage?from={today}&to={today - timedelta(days=1)}"
    )

    assert response.status_code == 422
    assert response.json()["error"]["code"] == "RANGE_INVALID"
