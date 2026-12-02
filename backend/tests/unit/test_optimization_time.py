"""Phase 7b: time windows, working hours, span limits and objectives in the solver.

Travel times here are 1 minute per km of the worked-example matrix; service is 0
unless a test says otherwise, so the arithmetic stays readable.
"""

from app.optimization.baseline import baseline
from app.optimization.model import Problem, Route, Solution, Stop, Unassigned, Vehicle
from app.optimization.solver import solve
from app.optimization.validator import ResultInvalid, validate
from tests.unit.test_optimization import KM

H = 3600
M = 60
DAY_START = 8 * H


def at(hh: int, mm: int = 0) -> int:
    return hh * H + mm * M


def problem(
    order: str = "ABCD",
    windows: dict[str, tuple[int, int]] | None = None,
    vehicles: list[Vehicle] | None = None,
    allow_drops: bool = False,
    objective: str = "distance",
    distance_km: dict[str, dict[str, int]] | None = None,
    minutes: dict[str, dict[str, int]] | None = None,
) -> Problem:
    names = ["0", *order]
    dist = distance_km or KM
    mins = minutes or dist
    return Problem(
        stops=[
            Stop(id=n, demand_g=1000, service_s=0, window=(windows or {}).get(n)) for n in order
        ],
        vehicles=vehicles or [Vehicle(id="v0", capacity_g=100_000)],
        distance_m=[[dist[a][b] * 1000 for b in names] for a in names],
        duration_s=[[mins[a][b] * M for b in names] for a in names],
        allow_drops=allow_drops,
        time_limit_s=2,
        objective=objective,  # type: ignore[arg-type]
    )


def test_route_respects_windows() -> None:
    p = problem(windows={"C": (at(8), at(8, 10))})
    solution = solve(p)

    route = solution.routes[0]
    assert route.stop_ids[0] == "C"
    for stop_id, arrival in zip(route.stop_ids, route.arrivals_s, strict=True):
        window = next(s.window for s in p.stops if s.id == stop_id)
        if window:
            assert window[0] <= arrival <= window[1]
    validate(p, solution)


def test_waiting_is_allowed_and_routes_leave_late_enough() -> None:
    p = problem(order="A", windows={"A": (at(9), at(9, 30))})
    route = solve(p).routes[0]

    assert route.arrivals_s == [at(9)]
    assert route.start_s == at(9) - 4 * M, "no point leaving at 08:00 to wait an hour"


def test_window_before_day_start_is_unreachable() -> None:
    p = problem(windows={"A": (at(6), at(7))})
    solution = solve(p)

    assert solution.unassigned == [Unassigned("A", "WINDOW_UNREACHABLE")]
    assert {s for r in solution.routes for s in r.stop_ids} == {"B", "C", "D"}
    validate(p, solution)


def test_conflicting_windows() -> None:
    # A alone (8:04) and C alone (8:05) are fine; both on one van can't be.
    tight = {"A": (at(8, 4), at(8, 5)), "C": (at(8, 4), at(8, 5))}
    strict = solve(problem(windows=tight))
    assert strict.status in {"INFEASIBLE", "NO_SOLUTION_FOUND"}

    p = problem(windows=tight, allow_drops=True)
    relaxed = solve(p)
    assert len(relaxed.unassigned) == 1
    assert relaxed.unassigned[0].reason == "DROPPED_TIME_WINDOW"
    validate(p, relaxed)


def test_max_route_span_forces_a_split() -> None:
    vans = [Vehicle(id=f"v{i}", capacity_g=100_000, max_route_s=15 * M) for i in range(2)]
    p = problem(vehicles=vans)
    solution = solve(p)

    assert solution.status == "SOLVED"
    assert len(solution.routes) == 2
    assert all(r.end_s - r.start_s <= 15 * M for r in solution.routes)
    validate(p, solution)


def test_shift_end_bounds_route() -> None:
    van = Vehicle(id="v0", capacity_g=100_000, start_s=DAY_START, end_s=DAY_START + 12 * M)
    p = problem(vehicles=[van], allow_drops=True)
    solution = solve(p)

    assert solution.unassigned, "20 minutes of work don't fit a 12-minute shift"
    assert all(r.end_s <= DAY_START + 12 * M for r in solution.routes)
    validate(p, solution)


