"""A member of one workspace must not be able to see or touch another workspace.

Non-members get 404 (not 403) so they can't even confirm a workspace exists.
"""

from uuid import uuid4

import pytest
from httpx import AsyncClient

from tests.conftest import create_workspace, csrf_headers, register


@pytest.fixture
async def foreign_ws_id(client: AsyncClient, other_client: AsyncClient) -> str:
    await register(client, email="owner-a@example.com")
    ws = await create_workspace(client, "Workspace A")
    await register(other_client, email="intruder@example.com")
    await create_workspace(other_client, "Workspace B")
    return str(ws["id"])


@pytest.mark.parametrize(
    ("method", "path", "body"),
    [
        ("GET", "", None),
        ("PATCH", "", {"name": "pwned"}),
        ("DELETE", "", None),
        ("GET", "/settings", None),
        ("PATCH", "/settings", {"fuel_price_per_l": "1.00"}),
    ],
)
async def test_non_member_gets_404(
    other_client: AsyncClient,
    foreign_ws_id: str,
    method: str,
    path: str,
    body: dict[str, str] | None,
) -> None:
    response = await other_client.request(
        method,
        f"/api/v1/workspaces/{foreign_ws_id}{path}",
        json=body,
        headers=csrf_headers(other_client),
    )

    assert response.status_code == 404
    assert response.json()["error"]["code"] == "NOT_FOUND"


async def test_foreign_workspace_unchanged_after_attempts(
    client: AsyncClient, other_client: AsyncClient, foreign_ws_id: str
) -> None:
    await other_client.patch(
        f"/api/v1/workspaces/{foreign_ws_id}",
        json={"name": "pwned"},
        headers=csrf_headers(other_client),
    )

    response = await client.get(f"/api/v1/workspaces/{foreign_ws_id}")

    assert response.json()["name"] == "Workspace A"


async def test_random_workspace_id_is_404(client: AsyncClient) -> None:
    await register(client)

    response = await client.get(f"/api/v1/workspaces/{uuid4()}")

    assert response.status_code == 404
