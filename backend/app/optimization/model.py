"""Plain data for one optimization run. Units: meters, seconds, grams.

Matrix index 0 is the depot; index i + 1 is ``stops[i]``. ``None`` means no road.
Times are seconds since 00:00 of the plan date (workspace time zone).
"""

from dataclasses import dataclass, field
from typing import Literal

Priority = Literal["low", "normal", "high", "urgent"]
Status = Literal["SOLVED", "INFEASIBLE", "NO_SOLUTION_FOUND", "CANCELLED"]
Objective = Literal["distance", "time", "vehicles", "balance", "cost"]

PRIORITY_WEIGHT: dict[str, int] = {"low": 1, "normal": 2, "high": 4, "urgent": 8}
DAY_START_S = 8 * 3600  # working day when no hours are known
DAY_END_S = 20 * 3600


@dataclass(frozen=True)
class Stop:
    id: str
    demand_g: int
    service_s: int
    priority: Priority = "normal"
    #: (earliest, latest) arrival in seconds; None = any time in the working day.
    window: tuple[int, int] | None = None


@dataclass(frozen=True)
class Vehicle:
    id: str
    capacity_g: int
    max_stops: int | None = None
    #: Working day: leave the depot no earlier than start_s, be back by end_s.
    start_s: int = DAY_START_S
    end_s: int = DAY_END_S
    #: Depot departure → return, waiting included.
    max_route_s: int | None = None
    #: Cost objective rates, in thousandths of a centavo (integers for the solver).
    centavos_per_m_milli: int = 0
    centavos_per_s_milli: int = 0


@dataclass(frozen=True)
class Problem:
    stops: list[Stop]
    vehicles: list[Vehicle]
    distance_m: list[list[int | None]]
    duration_s: list[list[int | None]]
    allow_drops: bool = False
    time_limit_s: int = 10
    objective: Objective = "distance"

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
    #: Planned schedule: depot departure, arrival (= service start) per stop, return.
    start_s: int = 0
    end_s: int = 0
    arrivals_s: list[int] = field(default_factory=list)


@dataclass(frozen=True)
class Solution:
    status: Status
    routes: list[Route]
    unassigned: list[Unassigned]
    objective: int | None
    wall_ms: int
    meta: dict[str, object] = field(default_factory=dict)


class Infeasible(ValueError):
    """A route that breaks a road, window, working-hours or span rule."""


def schedule(
    problem: Problem, vehicle: Vehicle, stop_ids: list[str], start_s: int
) -> tuple[list[int], int]:
    """Drive the route from ``start_s``: arrive, wait for the window if early, serve.

    Returns (arrival per stop, return time). Raises Infeasible on a missing road, a
    late arrival, a return after the working day, or a route longer than allowed.
    """
    index = {s.id: i + 1 for i, s in enumerate(problem.stops)}
    by_id = {s.id: s for s in problem.stops}
    if start_s < vehicle.start_s:
        raise Infeasible(f"{vehicle.id} leaves before its working day")
    t, previous, arrivals = start_s, 0, []
    for stop_id in stop_ids:
        node = index[stop_id]
        arc = problem.arc(previous, node)
        if arc is None:
            raise Infeasible(f"no road between matrix nodes {previous} and {node}")
        t += arc[1]
        window = by_id[stop_id].window
        if window is not None:
            t = max(t, window[0])
            if t > window[1]:
                raise Infeasible(f"{stop_id} would be reached after its window")
        arrivals.append(t)
        t += by_id[stop_id].service_s
        previous = node
    back = problem.arc(previous, 0)
    if back is None:
        raise Infeasible(f"no road from matrix node {previous} to the depot")
    end = t + back[1]
    if end > vehicle.end_s:
        raise Infeasible(f"{vehicle.id} would be back after its working day")
    if vehicle.max_route_s is not None and end - start_s > vehicle.max_route_s:
        raise Infeasible(f"{vehicle.id}'s route would be longer than allowed")
    return arrivals, end


def build_route(
    problem: Problem, vehicle_id: str, stop_ids: list[str], start_s: int | None = None
) -> Route:
    """Measure a depot → stops → depot route from the problem's own matrix and give it
    a schedule (leaving at ``start_s``, or at the start of the working day)."""
    index = {s.id: i + 1 for i, s in enumerate(problem.stops)}
    by_id = {s.id: s for s in problem.stops}
    vehicle = next(v for v in problem.vehicles if v.id == vehicle_id)
    nodes = [0, *(index[s] for s in stop_ids), 0]
    distance = drive = 0
    for a, b in zip(nodes, nodes[1:], strict=False):
        arc = problem.arc(a, b)
        if arc is None:
            raise Infeasible(f"no road between matrix nodes {a} and {b}")
        distance += arc[0]
        drive += arc[1]
    start = vehicle.start_s if start_s is None else start_s
    arrivals, end = schedule(problem, vehicle, stop_ids, start)
    return Route(
        vehicle_id=vehicle_id,
        stop_ids=list(stop_ids),
        distance_m=distance,
        drive_s=drive,
        service_s=sum(by_id[s].service_s for s in stop_ids),
        load_g=sum(by_id[s].demand_g for s in stop_ids),
        start_s=start,
        end_s=end,
        arrivals_s=arrivals,
    )