def test_objective_time_vs_distance() -> None:
    # X then Y is shortest; Y then X is fastest.
    dist = {
        "0": {"0": 0, "X": 1, "Y": 10},
        "X": {"0": 10, "X": 0, "Y": 1},
        "Y": {"0": 1, "X": 10, "Y": 0},
    }
    mins = {
        "0": {"0": 0, "X": 10, "Y": 1},
        "X": {"0": 1, "X": 0, "Y": 10},
        "Y": {"0": 10, "X": 1, "Y": 0},
    }
    shortest = solve(problem(order="XY", distance_km=dist, minutes=mins))
    fastest = solve(problem(order="XY", distance_km=dist, minutes=mins, objective="time"))

    assert shortest.routes[0].stop_ids == ["X", "Y"]
    assert fastest.routes[0].stop_ids == ["Y", "X"]


def test_objective_vehicles_uses_fewer_vehicles() -> None:
    far_apart = {
        "0": {"0": 0, "A": 1, "B": 1},
        "A": {"0": 1, "A": 0, "B": 100},
        "B": {"0": 1, "A": 100, "B": 0},
    }
    vans = [Vehicle(id=f"v{i}", capacity_g=100_000) for i in range(2)]
    by_distance = solve(problem(order="AB", vehicles=vans, distance_km=far_apart))
    by_vehicles = solve(
        problem(order="AB", vehicles=vans, distance_km=far_apart, objective="vehicles")
    )

    assert len(by_distance.routes) == 2
    assert len(by_vehicles.routes) == 1


def test_objective_balance_spreads_work() -> None:
    vans = [Vehicle(id=f"v{i}", capacity_g=100_000) for i in range(2)]
    by_distance = solve(problem(vehicles=vans))
    p = problem(vehicles=vans, objective="balance")
    balanced = solve(p)

    assert len(by_distance.routes) == 1
    assert len(balanced.routes) == 2
    validate(p, balanced)


def test_objective_cost_follows_the_rates() -> None:
    def vans(first_rate: int, second_rate: int) -> list[Vehicle]:
        return [
            Vehicle(id="first", capacity_g=100_000, centavos_per_m_milli=first_rate),
            Vehicle(id="second", capacity_g=100_000, centavos_per_m_milli=second_rate),
        ]

    second_cheaper = solve(problem(order="A", vehicles=vans(5000, 500), objective="cost"))
    first_cheaper = solve(problem(order="A", vehicles=vans(500, 5000), objective="cost"))

    assert second_cheaper.routes[0].vehicle_id == "second"
    assert first_cheaper.routes[0].vehicle_id == "first"


def test_validator_rejects_late_arrival() -> None:
    p = problem(windows={"C": (at(8), at(8, 10))})
    good = solve(p).routes[0]
    late_order = [s for s in good.stop_ids if s != "C"] + ["C"]
    bad = Solution(
        "SOLVED",
        [
            Route(
                "v0",
                late_order,
                good.distance_m,
                good.drive_s,
                0,
                good.load_g,
                good.start_s,
                good.end_s,
                good.arrivals_s,
            )
        ],
        [],
        0,
        0,
    )

    try:
        validate(p, bad)
    except ResultInvalid:
        return
    raise AssertionError("a late arrival must not validate")


def test_baseline_respects_windows() -> None:
    # Pick order A then C: A at 8:04, C would be 8:12 — past its 8:06 window.
    p = problem(order="AC", windows={"C": (at(8), at(8, 6))})
    base = baseline(p)

    assert [r.stop_ids for r in base.routes] == [["A"]]
    assert base.unassigned == [Unassigned("C", "DOES_NOT_FIT")]
    validate(p, base)


# --- final review fixes -------------------------------------------------------------


def test_a_vehicle_with_no_working_day_is_just_unused() -> None:
    night = Vehicle(id="night", capacity_g=100_000, start_s=at(22), end_s=at(6))
    day = Vehicle(id="day", capacity_g=100_000)
    p = problem(vehicles=[night, day])

    solution = solve(p)

    assert solution.status == "SOLVED"
    assert [r.vehicle_id for r in solution.routes] == ["day"]
    validate(p, solution)


def test_cost_objective_with_zero_rates_falls_back_to_distance() -> None:
    solution = solve(problem(objective="cost"))

    assert sum(r.distance_m for r in solution.routes) == 20_000
