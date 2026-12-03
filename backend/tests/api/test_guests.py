"""Demo guests: normal owners of their sandbox, but no account-level actions."""

from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from httpx import AsyncClient
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.cookies import ACCESS_COOKIE, CSRF_COOKIE, REFRESH_COOKIE
from app.db.base import new_id
from app.models import PasswordResetToken, User, Workspace
from app.schemas.workspace import WorkspaceCreate
from app.services.auth import UNUSABLE_PASSWORD, guest_email, issue_session
from app.services.workspaces import create_workspace as create_ws
from tests.conftest import create_workspace, csrf_headers, register


async def make_guest(db: AsyncSession, client: AsyncClient, settings: Settings) -> dict[str, Any]:
    uid = new_id()
    guest = User(
        id=uid,
        email=guest_email(uid),
        password_hash=UNUSABLE_PASSWORD,
        full_name="Demo visitor",
        is_guest=True,
    )
    db.add(guest)
    await db.flush()
    ws = await create_ws(db, guest, WorkspaceCreate(name="MetroSwift Logistics (Demo)"))
    ws.demo_expires_at = datetime.now(UTC) + timedelta(days=7)
    tokens = await issue_session(db, guest, settings)
    await db.commit()
    client.cookies.set(ACCESS_COOKIE, tokens.access_token)
    client.cookies.set(REFRESH_COOKIE, tokens.refresh_token)
    client.cookies.set(CSRF_COOKIE, tokens.csrf_token)
    return {"user": guest, "ws": str(ws.id)}


def assert_guest_refused(response: Any) -> None:
    assert response.status_code == 403, response.text
    assert response.json()["error"]["code"] == "GUEST_NOT_ALLOWED"
    assert response.json()["error"]["message"] == "Not available in the demo."


async def test_guest_cannot_create_workspace(
    client: AsyncClient, db_session: AsyncSession, settings: Settings
) -> None:
    await make_guest(db_session, client, settings)

    response = await client.post(
        "/api/v1/workspaces", json={"name": "Escape"}, headers=csrf_headers(client)
    )

    assert_guest_refused(response)


async def test_guest_cannot_rename_or_delete_workspace(
    client: AsyncClient, db_session: AsyncSession, settings: Settings
) -> None:
    g = await make_guest(db_session, client, settings)
    h = csrf_headers(client)

    assert_guest_refused(
        await client.patch(f"/api/v1/workspaces/{g['ws']}", json={"name": "Mine"}, headers=h)
    )
    assert_guest_refused(await client.delete(f"/api/v1/workspaces/{g['ws']}", headers=h))


async def test_guest_cannot_invite_or_change_members(
    client: AsyncClient, db_session: AsyncSession, settings: Settings
) -> None:
    g = await make_guest(db_session, client, settings)
    h = csrf_headers(client)
    ws = g["ws"]
    other = new_id()

    assert_guest_refused(
        await client.post(
            f"/api/v1/workspaces/{ws}/invitations",
            json={"email": "someone@example.com", "role": "dispatcher"},
            headers=h,
        )
    )
    assert_guest_refused(
        await client.patch(
            f"/api/v1/workspaces/{ws}/members/{other}", json={"role": "viewer"}, headers=h
        )
    )
    assert_guest_refused(await client.delete(f"/api/v1/workspaces/{ws}/members/{other}", headers=h))


async def test_guest_cannot_accept_invitations(
    client: AsyncClient, db_session: AsyncSession, settings: Settings
) -> None:
    await make_guest(db_session, client, settings)

    response = await client.post(
        "/api/v1/invitations/some-token/accept", headers=csrf_headers(client)
    )

    assert_guest_refused(response)


async def test_guest_cannot_login_with_password(
    client: AsyncClient, other_client: AsyncClient, db_session: AsyncSession, settings: Settings
) -> None:
    g = await make_guest(db_session, client, settings)

    response = await other_client.post(
        "/api/v1/auth/login",
        json={"email": g["user"].email, "password": UNUSABLE_PASSWORD},
        headers=csrf_headers(other_client),
    )

    # The reserved .invalid domain doesn't even pass email validation (422); the service
    # also refuses guests outright, so neither path can start a session.
    assert response.status_code in (401, 422)
    assert "access_token" not in other_client.cookies


async def test_guest_forgot_password_is_silent(
    client: AsyncClient, other_client: AsyncClient, db_session: AsyncSession, settings: Settings
) -> None:
    g = await make_guest(db_session, client, settings)

    response = await other_client.post(
        "/api/v1/auth/forgot-password",
        json={"email": g["user"].email},
        headers=csrf_headers(other_client),
    )

    assert response.status_code in (204, 422)
    assert await db_session.scalar(select(func.count()).select_from(PasswordResetToken)) == 0


async def test_guest_keeps_owner_powers_in_sandbox(
    client: AsyncClient, db_session: AsyncSession, settings: Settings
) -> None:
    g = await make_guest(db_session, client, settings)
    h = csrf_headers(client)

    vehicle = await client.post(
        f"/api/v1/workspaces/{g['ws']}/vehicles",
        json={
            "name": "Van",
            "code": "V1",
            "type": "van",
            "capacity_kg": "500",
            "km_per_liter": "9",
        },
        headers=h,
    )
    costs = await client.patch(
        f"/api/v1/workspaces/{g['ws']}/settings", json={"solver_time_limit_s": 5}, headers=h
    )

    assert vehicle.status_code == 201, vehicle.text
    assert costs.status_code == 200, costs.text


async def test_me_reports_is_guest(
    client: AsyncClient, db_session: AsyncSession, settings: Settings
) -> None:
    g = await make_guest(db_session, client, settings)

    me = (await client.get("/api/v1/auth/me")).json()
    ws = (await client.get(f"/api/v1/workspaces/{g['ws']}")).json()

    assert me["user"]["is_guest"] is True
    assert me["memberships"][0]["demo_expires_at"] is not None
    assert ws["demo_expires_at"] is not None


async def test_real_user_is_not_guest(client: AsyncClient) -> None:
    await register(client)
    ws = await create_workspace(client)

    me = (await client.get("/api/v1/auth/me")).json()

    assert me["user"]["is_guest"] is False
    assert ws["demo_expires_at"] is None


@pytest.mark.parametrize("path", ["", "/vehicles"])
async def test_template_not_reachable(
    client: AsyncClient, db_session: AsyncSession, path: str
) -> None:
    await register(client)
    ws = await create_workspace(client)
    template = await db_session.get(Workspace, ws["id"])
    assert template is not None
    template.demo_template_version = 1
    await db_session.commit()

    response = await client.get(f"/api/v1/workspaces/{ws['id']}{path}")
    me = (await client.get("/api/v1/auth/me")).json()

    assert response.status_code == 404
    assert me["memberships"] == []


async def test_login_service_refuses_guest_even_with_valid_looking_email(
    db_session: AsyncSession, settings: Settings
) -> None:
    from app.core.errors import AppError
    from app.schemas.auth import LoginIn
    from app.services import auth

    guest = User(
        id=new_id(),
        email="guest@example.com",
        password_hash=UNUSABLE_PASSWORD,
        full_name="Demo visitor",
        is_guest=True,
    )
    db_session.add(guest)
    await db_session.commit()

    with pytest.raises(AppError) as refused:
        await auth.login(
            db_session, LoginIn(email="guest@example.com", password="!guest-123456"), settings, None
        )
    assert refused.value.code == "INVALID_CREDENTIALS"
