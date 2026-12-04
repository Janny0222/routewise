from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import ActivityLog
from tests.conftest import create_workspace, csrf_headers, register


async def test_create_workspace_makes_caller_owner(client: AsyncClient) -> None:
    await register(client)

    ws = await create_workspace(client)

    assert ws["name"] == "MetroSwift Logistics"
    assert ws["slug"] == "metroswift-logistics"
    assert ws["role"] == "owner"
    assert ws["timezone"] == "Asia/Manila"
    assert ws["currency"] == "PHP"
    assert ws["distance_unit"] == "km"


async def test_workspace_appears_in_me(client: AsyncClient) -> None:
    await register(client)
    ws = await create_workspace(client)

    me = (await client.get("/api/v1/auth/me")).json()

    assert me["memberships"] == [
        {
            "workspace_id": ws["id"],
            "workspace_name": "MetroSwift Logistics",
            "role": "owner",
            "demo_expires_at": None,
        }
    ]


async def test_duplicate_names_get_unique_slugs(client: AsyncClient) -> None:
    await register(client)

    a = await create_workspace(client, "Acme")
    b = await create_workspace(client, "Acme")

    assert a["slug"] == "acme"
    assert b["slug"] != "acme" and b["slug"].startswith("acme-")


async def test_invalid_timezone_and_currency_rejected(client: AsyncClient) -> None:
    await register(client)
    headers = csrf_headers(client)

    bad_tz = await client.post(
        "/api/v1/workspaces", json={"name": "X", "timezone": "Mars/Base"}, headers=headers
    )
    bad_cur = await client.post(
        "/api/v1/workspaces", json={"name": "X", "currency": "peso"}, headers=headers
    )

    assert bad_tz.status_code == 422
    assert bad_cur.status_code == 422


async def test_list_shows_only_my_workspaces(
    client: AsyncClient, other_client: AsyncClient
) -> None:
    await register(client)
    await register(other_client, email="bea@example.com")
    mine = await create_workspace(client, "Mine")
    await create_workspace(other_client, "Theirs")

    response = await client.get("/api/v1/workspaces")

    body = response.json()
    assert body["total"] == 1
    assert [w["id"] for w in body["items"]] == [mine["id"]]
    assert body["page"] == 1


async def test_list_requires_auth(client: AsyncClient) -> None:
    response = await client.get("/api/v1/workspaces")

    assert response.status_code == 401


async def test_rename_workspace(client: AsyncClient) -> None:
    await register(client)
    ws = await create_workspace(client)

    response = await client.patch(
        f"/api/v1/workspaces/{ws['id']}",
        json={"name": "MetroSwift PH"},
        headers=csrf_headers(client),
    )

    assert response.status_code == 200
    assert response.json()["name"] == "MetroSwift PH"


async def test_deleted_workspace_disappears(client: AsyncClient) -> None:
    await register(client)
    ws = await create_workspace(client)

    deleted = await client.delete(f"/api/v1/workspaces/{ws['id']}", headers=csrf_headers(client))
    get_after = await client.get(f"/api/v1/workspaces/{ws['id']}")
    me = (await client.get("/api/v1/auth/me")).json()

    assert deleted.status_code == 204
    assert get_after.status_code == 404
    assert me["memberships"] == []


async def test_settings_defaults(client: AsyncClient) -> None:
    await register(client)
    ws = await create_workspace(client)

    response = await client.get(f"/api/v1/workspaces/{ws['id']}/settings")

    assert response.status_code == 200
    assert response.json() == {
        "fuel_price_per_l": "62.50",
        "driver_hourly_cost": "100.00",
        "maint_cost_per_km": "0.00",
        "solver_time_limit_s": 10,
        "allow_drops_default": False,
    }


async def test_update_settings_validates_ranges(client: AsyncClient) -> None:
    await register(client)
    ws = await create_workspace(client)
    url = f"/api/v1/workspaces/{ws['id']}/settings"
    headers = csrf_headers(client)

    ok = await client.patch(url, json={"fuel_price_per_l": "70.25"}, headers=headers)
    too_long = await client.patch(url, json={"solver_time_limit_s": 61}, headers=headers)
    negative = await client.patch(url, json={"driver_hourly_cost": "-1"}, headers=headers)

    assert ok.status_code == 200
    assert ok.json()["fuel_price_per_l"] == "70.25"
    assert too_long.status_code == 422
    assert negative.status_code == 422


async def test_workspace_creation_is_logged(client: AsyncClient, db_session: AsyncSession) -> None:
    await register(client)
    ws = await create_workspace(client)

    rows = (await db_session.scalars(select(ActivityLog))).all()

    assert [(r.action, str(r.workspace_id)) for r in rows] == [("workspace.created", ws["id"])]
