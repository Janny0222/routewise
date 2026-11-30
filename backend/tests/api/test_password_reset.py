import re
from datetime import UTC, datetime, timedelta

from fastapi import FastAPI
from httpx import AsyncClient
from sqlalchemy import update
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import PasswordResetToken
from app.services.mail import MemoryMailProvider
from tests.conftest import DEFAULT_PASSWORD, csrf_headers, register

NEW_PASSWORD = "a-brand-new-password"


def _outbox(app: FastAPI) -> MemoryMailProvider:
    provider = app.state.mail_provider
    assert isinstance(provider, MemoryMailProvider)
    return provider


def _token_from_last_mail(app: FastAPI) -> str:
    body = _outbox(app).outbox[-1].body
    match = re.search(r"reset-password\?token=([A-Za-z0-9_-]+)", body)
    assert match, body
    return match.group(1)


async def _forgot(client: AsyncClient, email: str) -> int:
    response = await client.post("/api/v1/auth/forgot-password", json={"email": email})
    return response.status_code


async def test_unknown_email_is_accepted_without_sending(app: FastAPI, client: AsyncClient) -> None:
    status = await _forgot(client, "ghost@example.com")

    assert status == 202
    assert _outbox(app).outbox == []


async def test_known_email_receives_reset_link(
    app: FastAPI, client: AsyncClient, other_client: AsyncClient
) -> None:
    await register(client)

    status = await _forgot(other_client, "JAN@example.com")

    assert status == 202
    mail = _outbox(app).outbox[-1]
    assert mail.to == "jan@example.com"
    assert "http://localhost:5173/reset-password?token=" in mail.body


async def test_reset_changes_password(
    app: FastAPI, client: AsyncClient, other_client: AsyncClient
) -> None:
    await register(client)
    await _forgot(other_client, "jan@example.com")
    token = _token_from_last_mail(app)

    reset = await other_client.post(
        "/api/v1/auth/reset-password", json={"token": token, "password": NEW_PASSWORD}
    )
    old_login = await other_client.post(
        "/api/v1/auth/login", json={"email": "jan@example.com", "password": DEFAULT_PASSWORD}
    )
    new_login = await other_client.post(
        "/api/v1/auth/login",
        json={"email": "jan@example.com", "password": NEW_PASSWORD},
        headers=csrf_headers(other_client),
    )

    assert reset.status_code == 204
    assert old_login.status_code == 401
    assert new_login.status_code == 200


async def test_reset_token_is_single_use(
    app: FastAPI, client: AsyncClient, other_client: AsyncClient
) -> None:
    await register(client)
    await _forgot(other_client, "jan@example.com")
    token = _token_from_last_mail(app)
    payload = {"token": token, "password": NEW_PASSWORD}

    await other_client.post("/api/v1/auth/reset-password", json=payload)
    again = await other_client.post("/api/v1/auth/reset-password", json=payload)

    assert again.status_code == 400
    assert again.json()["error"]["code"] == "RESET_TOKEN_INVALID"


async def test_expired_reset_token_rejected(
    app: FastAPI, client: AsyncClient, other_client: AsyncClient, db_session: AsyncSession
) -> None:
    await register(client)
    await _forgot(other_client, "jan@example.com")
    token = _token_from_last_mail(app)
    await db_session.execute(
        update(PasswordResetToken).values(expires_at=datetime.now(UTC) - timedelta(minutes=1))
    )

    response = await other_client.post(
        "/api/v1/auth/reset-password", json={"token": token, "password": NEW_PASSWORD}
    )

    assert response.status_code == 400


async def test_new_request_invalidates_previous_link(
    app: FastAPI, client: AsyncClient, other_client: AsyncClient
) -> None:
    await register(client)
    await _forgot(other_client, "jan@example.com")
    first = _token_from_last_mail(app)
    await _forgot(other_client, "jan@example.com")

    response = await other_client.post(
        "/api/v1/auth/reset-password", json={"token": first, "password": NEW_PASSWORD}
    )

    assert response.status_code == 400


async def test_reset_ends_existing_sessions(
    app: FastAPI, client: AsyncClient, other_client: AsyncClient
) -> None:
    await register(client)  # `client` is a browser that stays signed in
    await _forgot(other_client, "jan@example.com")
    token = _token_from_last_mail(app)

    await other_client.post(
        "/api/v1/auth/reset-password", json={"token": token, "password": NEW_PASSWORD}
    )
    me = await client.get("/api/v1/auth/me")
    refresh = await client.post("/api/v1/auth/refresh", headers=csrf_headers(client))

    assert me.status_code == 401
    assert me.json()["error"]["code"] == "SESSION_REVOKED"
    assert refresh.status_code == 401


async def test_forgot_password_is_rate_limited(client: AsyncClient) -> None:
    statuses = [await _forgot(client, "ghost@example.com") for _ in range(6)]

    assert statuses == [202] * 5 + [429]
