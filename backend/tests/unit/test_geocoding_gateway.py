from datetime import UTC, date, datetime

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.errors import AppError
from app.db.base import new_id
from app.integrations.geocoding.base import GeocodeCandidate, ProviderError
from app.models import ApiUsageDaily, User, Workspace
from app.services.geocoding import GeocodingGateway

HIT = GeocodeCandidate(
    label="SM Megamall",
    lat=14.585,
    lng=121.0567,
    confidence=0.95,
    precision="address",
    provider="fake",
)


class FakeProvider:
    name = "fake"

    def __init__(self, *outcomes: list[GeocodeCandidate] | Exception) -> None:
        self.outcomes = list(outcomes)
        self.calls = 0

    async def search(self, query: str, country: str, limit: int) -> list[GeocodeCandidate]:
        self.calls += 1
        outcome = self.outcomes.pop(0) if self.outcomes else [HIT]
        if isinstance(outcome, Exception):
            raise outcome
        return outcome


@pytest.fixture
async def workspace_id(db_session: AsyncSession) -> object:
    user = User(
        id=new_id(), email="g@example.com", full_name="G", password_hash="x", session_version=0
    )
    ws = Workspace(id=new_id(), name="Geo", slug=f"geo-{new_id().hex[:6]}", created_by=user.id)
    db_session.add_all([user, ws])
    await db_session.flush()
    return ws.id


def gateway(
    db: AsyncSession, provider: FakeProvider, settings: Settings, budget: int = 100
) -> GeocodingGateway:
    return GeocodingGateway(
        db, provider, settings.model_copy(update={"geocode_daily_budget": budget})
    )


async def usage(db: AsyncSession) -> ApiUsageDaily:
    row = await db.scalar(select(ApiUsageDaily).where(ApiUsageDaily.provider == "fake"))
    assert row is not None
    return row


async def test_second_identical_query_is_served_from_cache(
    db_session: AsyncSession, settings: Settings, workspace_id: object
) -> None:
    fake = FakeProvider()
    gw = gateway(db_session, fake, settings)

    first = await gw.search(workspace_id, "  SM   Megamall ")  # type: ignore[arg-type]
    second = await gw.search(workspace_id, "sm megamall")  # type: ignore[arg-type]

    assert fake.calls == 1
    assert (first.cached, second.cached) == (False, True)
    assert second.candidates[0].label == "SM Megamall"
    row = await usage(db_session)
    assert (row.requests, row.cache_hits, row.day) == (1, 1, datetime.now(UTC).date())


async def test_budget_exhausted_blocks_provider(
    db_session: AsyncSession, settings: Settings, workspace_id: object
) -> None:
    db_session.add(
        ApiUsageDaily(
            id=new_id(),
            workspace_id=None,
            provider="fake",
            endpoint="search",
            day=datetime.now(UTC).date(),
            requests=3,
        )
    )
    await db_session.flush()
    fake = FakeProvider()

    with pytest.raises(AppError) as exc:
        await gateway(db_session, fake, settings, budget=3).search(workspace_id, "new place")  # type: ignore[arg-type]

    assert exc.value.status_code == 503
    assert exc.value.code == "GEOCODING_BUDGET_EXHAUSTED"
    assert fake.calls == 0


async def test_yesterdays_usage_does_not_count(
    db_session: AsyncSession, settings: Settings, workspace_id: object
) -> None:
    db_session.add(
        ApiUsageDaily(
            id=new_id(),
            workspace_id=None,
            provider="fake",
            endpoint="search",
            day=date(2020, 1, 1),
            requests=999,
        )
    )
    await db_session.flush()

    result = await gateway(db_session, FakeProvider(), settings, budget=3).search(workspace_id, "x")  # type: ignore[arg-type]

    assert result.candidates


async def test_transient_error_is_retried_once(
    db_session: AsyncSession, settings: Settings, workspace_id: object
) -> None:
    fake = FakeProvider(ProviderError("busy", transient=True), [HIT])

    result = await gateway(db_session, fake, settings).search(workspace_id, "retry me")  # type: ignore[arg-type]

    assert fake.calls == 2
    assert result.candidates == [HIT]


async def test_persistent_failure_is_unavailable_and_counted(
    db_session: AsyncSession, settings: Settings, workspace_id: object
) -> None:
    fake = FakeProvider(
        ProviderError("down", transient=True), ProviderError("down", transient=True)
    )

    with pytest.raises(AppError) as exc:
        await gateway(db_session, fake, settings).search(workspace_id, "broken")  # type: ignore[arg-type]

    assert exc.value.code == "GEOCODING_UNAVAILABLE"
    assert (await usage(db_session)).errors == 1


async def test_rate_limited_provider_is_not_retried(
    db_session: AsyncSession, settings: Settings, workspace_id: object
) -> None:
    fake = FakeProvider(ProviderError("slow down", transient=False, rate_limited=True))

    with pytest.raises(AppError) as exc:
        await gateway(db_session, fake, settings).search(workspace_id, "too fast")  # type: ignore[arg-type]

    assert exc.value.code == "GEOCODING_RATE_LIMITED"
    assert fake.calls == 1
    assert (await usage(db_session)).rate_limited == 1
