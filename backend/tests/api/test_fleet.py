from typing import Any

import pytest
from fastapi import FastAPI
from httpx import AsyncClient

from tests.conftest import create_workspace, csrf_headers, make_client, register


@pytest.fixture
async def ws(client: AsyncClient) -> str:
    await register(client, email="owner@example.com")
    return str((await create_workspace(client))["id"])


def url(ws: str, path: str) -> str:
    return f"/api/v1/workspaces/{ws}/{path}"


async def post(client: AsyncClient, ws: str, path: str, body: dict[str, Any]) -> Any:
    return await client.post(url(ws, path), json=body, headers=csrf_headers(client))


VAN = {
    "name": "Van 1",
    "code": "VAN-01",
    "plate_number": "NAB 1234",
    "type": "van",
    "capacity_kg": "600",
    "km_per_liter": "9.5",
}
DEPOT = {"name": "MetroSwift Hub", "address": "Pasig City", "lat": 14.5794, "lng": 121.0819}


# --- warehouses ----------------------------------------------------------------------


async def test_first_warehouse_becomes_default(client: AsyncClient, ws: str) -> None:
    first = (await post(client, ws, "warehouses", DEPOT)).json()
    second = (await post(client, ws, "warehouses", {**DEPOT, "name": "North Hub"})).json()

    assert first["is_default"] is True
    assert second["is_default"] is False


async def test_set_default_moves_the_flag(client: AsyncClient, ws: str) -> None:
    await post(client, ws, "warehouses", DEPOT)
    north = (await post(client, ws, "warehouses", {**DEPOT, "name": "North Hub"})).json()

    response = await client.post(
        url(ws, f"warehouses/{north['id']}/set-default"), headers=csrf_headers(client)
    )
    listed = (await client.get(url(ws, "warehouses"))).json()

    assert response.status_code == 200
    assert {w["name"]: w["is_default"] for w in listed} == {
        "MetroSwift Hub": False,
        "North Hub": True,
    }


@pytest.mark.parametrize(
    "bad",
    [{"lat": 91, "lng": 121}, {"lat": 14.5, "lng": 181}, {"lat": 14.5, "lng": None}],
)
async def test_warehouse_coordinates_validated(
    client: AsyncClient, ws: str, bad: dict[str, Any]
) -> None:
    response = await post(client, ws, "warehouses", {**DEPOT, **bad})

    assert response.status_code == 422


async def test_deleted_warehouse_disappears(client: AsyncClient, ws: str) -> None:
    depot = (await post(client, ws, "warehouses", DEPOT)).json()

    deleted = await client.delete(
        url(ws, f"warehouses/{depot['id']}"), headers=csrf_headers(client)
    )
    listed = (await client.get(url(ws, "warehouses"))).json()
    fetched = await client.get(url(ws, f"warehouses/{depot['id']}"))

    assert deleted.status_code == 204
    assert listed == []
    assert fetched.status_code == 404


# --- vehicles & drivers --------------------------------------------------------------


async def test_create_vehicle_with_driver(client: AsyncClient, ws: str) -> None:
    driver = (
        await post(client, ws, "drivers", {"name": "Ramon Cruz", "phone": "0917 123 4567"})
    ).json()

    response = await post(client, ws, "vehicles", {**VAN, "driver_id": driver["id"]})

    assert response.status_code == 201
    body = response.json()
    assert body["driver_id"] == driver["id"]
    assert body["capacity_kg"] == "600.00"
    assert body["status"] == "available"
    assert body["fuel_type"] == "gasoline"


async def test_vehicle_code_unique_per_workspace(client: AsyncClient, ws: str) -> None:
    await post(client, ws, "vehicles", VAN)

    response = await post(client, ws, "vehicles", {**VAN, "name": "Van 2"})

    assert response.status_code == 409
    assert response.json()["error"]["code"] == "VEHICLE_CODE_TAKEN"


async def test_vehicle_rejects_driver_from_another_workspace(
    app: FastAPI, client: AsyncClient, ws: str
) -> None:
    async with make_client(app) as other:
        await register(other, email="other@example.com")
        other_ws = str((await create_workspace(other, "Other Co"))["id"])
        foreign = (await post(other, other_ws, "drivers", {"name": "Not yours"})).json()

    response = await post(client, ws, "vehicles", {**VAN, "driver_id": foreign["id"]})

    assert response.status_code == 422
    assert response.json()["error"]["code"] == "DRIVER_NOT_FOUND"


async def test_deleting_driver_unassigns_vehicle(client: AsyncClient, ws: str) -> None:
    driver = (await post(client, ws, "drivers", {"name": "Ramon Cruz"})).json()
    vehicle = (await post(client, ws, "vehicles", {**VAN, "driver_id": driver["id"]})).json()

    await client.delete(url(ws, f"drivers/{driver['id']}"), headers=csrf_headers(client))
    refreshed = (await client.get(url(ws, f"vehicles/{vehicle['id']}"))).json()

    assert refreshed["driver_id"] is None


async def test_update_vehicle_partial(client: AsyncClient, ws: str) -> None:
    vehicle = (await post(client, ws, "vehicles", VAN)).json()

    response = await client.patch(
        url(ws, f"vehicles/{vehicle['id']}"),
        json={"status": "maintenance", "capacity_kg": "550.5"},
        headers=csrf_headers(client),
    )

    assert response.status_code == 200
    assert response.json()["status"] == "maintenance"
    assert response.json()["capacity_kg"] == "550.50"
    assert response.json()["code"] == "VAN-01"


@pytest.mark.parametrize("bad", [{"capacity_kg": "0"}, {"km_per_liter": "-1"}, {"type": "boat"}])
async def test_vehicle_validation(client: AsyncClient, ws: str, bad: dict[str, Any]) -> None:
    response = await post(client, ws, "vehicles", {**VAN, **bad})

    assert response.status_code == 422


async def test_viewer_can_read_but_not_write(app: FastAPI, client: AsyncClient, ws: str) -> None:
    await post(client, ws, "vehicles", VAN)
    invite = (
        await client.post(
            url(ws, "invitations"),
            json={"email": "viewer@example.com", "role": "viewer"},
            headers=csrf_headers(client),
        )
    ).json()
    token = invite["accept_url"].rsplit("/", 1)[1]
    async with make_client(app) as viewer:
        await register(viewer, email="viewer@example.com")
        await viewer.post(f"/api/v1/invitations/{token}/accept", headers=csrf_headers(viewer))

        listed = await viewer.get(url(ws, "vehicles"))
        created = await post(viewer, ws, "vehicles", {**VAN, "code": "VAN-02"})

    assert listed.status_code == 200
    assert len(listed.json()) == 1
    assert created.status_code == 403


async def test_other_workspace_cannot_see_fleet(app: FastAPI, client: AsyncClient, ws: str) -> None:
    vehicle = (await post(client, ws, "vehicles", VAN)).json()
    async with make_client(app) as other:
        await register(other, email="other@example.com")

        listed = await other.get(url(ws, "vehicles"))
        fetched = await other.get(url(ws, f"vehicles/{vehicle['id']}"))

    assert listed.status_code == 404
    assert fetched.status_code == 404
