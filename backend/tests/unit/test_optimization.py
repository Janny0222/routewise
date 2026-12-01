"""Solver core: the worked examples from the architecture doc §D are the contract."""

import time
from decimal import Decimal

import pytest

from app.optimization.baseline import baseline
from app.optimization.cost import route_cost
from app.optimization.model import Problem, Route, Solution, Stop, Unassigned, Vehicle
from app.optimization.solver import solve
from app.optimization.validator import ResultInvalid, validate

# Symmetric worked-example distances in km; index 0 is the depot.
KM = {
    "0": {"0": 0, "A": 4, "B": 6, "C": 5, "D": 7},
    "A": {"0": 4, "A": 0, "B": 3, "C": 8, "D": 9},
    "B": {"0": 6, "A": 3, "B": 0, "C": 7, "D": 6},
    "C": {"0": 5, "A": 8, "B": 7, "C": 0, "D": 2},
    "D": {"0": 7, "A": 9, "B": 6, "C": 2, "D": 0},
}
DEMAND_KG = {"A": 4, "B": 3, "C": 5, "D": 2}


def problem(
    order: str = "ABCD",
    capacities_kg: tuple[int, ...] = (100,),
    allow_drops: bool = False,
    max_stops: int | None = None,
    priority: dict[str, str] | None = None,
    demand_kg: dict[str, int] | None = None,
    nulls: tuple[tuple[str, str], ...] = (),
    time_limit_s: int = 2,
) -> Problem:
    names = ["0", *order]
    demand = demand_kg or DEMAND_KG
    distance: list[list[int | None]] = [[KM[a][b] * 1000 for b in names] for a in names]
    for a, b in nulls:
        distance[names.index(a)][names.index(b)] = None
    duration = [[None if d is None else d // 10 for d in row] for row in distance]
    return Problem(
        stops=[
            Stop(
                id=n,
                demand_g=demand[n] * 1000,
                service_s=300,
                priority=(priority or {}).get(n, "normal"),  # type: ignore[arg-type]
            )
            for n in order
        ],
        vehicles=[
            Vehicle(id=f"v{i}", capacity_g=c * 1000, max_stops=max_stops)
            for i, c in enumerate(capacities_kg)
        ],
        distance_m=distance,
        duration_s=duration,
        allow_drops=allow_drops,
        time_limit_s=time_limit_s,
    )


def total(solution: Solution) -> int:
    return sum(r.distance_m for r in solution.routes)


def route_sets(solution: Solution) -> set[frozenset[str]]:
    return {frozenset(r.stop_ids) for r in solution.routes}


def test_tsp_worked_example() -> None:
    p = problem(order="ACBD")
    solution = solve(p)
    assert solution.status == "SOLVED"
    assert route_sets(solution) == {frozenset("ABCD")}
    assert total(solution) == 20_000
    validate(p, solution)

    base = baseline(p)
    assert [r.stop_ids for r in base.routes] == [["A", "C", "B", "D"]]
    assert total(base) == 32_000


def test_cvrp_worked_example() -> None:
    p = problem(capacities_kg=(8, 8))
    solution = solve(p)
    assert solution.status == "SOLVED"
    assert route_sets(solution) == {frozenset("AB"), frozenset("CD")}
    assert total(solution) == 27_000
    assert all(r.load_g <= 8000 for r in solution.routes)
    validate(p, solution)


def test_drops_equal_priority_drop_c() -> None:
    p = problem(capacities_kg=(6, 6), allow_drops=True)
    solution = solve(p)
    assert solution.unassigned == [Unassigned("C", "DROPPED_CAPACITY")]
    assert total(solution) == 27_000
    validate(p, solution)


def test_drops_respect_priority() -> None:
    p = problem(capacities_kg=(6, 6), allow_drops=True, priority={"C": "high"})
    solution = solve(p)
    assert solution.unassigned == [Unassigned("A", "DROPPED_CAPACITY")]
    assert total(solution) == 29_000
    validate(p, solution)


def test_infeasible_without_drops() -> None:
    solution = solve(problem(capacities_kg=(6, 6)))
    assert solution.status in {"INFEASIBLE", "NO_SOLUTION_FOUND"}
    assert solution.routes == []


def test_max_stops_enforced() -> None:
    p = problem(capacities_kg=(100, 100), max_stops=2)
    solution = solve(p)
    assert solution.status == "SOLVED"
    assert all(len(r.stop_ids) <= 2 for r in solution.routes)
    assert sum(len(r.stop_ids) for r in solution.routes) == 4
    validate(p, solution)


def test_preflight_unreachable_and_too_heavy() -> None:
    p = problem(
        capacities_kg=(10,),
        demand_kg={"A": 4, "B": 3, "C": 50, "D": 2},
        nulls=(("0", "D"), ("D", "0")),
    )
    solution = solve(p)
    assert set(solution.unassigned) == {
        Unassigned("C", "DEMAND_EXCEEDS_ANY_CAPACITY"),
        Unassigned("D", "UNREACHABLE"),
    }
    assert route_sets(solution) == {frozenset("AB")}
    validate(p, solution)


def test_null_arc_between_stops_avoided() -> None:
    p = problem(nulls=(("A", "B"),))
    solution = solve(p)
    order = solution.routes[0].stop_ids
    assert ("A", "B") not in list(zip(order, order[1:], strict=False))
    validate(p, solution)


def test_validator_rejects_tampering() -> None:
    p = problem(capacities_kg=(8, 8))
    good = solve(p)
    overloaded = Solution(
        "SOLVED", [Route("v0", ["A", "B", "C", "D"], 20_000, 2000, 1200, 14_000)], [], 0, 0
    )
    duplicate = Solution(
        "SOLVED",
        [
            good.routes[0],
            Route("v1", [*good.routes[1].stop_ids, good.routes[0].stop_ids[0]], 0, 0, 0, 0),
        ],
        [],
        0,
        0,
    )
    missing = Solution("SOLVED", good.routes[:1], [], 0, 0)
    wrong_distance = Solution(
        "SOLVED",
        [
            Route(r.vehicle_id, r.stop_ids, r.distance_m + 1, r.drive_s, r.service_s, r.load_g)
            for r in good.routes
        ],
        [],
        0,
        0,
    )
    for bad in (overloaded, duplicate, missing, wrong_distance):
        with pytest.raises(ResultInvalid):
            validate(p, bad)


def test_cancel_stops_search() -> None:
    p = problem(capacities_kg=(8, 8), time_limit_s=20)
    started = time.monotonic()
    solution = solve(p, should_cancel=lambda: True)
    assert solution.status == "CANCELLED"
    assert time.monotonic() - started < 5


def test_baseline_overflow_does_not_fit() -> None:
    p = problem(capacities_kg=(6,))
    base = baseline(p)
    # Pick order A(4) B(3) C(5) D(2): A fits, B would overflow → no next vehicle.
    assert [r.stop_ids for r in base.routes] == [["A", "D"]]
    assert set(base.unassigned) == {
        Unassigned("B", "DOES_NOT_FIT"),
        Unassigned("C", "DOES_NOT_FIT"),
    }
    validate(p, base)


def test_route_cost() -> None:
    cost = route_cost(
        distance_m=10_000,
        drive_s=3600,
        service_s=0,
        km_per_liter=Decimal("10"),
        fuel_price_per_l=Decimal("60"),
        maint_cost_per_km=Decimal("2"),
        driver_hourly_cost=Decimal("100"),
    )
    assert cost.fuel_ml == 1000
    assert cost.cost_centavos == 6000 + 2000 + 10000
