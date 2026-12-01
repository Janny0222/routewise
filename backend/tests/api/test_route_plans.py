"""Route plans: the saved selection an optimization runs on (Phase 6, Task 2)."""

from typing import Any

import pytest
from fastapi import FastAPI
from httpx import AsyncClient

from tests.conftest import create_workspace, csrf_headers, make_client, register

STOPS = {
    "RP-1": (14.5850, 121.0567),
    "RP-2": (14.6531, 121.0336),
    "RP-3": (14.5509, 121.0509),
}


def url(ws: str, path: str = "") -> str:
    return f"/api/v1/workspaces/{ws}/route-plans{path}"


async def make_vehicle(client: AsyncClient, ws: str, code: str, **extra: Any) -> str:
    response = await client.post(
        f"/api/v1/workspaces/{ws}/vehicles",
        json={
            "name": f"Van {code}",
            "code": code,
            "type": "van",
            "capacity_kg": "500",
            "km_per_liter": "10",
            **extra,
        },
        headers=csrf_headers(client),
    )
    assert response.status_code == 201, response.text
    return str(response.json()["id"])


async def seed(client: AsyncClient, email: str = "planner@example.com") -> dict[str, Any]:
    await register(client, email=email)
    ws = str((await create_workspace(client))["id"])
    h = csrf_headers(client)
    depot = (
        await client.post(
            f"/api/v1/workspaces/{ws}/warehouses",
            json={"name": "Hub", "address": "Pasig", "lat": 14.5794, "lng": 121.0819},
            headers=h,
        )
    ).json()["id"]
    ids = {}
    for ref, (lat, lng) in STOPS.items():
        ids[ref] = (
            await client.post(
                f"/api/v1/workspaces/{ws}/deliveries",
                json={
                    "reference": ref,
                    "customer_name": ref,
                    "address": ref,
                    "lat": lat,
                    "lng": lng,
                    "weight_kg": "10",
                },
                headers=h,
            )
        ).json()["id"]
    vans = [await make_vehicle(client, ws, "V1"), await make_vehicle(client, ws, "V2")]
    return {"ws": ws, "depot": depot, "ids": ids, "vans": vans}


@pytest.fixture
async def s(client: AsyncClient) -> dict[str, Any]:
    return await seed(client)


def body(s: dict[str, Any], refs: list[str] | None = None, **extra: Any) -> dict[str, Any]:
    refs = refs if refs is not None else list(STOPS)
    return {
        "name": "Tuesday north",
        "warehouse_id": s["depot"],
        "delivery_ids": [s["ids"][r] for r in refs],
        "vehicle_ids": s["vans"],
        "allow_drops": False,
        **extra,
    }


async def create(client: AsyncClient, s: dict[str, Any], **extra: Any) -> Any:
    return await client.post(url(s["ws"]), json=body(s, **extra), headers=csrf_headers(client))


async def test_create_get_list_keep_pick_order(client: AsyncClient, s: dict[str, Any]) -> None:
    response = await create(client, s, refs=["RP-3", "RP-1"])

    assert response.status_code == 201, response.text
    plan = response.json()
    assert plan["status"] == "draft"
    assert plan["delivery_ids"] == [s["ids"]["RP-3"], s["ids"]["RP-1"]]
    assert plan["vehicle_ids"] == s["vans"]
    assert plan["active_job"] is None and plan["last_job"] is None

    got = (await client.get(url(s["ws"], f"/{plan['id']}"))).json()
    assert got == plan
    listed = (await client.get(url(s["ws"]))).json()
    assert [p["id"] for p in listed] == [plan["id"]]


async def test_patch_selection_returns_to_draft(client: AsyncClient, s: dict[str, Any]) -> None:
    plan = (await create(client, s)).json()

    response = await client.patch(
        url(s["ws"], f"/{plan['id']}"),
        json={"delivery_ids": [s["ids"]["RP-2"]], "allow_drops": True},
        headers=csrf_headers(client),
    )

    assert response.status_code == 200, response.text
    updated = response.json()
    assert updated["delivery_ids"] == [s["ids"]["RP-2"]]
    assert updated["allow_drops"] is True
    assert updated["status"] == "draft"
    assert updated["vehicle_ids"] == s["vans"]


