from typing import Any

import pytest
from fastapi import FastAPI
from httpx import AsyncClient

from tests.conftest import create_workspace, csrf_headers, make_client, register

ORDER = {
    "reference": "MS-1001",
    "customer_name": "SM Megamall receiving",
    "address": "EDSA corner Doña Julia Vargas Ave, Mandaluyong",
    "weight_kg": "8",
    "priority": "high",
    "window_start": "2026-12-02T09:00:00+08:00",
    "window_end": "2026-12-02T12:00:00+08:00",
}


@pytest.fixture
async def ws(client: AsyncClient) -> str:
    await register(client, email="owner@example.com")
    return str((await create_workspace(client))["id"])


def url(ws: str, path: str = "") -> str:
    return f"/api/v1/workspaces/{ws}/deliveries{path}"


async def create(client: AsyncClient, ws: str, **overrides: Any) -> dict[str, Any]:
    response = await client.post(url(ws), json={**ORDER, **overrides}, headers=csrf_headers(client))
    assert response.status_code == 201, response.text
    body: dict[str, Any] = response.json()
    return body


async def test_create_delivery_defaults(client: AsyncClient, ws: str) -> None:
    delivery = await create(client, ws)

    assert delivery["status"] == "pending"
    assert delivery["location_status"] == "pending"
    assert delivery["lat"] is None
    assert delivery["service_minutes"] == 5
    assert delivery["weight_kg"] == "8.00"
    assert delivery["window_start"] == "2026-12-02T01:00:00Z"


async def test_create_with_coordinates_is_verified(client: AsyncClient, ws: str) -> None:
    delivery = await create(client, ws, lat=14.585, lng=121.0567)

    assert delivery["location_status"] == "verified"
    assert delivery["geocode_source"] == "manual"


async def test_duplicate_reference_conflicts(client: AsyncClient, ws: str) -> None:
    await create(client, ws)

    response = await client.post(url(ws), json=ORDER, headers=csrf_headers(client))

    assert response.status_code == 409
    assert response.json()["error"]["code"] == "DELIVERY_REFERENCE_TAKEN"


@pytest.mark.parametrize(
    "bad",
    [
        {"window_end": "2026-12-02T08:00:00+08:00"},
        {"window_start": "2026-12-02T09:00:00"},
        {"weight_kg": "-1"},
        {"service_minutes": 500},
        {"priority": "asap"},
        {"lat": 14.5},
    ],
)
async def test_validation(client: AsyncClient, ws: str, bad: dict[str, Any]) -> None:
    response = await client.post(url(ws), json={**ORDER, **bad}, headers=csrf_headers(client))

    assert response.status_code == 422


async def test_list_filters_search_and_paging(client: AsyncClient, ws: str) -> None:
    await create(client, ws, reference="A-1", customer_name="Greenhills Mall", priority="low")
    await create(client, ws, reference="A-2", customer_name="Trinoma", priority="urgent")
    await create(client, ws, reference="B-3", customer_name="SM North", priority="urgent")

    urgent = (await client.get(url(ws), params={"priority": "urgent"})).json()
    searched = (await client.get(url(ws), params={"q": "green"})).json()
    paged = (await client.get(url(ws), params={"page_size": 2, "sort": "reference"})).json()

    assert {d["reference"] for d in urgent["items"]} == {"A-2", "B-3"}
    assert [d["reference"] for d in searched["items"]] == ["A-1"]
    assert paged["total"] == 3
    assert [d["reference"] for d in paged["items"]] == ["A-1", "A-2"]


async def test_editing_address_resets_location(client: AsyncClient, ws: str) -> None:
    delivery = await create(client, ws, lat=14.585, lng=121.0567)

    response = await client.patch(
        url(ws, f"/{delivery['id']}"),
        json={"address": "Somewhere else, Pasig"},
        headers=csrf_headers(client),
    )

    body = response.json()
    assert body["location_status"] == "pending"
    assert body["lat"] is None


async def test_set_location_by_pin(client: AsyncClient, ws: str) -> None:
    delivery = await create(client, ws)

    response = await client.put(
        url(ws, f"/{delivery['id']}/location"),
        json={"lat": 14.59, "lng": 121.06, "label": "Pinned on map"},
        headers=csrf_headers(client),
    )

    body = response.json()
    assert body["location_status"] == "verified"
    assert body["geocode_source"] == "manual"
    assert (body["lat"], body["lng"]) == (14.59, 121.06)


async def test_cancel_records_history(client: AsyncClient, ws: str) -> None:
    delivery = await create(client, ws)

    cancelled = await client.post(
        url(ws, f"/{delivery['id']}/cancel"),
        json={"reason": "Customer called to cancel"},
        headers=csrf_headers(client),
    )
    history = (await client.get(url(ws, f"/{delivery['id']}/history"))).json()

    assert cancelled.json()["status"] == "cancelled"
    assert [(h["from_status"], h["to_status"]) for h in history] == [
        (None, "pending"),
        ("pending", "cancelled"),
    ]
    assert history[-1]["reason"] == "Customer called to cancel"


async def test_cancelled_delivery_is_locked(client: AsyncClient, ws: str) -> None:
    delivery = await create(client, ws)
    await client.post(url(ws, f"/{delivery['id']}/cancel"), json={}, headers=csrf_headers(client))

    edit = await client.patch(
        url(ws, f"/{delivery['id']}"), json={"notes": "x"}, headers=csrf_headers(client)
    )
    delete = await client.delete(url(ws, f"/{delivery['id']}"), headers=csrf_headers(client))

    assert edit.status_code == 409
    assert edit.json()["error"]["code"] == "DELIVERY_LOCKED"
    assert delete.status_code == 409


async def test_delete_pending_delivery(client: AsyncClient, ws: str) -> None:
    delivery = await create(client, ws)

    response = await client.delete(url(ws, f"/{delivery['id']}"), headers=csrf_headers(client))
    listed = (await client.get(url(ws))).json()

    assert response.status_code == 204
    assert listed["total"] == 0


async def test_reference_reusable_after_delete(client: AsyncClient, ws: str) -> None:
    delivery = await create(client, ws)
    await client.delete(url(ws, f"/{delivery['id']}"), headers=csrf_headers(client))

    again = await client.post(url(ws), json=ORDER, headers=csrf_headers(client))

    assert again.status_code == 201


async def test_summary_counts(client: AsyncClient, ws: str) -> None:
    await create(client, ws, reference="A-1")
    await create(client, ws, reference="A-2", lat=14.5, lng=121.0)
    third = await create(client, ws, reference="A-3")
    await client.post(url(ws, f"/{third['id']}/cancel"), json={}, headers=csrf_headers(client))

    summary = (await client.get(url(ws, "/summary"))).json()

    assert summary["total"] == 3
    assert summary["by_status"] == {"pending": 2, "cancelled": 1}
    # Cancelled deliveries never need locating, so location counts leave them out.
    assert summary["by_location_status"] == {"pending": 1, "verified": 1}


async def test_other_workspace_gets_404(app: FastAPI, client: AsyncClient, ws: str) -> None:
    delivery = await create(client, ws)
    async with make_client(app) as other:
        await register(other, email="other@example.com")
        fetched = await other.get(url(ws, f"/{delivery['id']}"))
        listed = await other.get(url(ws))

    assert fetched.status_code == 404
    assert listed.status_code == 404
