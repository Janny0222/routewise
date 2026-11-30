"""Regression tests for findings from the Phase 2 final review."""

import re
import threading
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from fastapi import FastAPI
from httpx import AsyncClient
from pydantic import SecretStr
from sqlalchemy import update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import security
from app.core.config import Settings
from app.main import create_app
from app.models import RefreshToken, WorkspaceInvitation
from tests.conftest import create_workspace, csrf_headers, make_client, register

# --- #1: client IP must not come from a client-supplied X-Forwarded-For -------------


async def test_spoofed_forwarded_for_does_not_bypass_login_limit(client: AsyncClient) -> None:
    payload = {"email": "jan@example.com", "password": "wrong-password-x"}
    statuses = [
        (
            await client.post(
                "/api/v1/auth/login", json=payload, headers={"X-Forwarded-For": f"6.6.6.{i}"}
            )
        ).status_code
        for i in range(11)
    ]

    assert statuses[-1] == 429


@pytest.fixture
def proxied_app(settings: Settings, app: FastAPI) -> FastAPI:
    proxied = create_app(
        settings.model_copy(update={"trust_proxy": True, "proxy_secret": SecretStr("s" * 32)})
    )
    proxied.dependency_overrides = app.dependency_overrides
    return proxied


async def test_proxy_client_ip_header_used_only_with_shared_secret(proxied_app: FastAPI) -> None:
    payload = {"email": "jan@example.com", "password": "wrong-password-x"}
    async with make_client(proxied_app) as c:
        # Without the proxy secret, a forged client-IP header is ignored → one bucket.
        forged = [
            (
                await c.post(
                    "/api/v1/auth/login",
                    json=payload,
                    headers={"X-RouteWise-Client-IP": f"9.9.9.{i}"},
                )
            ).status_code
            for i in range(11)
        ]
        # With the secret, each real client IP gets its own bucket.
        trusted = (
            await c.post(
                "/api/v1/auth/login",
                json=payload,
                headers={"X-RouteWise-Client-IP": "1.2.3.4", "X-Proxy-Secret": "s" * 32},
            )
        ).status_code

    assert forged[-1] == 429
    assert trusted == 401


# --- #2: CSRF must read cookies exactly like authentication does --------------------


async def test_malformed_foreign_cookie_does_not_break_csrf(client: AsyncClient) -> None:
    await register(client)
    access = client.cookies.get("access_token")
    csrf = client.cookies.get("csrf_token")
    client.cookies.clear()

    response = await client.post(
        "/api/v1/workspaces",
        json={"name": "Acme"},
        headers={
            "Cookie": f'access_token={access}; bad"x=1; csrf_token={csrf}',
            "X-CSRF-Token": csrf or "",
        },
    )

    assert response.status_code == 201


async def test_malformed_cookie_before_session_cannot_skip_csrf(client: AsyncClient) -> None:
    await register(client)
    access = client.cookies.get("access_token")
    client.cookies.clear()

    response = await client.post(
        "/api/v1/workspaces",
        json={"name": "Acme"},
        headers={"Cookie": f"a b=1; access_token={access}"},
    )

    assert response.status_code == 403
    assert response.json()["error"]["code"] == "CSRF_FAILED"


# --- #3: an expired invitation must not block re-inviting ---------------------------


async def test_can_reinvite_after_invitation_expires(
    client: AsyncClient, db_session: AsyncSession
) -> None:
    await register(client, email="owner@example.com")
    ws = await create_workspace(client)
    url = f"/api/v1/workspaces/{ws['id']}/invitations"
    body = {"email": "late@example.com", "role": "viewer"}
    await client.post(url, json=body, headers=csrf_headers(client))
    await db_session.execute(
        update(WorkspaceInvitation).values(expires_at=datetime.now(UTC) - timedelta(days=1))
    )

    again = await client.post(url, json=body, headers=csrf_headers(client))

    assert again.status_code == 201


# --- #4: two tabs refreshing at once must not log the user out ----------------------


async def test_concurrent_refresh_within_grace_keeps_session(client: AsyncClient) -> None:
    await register(client)
    shared = client.cookies.get("refresh_token")
    tab_a = await client.post("/api/v1/auth/refresh", headers=csrf_headers(client))
    client.cookies.clear()

    tab_b = await client.post(
        "/api/v1/auth/refresh",
        headers={"Cookie": f"refresh_token={shared}; csrf_token=t", "X-CSRF-Token": "t"},
    )
    winner = tab_b.headers.get_list("set-cookie")
    new_refresh = next(h for h in winner if h.startswith("refresh_token=")).split(";")[0]
    still_valid = await client.post(
        "/api/v1/auth/refresh",
        headers={"Cookie": f"{new_refresh}; csrf_token=t", "X-CSRF-Token": "t"},
    )

    assert tab_a.status_code == 200
    assert tab_b.status_code == 200
    assert still_valid.status_code == 200


async def test_replay_after_grace_is_treated_as_theft(
    client: AsyncClient, db_session: AsyncSession
) -> None:
    await register(client)
    stolen = client.cookies.get("refresh_token")
    await client.post("/api/v1/auth/refresh", headers=csrf_headers(client))
    await db_session.execute(
        update(RefreshToken)
        .where(RefreshToken.revoked_at.is_not(None))
        .values(revoked_at=datetime.now(UTC) - timedelta(minutes=5))
    )
    client.cookies.clear()

    replay = await client.post(
        "/api/v1/auth/refresh",
        headers={"Cookie": f"refresh_token={stolen}; csrf_token=t", "X-CSRF-Token": "t"},
    )

    assert replay.json()["error"]["code"] == "REFRESH_REUSED"


# --- #5: invitations must be deliverable without an email service -------------------


async def test_invitation_response_includes_accept_link(client: AsyncClient) -> None:
    await register(client, email="owner@example.com")
    ws = await create_workspace(client)

    response = await client.post(
        f"/api/v1/workspaces/{ws['id']}/invitations",
        json={"email": "new@example.com", "role": "viewer"},
        headers=csrf_headers(client),
    )

    link = response.json()["accept_url"]
    assert re.fullmatch(r"http://localhost:5173/invitations/[A-Za-z0-9_-]{40,}", link)


# --- #6: Argon2 must not run on the event loop thread -------------------------------


async def test_password_hashing_runs_off_the_event_loop(monkeypatch: Any) -> None:
    loop_thread = threading.get_ident()
    seen: list[int] = []
    real_hash = security._password_hash.hash

    def spy(password: str) -> str:
        seen.append(threading.get_ident())
        return real_hash(password)

    monkeypatch.setattr(security._password_hash, "hash", spy)

    await security.hash_password_async("correct horse battery")

    assert seen and seen[0] != loop_thread
