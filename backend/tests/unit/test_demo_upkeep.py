"""The worker's demo upkeep: build the template when idle, back off after a failure."""

from datetime import UTC, datetime, timedelta
from typing import Any

import pytest

from app.core.config import Settings
from app.demo import upkeep as upkeep_module
from app.demo.upkeep import DemoUpkeep

T0 = datetime(2026, 12, 4, 0, 0, tzinfo=UTC)


class Recorder(list[str]):
    fail = False


@pytest.fixture
def calls(monkeypatch: pytest.MonkeyPatch) -> Recorder:
    seen = Recorder()

    async def fake_ensure(*_: Any) -> None:
        seen.append("ensure")
        if seen.fail:
            raise RuntimeError("provider down")

    async def fake_purge(_: Any) -> int:
        seen.append("purge")
        return 0

    monkeypatch.setattr(upkeep_module, "ensure_template", fake_ensure)
    monkeypatch.setattr(upkeep_module, "purge_with", fake_purge)
    return seen


def upkeep(settings: Settings) -> DemoUpkeep:
    return DemoUpkeep(sessions=None, router=None, settings=settings)  # type: ignore[arg-type]


async def test_builds_on_first_idle_tick(calls: Recorder, settings: Settings) -> None:
    await upkeep(settings).tick(T0)

    assert calls == ["ensure", "purge"]


async def test_checks_at_most_once_a_minute(calls: Recorder, settings: Settings) -> None:
    u = upkeep(settings)
    await u.tick(T0)
    await u.tick(T0 + timedelta(seconds=30))
    await u.tick(T0 + timedelta(seconds=61))

    assert [c for c in calls if c == "ensure"] == ["ensure", "ensure"]


async def test_backs_off_15_minutes_after_a_failure(calls: Recorder, settings: Settings) -> None:
    calls.fail = True
    u = upkeep(settings)
    await u.tick(T0)  # fails, swallowed
    await u.tick(T0 + timedelta(minutes=5))
    await u.tick(T0 + timedelta(minutes=15, seconds=1))

    assert [c for c in calls if c == "ensure"] == ["ensure", "ensure"]


async def test_disabled_demo_does_nothing(calls: Recorder, settings: Settings) -> None:
    await upkeep(settings.model_copy(update={"demo_enabled": False})).tick(T0)

    assert calls == []


async def test_purges_expired_sandboxes_hourly(calls: Recorder, settings: Settings) -> None:
    u = upkeep(settings)
    await u.tick(T0)
    await u.tick(T0 + timedelta(minutes=30))
    await u.tick(T0 + timedelta(minutes=61))

    assert [c for c in calls if c == "purge"] == ["purge", "purge"]
