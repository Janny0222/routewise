"""Test harness.

- Runs against a real Postgres (`routewise_test`), migrated with Alembic once per
  session, so the migrations themselves are exercised by every test run.
- Each test runs inside an outer transaction that is rolled back afterwards. App code
  may call `session.commit()`; with join_transaction_mode="create_savepoint" that only
  releases a SAVEPOINT, so tests stay isolated without truncating tables.
"""

import asyncio
import os
import sys
from collections.abc import AsyncIterator, Iterator
from pathlib import Path
from typing import Any

import pytest
from alembic import command
from alembic.config import Config
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient, Response
from sqlalchemy import create_engine, text
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, create_async_engine

from app.core.config import Settings
from app.db.session import get_db
from app.main import create_app

if sys.platform == "win32":
    # psycopg's async mode needs a selector event loop on Windows.
    asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())  # type: ignore[attr-defined,unused-ignore]

BACKEND_DIR = Path(__file__).resolve().parents[1]
TEST_DATABASE_URL = os.environ.get(
    "TEST_DATABASE_URL",
    "postgresql+psycopg://routewise:routewise@localhost:55432/routewise_test",
)


@pytest.fixture(scope="session")
def settings() -> Settings:
    return Settings(
        # Never read backend/.env: a developer's real ORS key there would make tests
        # call the live API and spend its quota.
        _env_file=None,
        router="estimate",
        worker_enabled=False,
        ors_api_key=None,
        env="test",
        database_url=TEST_DATABASE_URL,
        jwt_secret="test-secret-" + "x" * 40,
        mail_provider="memory",
        geocoder="fixture",
        registrations_per_min=100,  # fixtures register several users from one IP
        cookie_secure=True,
        enable_docs=True,
    )


@pytest.fixture(scope="session")
def migrated_db() -> Iterator[None]:
    sync_engine = create_engine(TEST_DATABASE_URL)
    with sync_engine.begin() as conn:
        conn.execute(text("DROP SCHEMA IF EXISTS public CASCADE"))
        conn.execute(text("CREATE SCHEMA public"))
    sync_engine.dispose()

    cfg = Config(str(BACKEND_DIR / "alembic.ini"))
    cfg.set_main_option("script_location", str(BACKEND_DIR / "migrations"))
    cfg.set_main_option("sqlalchemy.url", TEST_DATABASE_URL)
    cfg.attributes["configure_logger"] = False
    command.upgrade(cfg, "head")
    yield


@pytest.fixture(scope="session")
async def engine(migrated_db: None) -> AsyncIterator[AsyncEngine]:
    eng = create_async_engine(TEST_DATABASE_URL)
    yield eng
    await eng.dispose()


@pytest.fixture
async def db_session(engine: AsyncEngine) -> AsyncIterator[AsyncSession]:
    async with engine.connect() as conn:
        outer = await conn.begin()
        session = AsyncSession(
            bind=conn, join_transaction_mode="create_savepoint", expire_on_commit=False
        )
        try:
            yield session
        finally:
            await session.close()
            await outer.rollback()


@pytest.fixture
def app(settings: Settings, db_session: AsyncSession) -> FastAPI:
    application = create_app(settings)

    async def _override_db() -> AsyncIterator[AsyncSession]:
        yield db_session

    application.dependency_overrides[get_db] = _override_db
    return application


def make_client(app: FastAPI) -> AsyncClient:
    transport = ASGITransport(app=app, raise_app_exceptions=False)
    return AsyncClient(transport=transport, base_url="https://testserver")


@pytest.fixture
async def client(app: FastAPI) -> AsyncIterator[AsyncClient]:
    async with make_client(app) as c:
        yield c


@pytest.fixture
async def other_client(app: FastAPI) -> AsyncIterator[AsyncClient]:
    """A second browser: separate cookie jar, same app and database."""
    async with make_client(app) as c:
        yield c


DEFAULT_PASSWORD = "correct-horse-battery"


async def register(
    client: AsyncClient,
    email: str = "jan@example.com",
    password: str = DEFAULT_PASSWORD,
    full_name: str = "Jan Dela Cruz",
) -> Response:
    return await client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": password, "full_name": full_name},
        headers=csrf_headers(client),
    )


def csrf_headers(client: AsyncClient) -> dict[str, str]:
    token = client.cookies.get("csrf_token")
    return {"X-CSRF-Token": token} if token else {}


async def create_workspace(
    client: AsyncClient, name: str = "MetroSwift Logistics"
) -> dict[str, Any]:
    response = await client.post(
        "/api/v1/workspaces", json={"name": name}, headers=csrf_headers(client)
    )
    assert response.status_code == 201, response.text
    body: dict[str, Any] = response.json()
    return body
