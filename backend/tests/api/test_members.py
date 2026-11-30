import re
from collections.abc import AsyncIterator
from typing import Any

import pytest
from fastapi import FastAPI
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import ActivityLog
from tests.conftest import create_workspace, csrf_headers, make_client, register


def _last_invite_token(app: FastAPI) -> str:
    body = app.state.mail_provider.outbox[-1].body
    match = re.search(r"/invitations/([A-Za-z0-9_-]+)", body)
    assert match, body
    return match.group(1)


async def invite(owner: AsyncClient, ws_id: str, email: str, role: str) -> Any:
    return await owner.post(
        f"/api/v1/workspaces/{ws_id}/invitations",
        json={"email": email, "role": role},
        headers=csrf_headers(owner),
    )


async def accept(client: AsyncClient, token: str) -> Any:
    return await client.post(f"/api/v1/invitations/{token}/accept", headers=csrf_headers(client))


async def join(
    app: FastAPI, owner: AsyncClient, member: AsyncClient, ws_id: str, email: str, role: str
) -> None:
    await register(member, email=email)
    response = await invite(owner, ws_id, email, role)
    assert response.status_code == 201, response.text
    accepted = await accept(member, _last_invite_token(app))
    assert accepted.status_code == 200, accepted.text


@pytest.fixture
async def team(app: FastAPI, client: AsyncClient) -> AsyncIterator[dict[str, Any]]:
    """Owner (client) + admin + dispatcher + viewer, each with their own browser."""
    await register(client, email="owner@example.com")
    ws = await create_workspace(client)
    async with (
        make_client(app) as admin,
        make_client(app) as dispatcher,
        make_client(app) as viewer,
    ):
        await join(app, client, admin, ws["id"], "admin@example.com", "admin")
        await join(app, client, dispatcher, ws["id"], "dispatch@example.com", "dispatcher")
        await join(app, client, viewer, ws["id"], "viewer@example.com", "viewer")
        me = {
            name: (await c.get("/api/v1/auth/me")).json()["user"]["id"]
            for name, c in (("owner", client), ("admin", admin), ("dispatcher", dispatcher))
        }
        yield {
            "ws": ws["id"],
            "owner": client,
            "admin": admin,
            "dispatcher": dispatcher,
            "viewer": viewer,
            "ids": me,
        }


async def test_invited_user_joins_with_role(team: dict[str, Any]) -> None:
    response = await team["owner"].get(f"/api/v1/workspaces/{team['ws']}/members")

    roles = {m["email"]: m["role"] for m in response.json()}
    assert roles == {
        "owner@example.com": "owner",
        "admin@example.com": "admin",
        "dispatch@example.com": "dispatcher",
        "viewer@example.com": "viewer",
    }


async def test_accept_requires_matching_email(
    app: FastAPI, client: AsyncClient, other_client: AsyncClient
) -> None:
    await register(client, email="owner@example.com")
    ws = await create_workspace(client)
    await invite(client, ws["id"], "invitee@example.com", "dispatcher")
    await register(other_client, email="someone-else@example.com")

    response = await accept(other_client, _last_invite_token(app))

    assert response.status_code == 403
    assert response.json()["error"]["code"] == "INVITATION_EMAIL_MISMATCH"


async def test_invitation_cannot_be_reused(
    app: FastAPI, client: AsyncClient, other_client: AsyncClient
) -> None:
    await register(client, email="owner@example.com")
    ws = await create_workspace(client)
    await join(app, client, other_client, ws["id"], "invitee@example.com", "viewer")
    token = _last_invite_token(app)

    again = await accept(other_client, token)

    assert again.status_code == 400
    assert again.json()["error"]["code"] == "INVITATION_INVALID"


async def test_revoked_invitation_cannot_be_accepted(
    app: FastAPI, client: AsyncClient, other_client: AsyncClient
) -> None:
    await register(client, email="owner@example.com")
    ws = await create_workspace(client)
    created = (await invite(client, ws["id"], "invitee@example.com", "viewer")).json()
    token = _last_invite_token(app)
    await client.delete(
        f"/api/v1/workspaces/{ws['id']}/invitations/{created['id']}", headers=csrf_headers(client)
    )
    await register(other_client, email="invitee@example.com")

    response = await accept(other_client, token)

    assert response.status_code == 400


async def test_duplicate_invitations_and_existing_members_conflict(team: dict[str, Any]) -> None:
    owner, ws = team["owner"], team["ws"]
    await invite(owner, ws, "new@example.com", "viewer")

    pending = await invite(owner, ws, "NEW@example.com", "viewer")
    member = await invite(owner, ws, "viewer@example.com", "viewer")

    assert pending.json()["error"]["code"] == "INVITATION_PENDING"
    assert member.json()["error"]["code"] == "ALREADY_MEMBER"


