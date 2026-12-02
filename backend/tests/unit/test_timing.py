"""Turning dates, clock times and windows into solver seconds (Phase 7b)."""

from datetime import UTC, date, datetime, time, timedelta, timezone

from app.services.timing import at, day_bounds, window_seconds

MANILA = "Asia/Manila"
PH = timezone(timedelta(hours=8))
DAY = date(2026, 12, 3)


def test_day_bounds_default_to_eight_to_eight() -> None:
    assert day_bounds() == (8 * 3600, 20 * 3600)


def test_day_bounds_take_the_tightest_hours() -> None:
    bounds = day_bounds(
        depot_opens=time(7, 0),
        depot_closes=time(19, 0),
        vehicle_start=time(9, 0),
        vehicle_end=time(18, 0),
        driver_start=time(8, 30),
        driver_end=time(17, 30),
    )
    assert bounds == (9 * 3600, 17 * 3600 + 1800)


def test_window_on_the_plan_date() -> None:
    start = datetime(2026, 12, 3, 9, 0, tzinfo=PH)
    end = datetime(2026, 12, 3, 11, 30, tzinfo=PH)
    assert window_seconds(start, end, DAY, MANILA) == (9 * 3600, 11 * 3600 + 1800)


def test_window_given_in_utc_is_read_in_the_workspace_zone() -> None:
    start = datetime(2026, 12, 3, 1, 0, tzinfo=UTC)  # 09:00 in Manila
    end = datetime(2026, 12, 3, 2, 0, tzinfo=UTC)
    assert window_seconds(start, end, DAY, MANILA) == (9 * 3600, 10 * 3600)


def test_window_on_another_date() -> None:
    start = datetime(2026, 12, 4, 9, 0, tzinfo=PH)
    end = datetime(2026, 12, 4, 10, 0, tzinfo=PH)
    assert window_seconds(start, end, DAY, MANILA) == "OFF_DATE"


def test_one_sided_and_missing_windows() -> None:
    assert window_seconds(None, None, DAY, MANILA) is None
    opens = datetime(2026, 12, 3, 13, 0, tzinfo=PH)
    assert window_seconds(opens, None, DAY, MANILA) == (13 * 3600, 24 * 3600)
    closes = datetime(2026, 12, 3, 10, 0, tzinfo=PH)
    assert window_seconds(None, closes, DAY, MANILA) == (0, 10 * 3600)


def test_window_crossing_midnight_is_clipped() -> None:
    start = datetime(2026, 12, 2, 22, 0, tzinfo=PH)
    end = datetime(2026, 12, 3, 9, 0, tzinfo=PH)
    assert window_seconds(start, end, DAY, MANILA) == (0, 9 * 3600)


def test_at_gives_the_instant_in_the_workspace_zone() -> None:
    moment = at(DAY, MANILA, 9 * 3600 + 12 * 60)
    assert moment == datetime(2026, 12, 3, 9, 12, tzinfo=PH)


def test_daylight_saving_day_uses_wall_clock_seconds() -> None:
    # 2026-03-08: clocks in New York jump from 02:00 to 03:00.
    ny = "America/New_York"
    spring = date(2026, 3, 8)
    start = datetime(2026, 3, 8, 14, 0, tzinfo=UTC)  # 10:00 EDT
    end = datetime(2026, 3, 8, 15, 0, tzinfo=UTC)  # 11:00 EDT
    assert window_seconds(start, end, spring, ny) == (10 * 3600, 11 * 3600)
    assert at(spring, ny, 10 * 3600).astimezone(UTC) == start
