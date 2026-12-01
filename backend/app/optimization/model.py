"""Plain data for one optimization run. Units: meters, seconds, grams.

Matrix index 0 is the depot; index i + 1 is ``stops[i]``. ``None`` means no road.
"""

from dataclasses import dataclass, field
from typing import Literal

Priority = Literal["low", "normal", "high", "urgent"]
Status = Literal["SOLVED", "INFEASIBLE", "NO_SOLUTION_FOUND", "CANCELLED"]

PRIORITY_WEIGHT: dict[str, int] = {"low": 1, "normal": 2, "high": 4, "urgent": 8}


@dataclass(frozen=True)
class Stop:
    id: str
    demand_g: int
    service_s: int
    priority: Priority = "normal"


@dataclass(frozen=True)
class Vehicle:
    id: str
    capacity_g: int
    max_stops: int | None = None


@dataclass(frozen=True)
class Problem:
    stops: list[Stop]
    vehicles: list[Vehicle]
    distance_m: list[list[int | None]]
    duration_s: list[list[int | None]]
    allow_drops: bool = False
    time_limit_s: int = 10

    def arc(self, a: int, b: int) -> tuple[int, int] | None:
        """(meters, seconds) from matrix node a to b, or None when no road connects them."""
        d, t = self.distance_m[a][b], self.duration_s[a][b]
        return None if d is None or t is None else (d, t)


@dataclass(frozen=True)
class Unassigned:
    stop_id: str
    reason: str


@dataclass(frozen=True)
class Route:
    vehicle_id: str
    stop_ids: list[str]
    distance_m: int
    drive_s: int
    service_s: int
    load_g: int


@dataclass(frozen=True)
class Solution:
    status: Status
    routes: list[Route]
    unassigned: list[Unassigned]
    objective: int | None
    wall_ms: int
    meta: dict[str, object] = field(default_factory=dict)


def build_route(problem: Problem, vehicle_id: str, stop_ids: list[str]) -> Route:
    """Measure a depot → stops → depot route from the problem's own matrix."""
    index = {s.id: i + 1 for i, s in enumerate(problem.stops)}
    by_id = {s.id: s for s in problem.stops}
    nodes = [0, *(index[s] for s in stop_ids), 0]
    distance = drive = 0
    for a, b in zip(nodes, nodes[1:], strict=False):
        arc = problem.arc(a, b)
        if arc is None:
            raise ValueError(f"no road between matrix nodes {a} and {b}")
        distance += arc[0]
        drive += arc[1]
    return Route(
        vehicle_id=vehicle_id,
        stop_ids=list(stop_ids),
        distance_m=distance,
        drive_s=drive,
        service_s=sum(by_id[s].service_s for s in stop_ids),
        load_g=sum(by_id[s].demand_g for s in stop_ids),
    )
