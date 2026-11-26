from fastapi import FastAPI
from httpx import AsyncClient
from pydantic import BaseModel


async def test_unknown_route_uses_envelope(client: AsyncClient) -> None:
    response = await client.get("/does-not-exist")

    assert response.status_code == 404
    error = response.json()["error"]
    assert error["code"] == "NOT_FOUND"
    assert error["request_id"]


async def test_validation_error_envelope(app: FastAPI, client: AsyncClient) -> None:
    class Payload(BaseModel):
        count: int

    @app.post("/_test/validate")
    async def validate(payload: Payload) -> dict[str, int]:
        return {"count": payload.count}

    response = await client.post("/_test/validate", json={"count": "not-a-number"})

    assert response.status_code == 422
    error = response.json()["error"]
    assert error["code"] == "VALIDATION_ERROR"
    assert isinstance(error["details"]["errors"], list)
    assert error["details"]["errors"][0]["loc"] == ["body", "count"]


async def test_request_id_echoed(client: AsyncClient) -> None:
    response = await client.get("/healthz", headers={"X-Request-ID": "abc"})

    assert response.headers["X-Request-ID"] == "abc"


async def test_request_id_generated_when_missing(client: AsyncClient) -> None:
    response = await client.get("/healthz")

    assert len(response.headers["X-Request-ID"]) == 32


async def test_unhandled_error_is_500_without_leak(app: FastAPI, client: AsyncClient) -> None:
    @app.get("/_test/boom")
    async def boom() -> None:
        raise RuntimeError("secret internals")

    response = await client.get("/_test/boom")

    assert response.status_code == 500
    assert response.json()["error"]["code"] == "INTERNAL_ERROR"
    assert "secret" not in response.text
