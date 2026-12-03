from datetime import UTC, datetime
from typing import Any

import pytest
from fastapi import FastAPI
from httpx import AsyncClient
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.base import new_id
from app.integrations.routing.base import LngLat, RouteGeometry
from app.models import ApiUsageDaily, RoutingRouteCache
from tests.conftest import create_workspace, csrf_headers, make_client, register
from tests.fakes import FakeRoadRouter

STOPS = {
    "MS-1": (14.5850, 121.0567),
    "MS-2": (14.6531, 121.0336),
    "MS-3": (14.5509, 121.0509),
}


@pytest.fixture
async def setup(client: AsyncClient) -> dict[str, Any]:
    await register(client, email="owner@example.com")
    ws = str((await create_workspace(client))["id"])
    h = csrf_headers(client)
    depot = (
        await client.post(
            f"/api/v1/workspaces/{ws}/warehouses",
            json={"name": "Hub", "address": "Pasig", "lat": 14.5794, "lng": 121.0819},
            headers=h,
        )
    ).json()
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
                },
                headers=h,
            )
        ).json()["id"]
    return {"ws": ws, "depot": depot["id"], "ids": ids}


async def check(client: AsyncClient, s: dict[str, Any], refs: list[str], **extra: Any) -> Any:
    return await client.post(
        f"/api/v1/workspaces/{s['ws']}/routing/check",
        json={"warehouse_id": s["depot"], "delivery_ids": [s["ids"][r] for r in refs], **extra},
        headers=csrf_headers(client),
    )


async def test_check_reports_distances_and_is_labeled_estimate(
    client: AsyncClient, setup: dict[str, Any]
) -> None:
    body = (await check(client, setup, ["MS-1", "MS-2"])).json()

    assert body["estimated"] is True
    assert [s["delivery_id"] for s in body["stops"]] == [setup["ids"]["MS-1"], setup["ids"]["MS-2"]]
    assert all(s["reachable"] for s in body["stops"])
    assert body["stops"][0]["from_depot_m"] > 0
    assert body["unreachable_count"] == 0


async def test_preview_returns_geometry_in_the_given_order(
    client: AsyncClient, setup: dict[str, Any]
) -> None:
    response = await client.post(
        f"/api/v1/workspaces/{setup['ws']}/routing/preview",
        json={
            "warehouse_id": setup["depot"],
            "delivery_ids": [setup["ids"]["MS-2"], setup["ids"]["MS-1"]],
            "return_to_depot": True,
        },
        headers=csrf_headers(client),
    )

    body = response.json()
    coords = body["geometry"]["coordinates"]
    assert body["estimated"] is True
    assert body["geometry"]["type"] == "LineString"
    assert coords[0] == coords[-1] == [121.0819, 14.5794]
    assert coords[1] == [STOPS["MS-2"][1], STOPS["MS-2"][0]]
    assert len(body["legs"]) == 3


async def test_matrix_pairs_are_cached_and_reused(
    app: FastAPI, client: AsyncClient, setup: dict[str, Any]
) -> None:
    fake = FakeRoadRouter()
    app.state.router = fake

    first = (await check(client, setup, ["MS-1", "MS-2"])).json()
    await check(client, setup, ["MS-2", "MS-1"])
    await check(client, setup, ["MS-1", "MS-2", "MS-3"])

    assert first["estimated"] is False
    # Same stops in a different order: cached. One new stop: one new full call.
    assert fake.matrix_calls == [3, 4]


async def test_unreachable_stop_is_flagged_not_zeroed(
    app: FastAPI, client: AsyncClient, setup: dict[str, Any]
) -> None:
    app.state.router = FakeRoadRouter(unreachable={(0, 2), (2, 0)})

    body = (await check(client, setup, ["MS-1", "MS-2"])).json()

    stop = body["stops"][1]
    assert stop["reachable"] is False
    assert stop["from_depot_m"] is None and stop["to_depot_m"] is None
    assert "road" in stop["issue"].lower()
    assert body["unreachable_count"] == 1


async def test_workspace_matrix_budget(
    app: FastAPI, client: AsyncClient, setup: dict[str, Any], db_session: AsyncSession
) -> None:
    app.state.router = FakeRoadRouter()
    db_session.add(
        ApiUsageDaily(
            id=new_id(),
            workspace_id=setup["ws"],
            provider="fake-road",
            endpoint="matrix",
            day=datetime.now(UTC).date(),
            requests=app.state.settings.routing_matrix_workspace_daily_budget,
        )
    )
    await db_session.flush()

    response = await check(client, setup, ["MS-1"])

    assert response.status_code == 503
    assert response.json()["error"]["code"] == "ROUTING_BUDGET_EXHAUSTED"


async def test_cancelled_and_unlocated_deliveries_are_refused(
    client: AsyncClient, setup: dict[str, Any]
) -> None:
    ws, h = setup["ws"], csrf_headers(client)
    await client.post(
        f"/api/v1/workspaces/{ws}/deliveries/{setup['ids']['MS-1']}/cancel", json={}, headers=h
    )
    unlocated = (
        await client.post(
            f"/api/v1/workspaces/{ws}/deliveries",
            json={"reference": "NOPE", "customer_name": "x", "address": "y"},
            headers=h,
        )
    ).json()["id"]

    cancelled = await check(client, setup, ["MS-1"])
    not_located = await client.post(
        f"/api/v1/workspaces/{ws}/routing/check",
        json={"warehouse_id": setup["depot"], "delivery_ids": [unlocated]},
        headers=h,
    )

    assert cancelled.status_code == 422
    assert cancelled.json()["error"]["code"] == "DELIVERY_NOT_PLANNABLE"
    assert not_located.status_code == 422
    assert not_located.json()["error"]["code"] == "DELIVERY_NOT_LOCATED"


