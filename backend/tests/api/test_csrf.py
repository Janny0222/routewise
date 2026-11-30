from httpx import AsyncClient

from tests.conftest import csrf_headers, register


async def test_authenticated_post_without_csrf_header_is_rejected(client: AsyncClient) -> None:
    await register(client)

    response = await client.post("/api/v1/auth/logout")

    assert response.status_code == 403
    assert response.json()["error"]["code"] == "CSRF_FAILED"


async def test_authenticated_post_with_wrong_csrf_header_is_rejected(client: AsyncClient) -> None:
    await register(client)

    response = await client.post("/api/v1/auth/logout", headers={"X-CSRF-Token": "forged"})

    assert response.status_code == 403


async def test_authenticated_post_with_matching_csrf_header_passes(client: AsyncClient) -> None:
    await register(client)

    response = await client.post("/api/v1/auth/logout", headers=csrf_headers(client))

    assert response.status_code == 204


async def test_safe_methods_do_not_need_csrf(client: AsyncClient) -> None:
    await register(client)

    response = await client.get("/api/v1/auth/me")

    assert response.status_code == 200


async def test_anonymous_register_does_not_need_csrf(client: AsyncClient) -> None:
    response = await client.post(
        "/api/v1/auth/register",
        json={"email": "a@example.com", "password": "long-enough-pass", "full_name": "A"},
    )

    assert response.status_code == 201
