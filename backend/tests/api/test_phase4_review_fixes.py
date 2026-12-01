"""Regression tests for findings from the Phase 4 final review."""

from datetime import UTC, datetime
from typing import Any

import pytest
from fastapi import FastAPI
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppError
from app.db.base import new_id
from app.models import ApiUsageDaily, Delivery
from tests.conftest import create_workspace, csrf_headers, make_client, register

HEADER = (
    "reference,customer_name,address,latitude,longitude,contact_phone,weight_kg,volume_m3,"
    "priority,window_start,window_end,service_minutes,notes"
)


@pytest.fixture
async def ws(client: AsyncClient) -> str:
    await register(client, email="owner@example.com")
    return str((await create_workspace(client))["id"])


def url(ws: str, path: str) -> str:
    return f"/api/v1/workspaces/{ws}/{path}"


async def make_delivery(client: AsyncClient, ws: str, **extra: Any) -> dict[str, Any]:
    body = {"reference": "R-1", "customer_name": "C", "address": "Somewhere, Pasig", **extra}
    response = await client.post(url(ws, "deliveries"), json=body, headers=csrf_headers(client))
    assert response.status_code == 201, response.text
    result: dict[str, Any] = response.json()
    return result


# --- #1 (critical): saving other fields must not wipe a verified location ----------


async def test_editing_notes_keeps_a_pinned_location(client: AsyncClient, ws: str) -> None:
    d = await make_delivery(client, ws, lat=14.6, lng=121.05)

    response = await client.patch(
        url(ws, f"deliveries/{d['id']}"),
        json={"address": d["address"], "notes": "Use gate B"},
        headers=csrf_headers(client),
    )

    body = response.json()
    assert body["location_status"] == "verified"
    assert (body["lat"], body["lng"]) == (14.6, 121.05)


# --- #2: explicit null for a required field is a 422, not a 500 ---------------------


@pytest.mark.parametrize(
    ("create_path", "create_body", "field"),
    [
        ("drivers", {"name": "Ramon"}, "name"),
        (
            "vehicles",
            {"name": "V", "code": "V-1", "type": "van", "capacity_kg": "1", "km_per_liter": "1"},
            "code",
        ),
        ("warehouses", {"name": "Hub", "address": "Pasig"}, "address"),
    ],
)
async def test_null_for_required_fleet_field_is_rejected(
    client: AsyncClient, ws: str, create_path: str, create_body: dict[str, Any], field: str
) -> None:
    created = (
        await client.post(url(ws, create_path), json=create_body, headers=csrf_headers(client))
    ).json()

    response = await client.patch(
        url(ws, f"{create_path}/{created['id']}"), json={field: None}, headers=csrf_headers(client)
    )

    assert response.status_code == 422


async def test_null_for_required_delivery_field_is_rejected(client: AsyncClient, ws: str) -> None:
    d = await make_delivery(client, ws)

    response = await client.patch(
        url(ws, f"deliveries/{d['id']}"), json={"customer_name": None}, headers=csrf_headers(client)
    )

    assert response.status_code == 422


# --- #3: one workspace can't spend every workspace's lookups -------------------------


async def test_workspace_budget_is_separate_from_other_workspaces(
    app: FastAPI, client: AsyncClient, ws: str, db_session: AsyncSession
) -> None:
    settings = app.state.settings
    db_session.add(
        ApiUsageDaily(
            id=new_id(),
            workspace_id=ws,
            provider="fixture",
            endpoint="search",
            day=datetime.now(UTC).date(),
            requests=settings.geocode_workspace_daily_budget,
        )
    )
    await db_session.flush()

    mine = await client.post(
        url(ws, "geocode"), json={"query": "SM Megamall"}, headers=csrf_headers(client)
    )
    async with make_client(app) as other:
        await register(other, email="other@example.com")
        other_ws = str((await create_workspace(other, "Other"))["id"])
        theirs = await other.post(
            url(other_ws, "geocode"), json={"query": "SM Megamall"}, headers=csrf_headers(other)
        )

    assert mine.status_code == 503
    assert mine.json()["error"]["code"] == "GEOCODING_BUDGET_EXHAUSTED"
    assert theirs.status_code == 200


# --- #4: cancelled or already-located deliveries are not geocoded --------------------


