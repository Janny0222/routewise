from typing import Any

import pytest
from fastapi import FastAPI
from httpx import AsyncClient

from tests.conftest import create_workspace, csrf_headers, make_client, register


@pytest.fixture
async def ws(client: AsyncClient) -> str:
    await register(client, email="owner@example.com")
    return str((await create_workspace(client))["id"])


async def new_delivery(client: AsyncClient, ws: str, address: str) -> dict[str, Any]:
    response = await client.post(
        f"/api/v1/workspaces/{ws}/deliveries",
        json={
            "reference": f"R-{abs(hash(address)) % 10000}",
            "customer_name": "C",
            "address": address,
        },
        headers=csrf_headers(client),
    )
    body: dict[str, Any] = response.json()
    return body


async def locate(client: AsyncClient, ws: str, delivery_id: str) -> Any:
    return await client.post(
        f"/api/v1/workspaces/{ws}/deliveries/{delivery_id}/locate", headers=csrf_headers(client)
    )


async def test_search_returns_candidates(client: AsyncClient, ws: str) -> None:
    response = await client.post(
        f"/api/v1/workspaces/{ws}/geocode",
        json={"query": "SM Megamall, Mandaluyong"},
        headers=csrf_headers(client),
    )

    body = response.json()
    assert response.status_code == 200
    assert body["candidates"][0]["label"].startswith("SM Megamall")
    assert body["candidates"][0]["precision"] == "address"
    assert "cached" not in body  # shared cache must not leak other workspaces' lookups


async def test_confident_match_verifies_delivery(client: AsyncClient, ws: str) -> None:
    delivery = await new_delivery(client, ws, "SM Megamall, EDSA, Mandaluyong")

    body = (await locate(client, ws, delivery["id"])).json()

    assert body["delivery"]["location_status"] == "verified"
    assert body["delivery"]["geocode_source"] == "fixture"
    assert body["delivery"]["lat"] == pytest.approx(14.585, abs=0.01)


async def test_city_only_match_needs_review_and_keeps_no_coordinates(
    client: AsyncClient, ws: str
) -> None:
    delivery = await new_delivery(client, ws, "Unit 4B, 18 Unknown Street, Quezon City")

    body = (await locate(client, ws, delivery["id"])).json()

    assert body["delivery"]["location_status"] == "needs_review"
    assert body["delivery"]["lat"] is None
    assert body["candidates"][0]["precision"] == "city"


async def test_no_match_fails(client: AsyncClient, ws: str) -> None:
    delivery = await new_delivery(client, ws, "Nowhere at all")

    body = (await locate(client, ws, delivery["id"])).json()

    assert body["delivery"]["location_status"] == "failed"
    assert body["candidates"] == []


async def test_viewer_cannot_spend_geocoding_budget(
    app: FastAPI, client: AsyncClient, ws: str
) -> None:
    invite = (
        await client.post(
            f"/api/v1/workspaces/{ws}/invitations",
            json={"email": "viewer@example.com", "role": "viewer"},
            headers=csrf_headers(client),
        )
    ).json()
    async with make_client(app) as viewer:
        await register(viewer, email="viewer@example.com")
        await viewer.post(
            f"/api/v1/invitations/{invite['accept_url'].rsplit('/', 1)[1]}/accept",
            headers=csrf_headers(viewer),
        )
        response = await viewer.post(
            f"/api/v1/workspaces/{ws}/geocode",
            json={"query": "SM Megamall"},
            headers=csrf_headers(viewer),
        )

    assert response.status_code == 403