async def test_cancelled_delivery_is_refused(client: AsyncClient, s: dict[str, Any]) -> None:
    cancelled = await client.post(
        f"/api/v1/workspaces/{s['ws']}/deliveries/{s['ids']['RP-1']}/cancel",
        json={},
        headers=csrf_headers(client),
    )
    assert cancelled.status_code == 200, cancelled.text

    response = await create(client, s)

    assert response.status_code == 422
    assert response.json()["error"]["code"] == "DELIVERY_NOT_PLANNABLE"


async def test_unavailable_vehicle_is_refused(client: AsyncClient, s: dict[str, Any]) -> None:
    broken = await make_vehicle(client, s["ws"], "V9", status="maintenance")

    response = await create(client, s, vehicle_ids=[broken])

    assert response.status_code == 422
    assert response.json()["error"]["code"] == "VEHICLE_NOT_AVAILABLE"


async def test_needs_a_vehicle(client: AsyncClient, s: dict[str, Any]) -> None:
    response = await create(client, s, vehicle_ids=[])

    assert response.status_code == 422


async def test_foreign_vehicle_and_delivery_are_404(
    client: AsyncClient, other_client: AsyncClient, s: dict[str, Any]
) -> None:
    other = await seed(other_client, email="other@example.com")

    foreign_vehicle = await create(client, s, vehicle_ids=other["vans"][:1])
    foreign_delivery = await client.post(
        url(s["ws"]),
        json={**body(s), "delivery_ids": [other["ids"]["RP-1"]]},
        headers=csrf_headers(client),
    )

    assert foreign_vehicle.status_code == 404
    assert foreign_delivery.status_code == 404


async def test_caps_on_stops_and_vehicles(
    client: AsyncClient, s: dict[str, Any], app: FastAPI, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(app.state.settings, "max_stops_per_optimization", 2)
    monkeypatch.setattr(app.state.settings, "max_vehicles_per_optimization", 1)

    too_many_stops = await create(client, s, vehicle_ids=s["vans"][:1])
    too_many_vehicles = await create(client, s, refs=["RP-1"])

    assert too_many_stops.json()["error"]["code"] == "TOO_MANY_STOPS"
    assert too_many_vehicles.json()["error"]["code"] == "TOO_MANY_VEHICLES"


async def test_results_before_any_run_is_404(client: AsyncClient, s: dict[str, Any]) -> None:
    plan = (await create(client, s)).json()

    response = await client.get(url(s["ws"], f"/{plan['id']}/results"))

    assert response.status_code == 404
    assert response.json()["error"]["code"] == "NO_RESULTS"


async def test_plan_of_another_workspace_is_404(
    client: AsyncClient, other_client: AsyncClient, s: dict[str, Any]
) -> None:
    plan = (await create(client, s)).json()
    other = await seed(other_client, email="intruder@example.com")

    for method, path in (("GET", ""), ("PATCH", ""), ("GET", "/results")):
        response = await other_client.request(
            method,
            url(other["ws"], f"/{plan['id']}{path}"),
            json={"name": "pwned"} if method == "PATCH" else None,
            headers=csrf_headers(other_client),
        )
        assert response.status_code == 404, (method, path)


async def test_viewer_can_read_but_not_create(
    app: FastAPI, client: AsyncClient, s: dict[str, Any]
) -> None:
    plan = (await create(client, s)).json()
    invite = (
        await client.post(
            f"/api/v1/workspaces/{s['ws']}/invitations",
            json={"email": "viewer@example.com", "role": "viewer"},
            headers=csrf_headers(client),
        )
    ).json()
    token = invite["accept_url"].rsplit("/", 1)[1]
    async with make_client(app) as viewer:
        await register(viewer, email="viewer@example.com")
        await viewer.post(f"/api/v1/invitations/{token}/accept", headers=csrf_headers(viewer))

        assert (await viewer.get(url(s["ws"], f"/{plan['id']}"))).status_code == 200
        refused = await viewer.post(url(s["ws"]), json=body(s), headers=csrf_headers(viewer))
        assert refused.status_code == 403
