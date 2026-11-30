from datetime import UTC, datetime, timedelta

from httpx import AsyncClient
from sqlalchemy import update
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import RefreshToken
from tests.conftest import DEFAULT_PASSWORD, csrf_headers, register


def _set_cookie_headers(response_headers: list[str], name: str) -> str:
    return next(h for h in response_headers if h.startswith(f"{name}="))


async def test_register_creates_user_and_sets_session_cookies(client: AsyncClient) -> None:
    response = await register(client)

    assert response.status_code == 201
    body = response.json()
    assert body["email"] == "jan@example.com"
    assert body["full_name"] == "Jan Dela Cruz"
    assert "password" not in response.text

    cookies = response.headers.get_list("set-cookie")
    access = _set_cookie_headers(cookies, "access_token")
    refresh = _set_cookie_headers(cookies, "refresh_token")
    csrf = _set_cookie_headers(cookies, "csrf_token")
    assert "HttpOnly" in access and "Secure" in access and "SameSite=lax" in access
    assert "Path=/api" in access
    assert "HttpOnly" in refresh and "SameSite=strict" in refresh
    assert "Path=/api/v1/auth" in refresh
    assert "HttpOnly" not in csrf and "Secure" in csrf


async def test_email_is_case_insensitive_unique(
    client: AsyncClient, other_client: AsyncClient
) -> None:
    await register(client, email="Jan@Example.com")

    response = await register(other_client, email="jan@example.com")

    assert response.status_code == 409
    assert response.json()["error"]["code"] == "EMAIL_TAKEN"


async def test_registered_email_is_normalized_to_lowercase(client: AsyncClient) -> None:
    response = await register(client, email="  Mixed.Case@Example.COM ")

    assert response.json()["email"] == "mixed.case@example.com"


async def test_weak_or_email_equal_password_rejected(client: AsyncClient) -> None:
    short = await register(client, password="short")
    same = await register(client, email="pat@example.com", password="pat@example.com")

    assert short.status_code == 422
    assert same.status_code == 422


async def test_me_returns_user_and_memberships(client: AsyncClient) -> None:
    await register(client)

    response = await client.get("/api/v1/auth/me")

    assert response.status_code == 200
    assert response.json()["user"]["email"] == "jan@example.com"
    assert response.json()["memberships"] == []


async def test_me_without_session_is_401(client: AsyncClient) -> None:
    response = await client.get("/api/v1/auth/me")

    assert response.status_code == 401
    assert response.json()["error"]["code"] == "NOT_AUTHENTICATED"


async def test_login_with_correct_password(client: AsyncClient, other_client: AsyncClient) -> None:
    await register(client)

    response = await other_client.post(
        "/api/v1/auth/login", json={"email": "JAN@example.com", "password": DEFAULT_PASSWORD}
    )

    assert response.status_code == 200
    assert response.json()["user"]["email"] == "jan@example.com"
    assert (await other_client.get("/api/v1/auth/me")).status_code == 200


async def test_login_failures_are_indistinguishable(
    client: AsyncClient, other_client: AsyncClient
) -> None:
    await register(client)

    wrong_password = await other_client.post(
        "/api/v1/auth/login", json={"email": "jan@example.com", "password": "nope-nope-nope"}
    )
    unknown_email = await other_client.post(
        "/api/v1/auth/login", json={"email": "ghost@example.com", "password": "nope-nope-nope"}
    )

    assert wrong_password.status_code == unknown_email.status_code == 401
    a, b = wrong_password.json()["error"], unknown_email.json()["error"]
    assert (
        (a["code"], a["message"])
        == (b["code"], b["message"])
        == (
            "INVALID_CREDENTIALS",
            a["message"],
        )
    )


async def test_login_is_rate_limited(client: AsyncClient) -> None:
    payload = {"email": "jan@example.com", "password": "wrong-password-x"}
    statuses = [
        (await client.post("/api/v1/auth/login", json=payload)).status_code for _ in range(11)
    ]

    assert statuses[:10] == [401] * 10
    assert statuses[10] == 429
    last = await client.post("/api/v1/auth/login", json=payload)
    assert int(last.headers["Retry-After"]) > 0


async def test_refresh_rotates_token(client: AsyncClient) -> None:
    await register(client)
    first = client.cookies.get("refresh_token")

    response = await client.post("/api/v1/auth/refresh", headers=csrf_headers(client))

    assert response.status_code == 200
    second = client.cookies.get("refresh_token")
    assert second and second != first
    assert (await client.get("/api/v1/auth/me")).status_code == 200


async def test_reused_refresh_token_revokes_family(
    client: AsyncClient, db_session: AsyncSession
) -> None:
    await register(client)
    stolen = client.cookies.get("refresh_token")
    await client.post("/api/v1/auth/refresh", headers=csrf_headers(client))
    current = client.cookies.get("refresh_token")
    # Move the rotation outside the two-tabs grace window.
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
    legit = await client.post(
        "/api/v1/auth/refresh",
        headers={"Cookie": f"refresh_token={current}; csrf_token=t", "X-CSRF-Token": "t"},
    )

    assert replay.status_code == 401
    assert replay.json()["error"]["code"] == "REFRESH_REUSED"
    assert legit.status_code == 401


async def test_refresh_without_cookie_is_401(client: AsyncClient) -> None:
    response = await client.post("/api/v1/auth/refresh")

    assert response.status_code == 401
    assert response.json()["error"]["code"] == "REFRESH_INVALID"


async def test_logout_revokes_refresh_and_clears_cookies(client: AsyncClient) -> None:
    await register(client)
    refresh = client.cookies.get("refresh_token")

    response = await client.post("/api/v1/auth/logout", headers=csrf_headers(client))

    assert response.status_code == 204
    assert client.cookies.get("access_token") is None
    client.cookies.clear()
    again = await client.post(
        "/api/v1/auth/refresh",
        headers={"Cookie": f"refresh_token={refresh}; csrf_token=t", "X-CSRF-Token": "t"},
    )
    assert again.status_code == 401
