"""Clock times ↔ solver seconds for one plan date in the workspace's time zone."""

from datetime import date, datetime, time, timedelta
from typing import Literal
from zoneinfo import ZoneInfo

from app.optimization.model import DAY_END_S, DAY_START_S

DAY_S = 24 * 3600


def _seconds(t: time) -> int:
    return t.hour * 3600 + t.minute * 60 + t.second


def day_bounds(
    depot_opens: time | None = None,
    depot_closes: time | None = None,
    vehicle_start: time | None = None,
    vehicle_end: time | None = None,
    driver_start: time | None = None,
    driver_end: time | None = None,
) -> tuple[int, int]:
    """The working day: the latest of the known starts and the earliest of the known
    ends; 08:00–20:00 for whatever is unknown."""
    starts = [_seconds(t) for t in (depot_opens, vehicle_start, driver_start) if t is not None]
    ends = [_seconds(t) for t in (depot_closes, vehicle_end, driver_end) if t is not None]
    return (max(starts) if starts else DAY_START_S, min(ends) if ends else DAY_END_S)


def _midnight(on: date, tz: str) -> datetime:
    return datetime(on.year, on.month, on.day, tzinfo=ZoneInfo(tz))


def window_seconds(
    start: datetime | None, end: datetime | None, on: date, tz: str
) -> tuple[int, int] | Literal["OFF_DATE"] | None:
    """A delivery window as seconds of the plan date. One-sided windows are open on the
    missing side; a window crossing midnight is clipped to the day; one that doesn't
    touch the day at all is ``"OFF_DATE"``; no window is ``None``."""
    if start is None and end is None:
        return None
    day_start = _midnight(on, tz)
    lo = 0 if start is None else int((start - day_start).total_seconds())
    hi = DAY_S if end is None else int((end - day_start).total_seconds())
    if hi < 0 or lo > DAY_S:
        return "OFF_DATE"
    return max(lo, 0), min(hi, DAY_S)


def at(on: date, tz: str, seconds: int) -> datetime:
    """The instant ``seconds`` after midnight of ``on`` in the workspace zone."""
    return _midnight(on, tz) + timedelta(seconds=seconds)