async def test_pending_invitations_listed(team: dict[str, Any]) -> None:
    await invite(team["owner"], team["ws"], "new@example.com", "driver")

    response = await team["owner"].get(f"/api/v1/workspaces/{team['ws']}/invitations")

    assert [(i["email"], i["role"]) for i in response.json()] == [("new@example.com", "driver")]


async def test_viewer_cannot_invite(team: dict[str, Any]) -> None:
    response = await invite(team["viewer"], team["ws"], "x@example.com", "viewer")

    assert response.status_code == 403


async def test_admin_cannot_grant_admin(team: dict[str, Any]) -> None:
    by_invite = await invite(team["admin"], team["ws"], "x@example.com", "admin")
    by_patch = await team["admin"].patch(
        f"/api/v1/workspaces/{team['ws']}/members/{team['ids']['dispatcher']}",
        json={"role": "admin"},
        headers=csrf_headers(team["admin"]),
    )

    assert by_invite.json()["error"]["code"] == "ROLE_NOT_ASSIGNABLE"
    assert by_patch.status_code == 403
    assert by_patch.json()["error"]["code"] == "ROLE_NOT_ASSIGNABLE"


async def test_owner_role_is_immutable(team: dict[str, Any]) -> None:
    owner_id = team["ids"]["owner"]
    url = f"/api/v1/workspaces/{team['ws']}/members/{owner_id}"

    self_demote = await team["owner"].patch(
        url, json={"role": "admin"}, headers=csrf_headers(team["owner"])
    )
    admin_demote = await team["admin"].patch(
        url, json={"role": "viewer"}, headers=csrf_headers(team["admin"])
    )
    owner_leaves = await team["owner"].delete(url, headers=csrf_headers(team["owner"]))

    for response in (self_demote, admin_demote, owner_leaves):
        assert response.status_code == 409
        assert response.json()["error"]["code"] == "OWNER_IMMUTABLE"


async def test_admin_cannot_change_own_role(team: dict[str, Any]) -> None:
    response = await team["admin"].patch(
        f"/api/v1/workspaces/{team['ws']}/members/{team['ids']['admin']}",
        json={"role": "dispatcher"},
        headers=csrf_headers(team["admin"]),
    )

    assert response.status_code == 409
    assert response.json()["error"]["code"] == "CANNOT_MODIFY_SELF"


async def test_owner_changes_role_and_it_is_logged(
    team: dict[str, Any], db_session: AsyncSession
) -> None:
    response = await team["owner"].patch(
        f"/api/v1/workspaces/{team['ws']}/members/{team['ids']['dispatcher']}",
        json={"role": "viewer"},
        headers=csrf_headers(team["owner"]),
    )

    assert response.status_code == 200
    assert response.json()["role"] == "viewer"
    actions = (await db_session.scalars(select(ActivityLog.action))).all()
    assert "member.role_changed" in actions


async def test_member_can_leave_and_loses_access(team: dict[str, Any]) -> None:
    dispatcher = team["dispatcher"]
    url = f"/api/v1/workspaces/{team['ws']}/members/{team['ids']['dispatcher']}"

    left = await dispatcher.delete(url, headers=csrf_headers(dispatcher))
    after = await dispatcher.get(f"/api/v1/workspaces/{team['ws']}")

    assert left.status_code == 204
    assert after.status_code == 404


async def test_admin_removes_dispatcher(team: dict[str, Any]) -> None:
    url = f"/api/v1/workspaces/{team['ws']}/members/{team['ids']['dispatcher']}"

    response = await team["admin"].delete(url, headers=csrf_headers(team["admin"]))

    assert response.status_code == 204


async def test_non_member_cannot_reach_members_or_invitations(
    team: dict[str, Any], other_client: AsyncClient
) -> None:
    await register(other_client, email="intruder@example.com")
    ws = team["ws"]
    target = team["ids"]["dispatcher"]
    headers = csrf_headers(other_client)

    responses = [
        await other_client.get(f"/api/v1/workspaces/{ws}/members"),
        await other_client.patch(
            f"/api/v1/workspaces/{ws}/members/{target}", json={"role": "viewer"}, headers=headers
        ),
        await other_client.delete(f"/api/v1/workspaces/{ws}/members/{target}", headers=headers),
        await invite(other_client, ws, "x@example.com", "viewer"),
        await other_client.get(f"/api/v1/workspaces/{ws}/invitations"),
    ]

    assert [r.status_code for r in responses] == [404] * 5