async def test_cannot_locate_a_cancelled_delivery(client: AsyncClient, ws: str) -> None:
    d = await make_delivery(client, ws, address="SM Megamall, Mandaluyong")
    await client.post(
        url(ws, f"deliveries/{d['id']}/cancel"), json={}, headers=csrf_headers(client)
    )

    response = await client.post(
        url(ws, f"deliveries/{d['id']}/locate"), headers=csrf_headers(client)
    )

    assert response.status_code == 409


async def test_locating_a_verified_delivery_leaves_it_alone(client: AsyncClient, ws: str) -> None:
    d = await make_delivery(client, ws, address="Quezon City", lat=14.1, lng=121.1)

    response = await client.post(
        url(ws, f"deliveries/{d['id']}/locate"), headers=csrf_headers(client)
    )

    assert response.status_code == 409
    assert response.json()["error"]["code"] == "DELIVERY_ALREADY_LOCATED"


# --- #6: CSV robustness ----------------------------------------------------------------


async def upload(client: AsyncClient, ws: str, path: str, data: bytes) -> Any:
    return await client.post(
        url(ws, f"deliveries/{path}"),
        files={"file": ("d.csv", data, "text/csv")},
        headers=csrf_headers(client),
    )


async def test_oversized_field_is_a_clear_error(client: AsyncClient, ws: str) -> None:
    content = f'{HEADER}\nR-1,C,"{"x" * 140_000}",,,,1,,normal,,,,\n'.encode()

    response = await upload(client, ws, "import/preview", content)

    assert response.status_code == 422
    assert response.json()["error"]["code"] == "CSV_INVALID"


async def test_nul_byte_is_a_row_error_not_a_crash(client: AsyncClient, ws: str) -> None:
    content = f"{HEADER}\nR-1,C\x00D,Pasig,,,,1,,normal,,,,\nR-2,Good,Pasig,,,,1,,normal,,,,\n"

    result = (await upload(client, ws, "import", content.encode())).json()

    assert (result["created"], result["skipped"]) == (1, 1)
    assert "customer_name" in result["rows"][0]["errors"]


async def test_extra_columns_are_reported(client: AsyncClient, ws: str) -> None:
    content = f"{HEADER}\nR-1,C,Unquoted, address with comma,,,,1,,normal,,,,\n"

    preview = (await upload(client, ws, "import/preview", content.encode())).json()

    assert "row" in " ".join(preview["rows"][0]["errors"].values()).lower()
    assert preview["invalid"] == 1


async def test_reference_taken_between_preview_and_import_is_a_conflict(
    client: AsyncClient, ws: str, db_session: AsyncSession
) -> None:
    from app.services import csv_import
    from app.services.context import WorkspaceContext

    ctx_ws = await create_conflict_context(db_session, ws)
    content = f"{HEADER}\nR-RACE,C,Pasig,,,,1,,normal,,,,\n".encode()
    results = await csv_import.validate(db_session, ctx_ws, content)
    db_session.add(
        Delivery(id=new_id(), workspace_id=ws, reference="R-RACE", customer_name="X", address="Y")
    )
    await db_session.flush()

    with pytest.raises(AppError) as exc:
        await csv_import.import_rows(db_session, ctx_ws, results)

    assert exc.value.status_code == 409
    assert isinstance(ctx_ws, WorkspaceContext)


async def create_conflict_context(db: AsyncSession, ws: str) -> Any:
    from sqlalchemy import select

    from app.models import User, Workspace, WorkspaceMember
    from app.services.context import WorkspaceContext

    workspace = await db.get(Workspace, ws)
    member = await db.scalar(select(WorkspaceMember).where(WorkspaceMember.workspace_id == ws))
    assert workspace is not None and member is not None
    user = await db.get(User, member.user_id)
    assert user is not None
    return WorkspaceContext(workspace=workspace, membership=member, user=user)


# --- re-graded minors ----------------------------------------------------------------


async def test_search_does_not_reveal_other_workspaces_lookups(
    client: AsyncClient, ws: str
) -> None:
    response = await client.post(
        url(ws, "geocode"), json={"query": "SM Megamall"}, headers=csrf_headers(client)
    )

    assert "cached" not in response.json()


async def test_street_only_match_needs_review(client: AsyncClient, ws: str) -> None:
    d = await make_delivery(client, ws, address="123 EDSA, Caloocan")

    body = (
        await client.post(url(ws, f"deliveries/{d['id']}/locate"), headers=csrf_headers(client))
    ).json()

    assert body["delivery"]["location_status"] == "needs_review"
    assert body["delivery"]["lat"] is None