async def test_other_workspaces_delivery_is_not_found(
    app: FastAPI, client: AsyncClient, setup: dict[str, Any]
) -> None:
    async with make_client(app) as other:
        await register(other, email="other@example.com")
        other_ws = str((await create_workspace(other, "Other"))["id"])
        foreign = (
            await other.post(
                f"/api/v1/workspaces/{other_ws}/deliveries",
                json={
                    "reference": "F",
                    "customer_name": "x",
                    "address": "y",
                    "lat": 14.6,
                    "lng": 121.0,
                },
                headers=csrf_headers(other),
            )
        ).json()["id"]

    response = await client.post(
        f"/api/v1/workspaces/{setup['ws']}/routing/check",
        json={"warehouse_id": setup["depot"], "delivery_ids": [foreign]},
        headers=csrf_headers(client),
    )

    assert response.status_code == 404


async def test_too_many_stops_is_refused(
    app: FastAPI, client: AsyncClient, setup: dict[str, Any]
) -> None:
    app.state.settings = app.state.settings.model_copy(update={"max_matrix_locations": 3})

    response = await check(client, setup, ["MS-1", "MS-2", "MS-3"])

    assert response.status_code == 422
    assert response.json()["error"]["code"] == "TOO_MANY_STOPS"


async def test_duplicate_stops_are_refused(client: AsyncClient, setup: dict[str, Any]) -> None:
    response = await check(client, setup, ["MS-1", "MS-1"])

    assert response.status_code == 422


class RejectingRouter(FakeRoadRouter):
    """ORS answers 4xx when a point can't be snapped to any road."""

    async def route(self, waypoints: list[LngLat]) -> RouteGeometry:
        from app.integrations.routing.base import RoutingError

        raise RoutingError("Could not find routable point", "bad_request")


async def test_unroutable_point_is_a_clear_422_not_a_retry_prompt(
    app: FastAPI, client: AsyncClient, setup: dict[str, Any]
) -> None:
    app.state.router = RejectingRouter()

    response = await client.post(
        f"/api/v1/workspaces/{setup['ws']}/routing/preview",
        json={"warehouse_id": setup["depot"], "delivery_ids": [setup["ids"]["MS-1"]]},
        headers=csrf_headers(client),
    )

    assert response.status_code == 422
    body = response.json()["error"]
    assert body["code"] == "ROUTE_NOT_POSSIBLE"
    assert "try again" not in body["message"].lower()


async def preview(client: AsyncClient, s: dict[str, Any], refs: list[str]) -> Any:
    return await client.post(
        f"/api/v1/workspaces/{s['ws']}/routing/preview",
        json={
            "warehouse_id": s["depot"],
            "delivery_ids": [s["ids"][r] for r in refs],
            "return_to_depot": True,
        },
        headers=csrf_headers(client),
    )


async def _directions_requests(db: AsyncSession) -> int:
    rows = (
        await db.scalars(select(ApiUsageDaily).where(ApiUsageDaily.endpoint == "directions"))
    ).all()
    return sum(r.requests for r in rows)


async def test_route_cache_hit_skips_provider_and_budget(
    app: FastAPI, client: AsyncClient, setup: dict[str, Any], db_session: AsyncSession
) -> None:
    fake = FakeRoadRouter()
    app.state.router = fake

    first = await preview(client, setup, ["MS-1", "MS-2"])
    second = await preview(client, setup, ["MS-1", "MS-2"])

    assert first.status_code == second.status_code == 200
    assert second.json()["geometry"] == first.json()["geometry"]
    assert second.json()["estimated"] is False
    assert fake.route_calls == [4]
    assert await _directions_requests(db_session) == 1


async def test_route_cache_misses_on_different_order(
    app: FastAPI, client: AsyncClient, setup: dict[str, Any]
) -> None:
    fake = FakeRoadRouter()
    app.state.router = fake

    await preview(client, setup, ["MS-1", "MS-2", "MS-3"])
    await preview(client, setup, ["MS-1", "MS-3", "MS-2"])

    assert fake.route_calls == [5, 5]


async def test_route_cache_expired_refetches(
    app: FastAPI, client: AsyncClient, setup: dict[str, Any], db_session: AsyncSession
) -> None:
    fake = FakeRoadRouter()
    app.state.router = fake
    await preview(client, setup, ["MS-1"])
    await db_session.execute(
        update(RoutingRouteCache).values(expires_at=datetime(2000, 1, 1, tzinfo=UTC))
    )
    await db_session.commit()

    await preview(client, setup, ["MS-1"])

    assert fake.route_calls == [3, 3]
    row = await db_session.scalar(select(RoutingRouteCache))
    assert row is not None and row.expires_at > datetime.now(UTC)


async def test_estimate_router_never_cached(
    client: AsyncClient, setup: dict[str, Any], db_session: AsyncSession
) -> None:
    await preview(client, setup, ["MS-1", "MS-2"])

    assert await db_session.scalar(select(func.count()).select_from(RoutingRouteCache)) == 0
