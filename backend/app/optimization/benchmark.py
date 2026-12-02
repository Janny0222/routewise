"""Benchmark the solver on a reproducible Metro Manila-sized problem.

    python -m app.optimization.benchmark --stops 30 --vehicles 5 --time-limit 10

Points are seeded around Metro Manila; the matrix is the labeled straight-line
estimate (no provider calls, so it runs anywhere). Prints wall time, distances
and whether the independent validator accepted both results.
"""

import argparse
import json
import platform
import random
import time

from app.integrations.routing.base import LngLat
from app.integrations.routing.estimate import DETOUR_FACTOR, URBAN_SPEED_KMH, haversine_m
from app.optimization.baseline import baseline
from app.optimization.model import Problem, Stop, Vehicle
from app.optimization.solver import solve
from app.optimization.validator import validate

DEPOT = LngLat(121.0819, 14.5794)  # Pasig


def _window(rng: random.Random) -> tuple[int, int]:
    """A 2-4 hour delivery window starting between 08:00 and 14:00."""
    start = rng.randint(8 * 4, 14 * 4) * 900
    return start, start + rng.randint(8, 16) * 900


def make_problem(
    stops: int, vehicles: int, time_limit_s: int, seed: int, windows: bool = False
) -> Problem:
    rng = random.Random(seed)  # noqa: S311 — reproducible test data, not security
    points = [DEPOT] + [
        LngLat(rng.uniform(120.98, 121.11), rng.uniform(14.50, 14.70)) for _ in range(stops)
    ]
    distance: list[list[int | None]] = []
    duration: list[list[int | None]] = []
    for a in points:
        meters = [round(haversine_m(a, b) * DETOUR_FACTOR) for b in points]
        distance.append(list(meters))
        duration.append([round(m / (URBAN_SPEED_KMH / 3.6)) for m in meters])
    return Problem(
        stops=[
            Stop(
                id=f"S{i + 1}",
                demand_g=rng.randint(5, 80) * 1000,
                service_s=300,
                window=_window(rng) if windows else None,
            )
            for i in range(stops)
        ],
        vehicles=[Vehicle(id=f"V{v + 1}", capacity_g=400_000) for v in range(vehicles)],
        distance_m=distance,
        duration_s=duration,
        allow_drops=False,
        time_limit_s=time_limit_s,
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--stops", type=int, default=30)
    parser.add_argument("--vehicles", type=int, default=5)
    parser.add_argument("--time-limit", type=int, default=10)
    parser.add_argument("--seed", type=int, default=7)
    parser.add_argument("--windows", action="store_true", help="give each stop a 2-4 h window")
    args = parser.parse_args()

    problem = make_problem(args.stops, args.vehicles, args.time_limit, args.seed, args.windows)
    started = time.monotonic()
    solution = solve(problem)
    wall_ms = int((time.monotonic() - started) * 1000)
    base = baseline(problem)
    validate(problem, solution)
    validate(problem, base)
    optimized_m = sum(r.distance_m for r in solution.routes)
    baseline_m = sum(r.distance_m for r in base.routes)
    print(
        json.dumps(
            {
                "machine": platform.machine(),
                "python": platform.python_version(),
                "stops": args.stops,
                "vehicles": args.vehicles,
                "time_limit_s": args.time_limit,
                "seed": args.seed,
                "windows": args.windows,
                "status": solution.status,
                "wall_ms": wall_ms,
                "routes_used": len(solution.routes),
                "unassigned": len(solution.unassigned),
                "optimized_km": round(optimized_m / 1000, 1),
                "baseline_km": round(baseline_m / 1000, 1),
                "savings_pct": round((baseline_m - optimized_m) / baseline_m * 100, 1),
                "validated": True,
            }
        )
    )


if __name__ == "__main__":
    main()
