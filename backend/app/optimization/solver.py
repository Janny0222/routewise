"""CVRP with Google OR-Tools' routing solver (architecture doc §D).

Arc cost = meters. Capacity in grams; optional per-vehicle stop limit; arcs with no
road are removed from the search entirely. Drops are opt-in, with penalties far
above any route length (scaled by priority), so a stop is only left out when the
constraints force it. Returns the best solution found in the time limit — a
heuristic result, never claimed optimal.
"""

import time
from collections.abc import Callable

from ortools.constraint_solver import pywrapcp, routing_enums_pb2

from app.optimization.model import (
    PRIORITY_WEIGHT,
    Problem,
    Solution,
    Unassigned,
    build_route,
)
from app.optimization.preflight import preflight


def _never() -> bool:
    return False


def solve(problem: Problem, should_cancel: Callable[[], bool] = _never) -> Solution:
    started = time.monotonic()

    def elapsed_ms() -> int:
        return int((time.monotonic() - started) * 1000)

    reduced, unassigned = preflight(problem)
    if not reduced.stops:
        return Solution("SOLVED", [], unassigned, 0, elapsed_ms())

    n = len(reduced.stops) + 1
    vehicles = reduced.vehicles
    manager = pywrapcp.RoutingIndexManager(n, len(vehicles), 0)
    routing = pywrapcp.RoutingModel(manager)

    finite = [d for row in reduced.distance_m for d in row if d is not None]
    # Larger than any possible total distance: every node leaves along one arc.
    bound = (max(finite, default=0) + 1) * (n + len(vehicles) + 1)

    def distance(from_index: int, to_index: int) -> int:
        d = reduced.distance_m[manager.IndexToNode(from_index)][manager.IndexToNode(to_index)]
        return bound if d is None else d

    routing.SetArcCostEvaluatorOfAllVehicles(routing.RegisterTransitCallback(distance))

    for a in range(1, n):
        for b in range(1, n):
            if a != b and reduced.arc(a, b) is None:
                routing.NextVar(manager.NodeToIndex(a)).RemoveValue(manager.NodeToIndex(b))

    demands = [0, *(s.demand_g for s in reduced.stops)]
    load = routing.RegisterUnaryTransitCallback(lambda i: demands[manager.IndexToNode(i)])
    routing.AddDimensionWithVehicleCapacity(load, 0, [v.capacity_g for v in vehicles], True, "Load")

    if any(v.max_stops is not None for v in vehicles):
        count = routing.RegisterUnaryTransitCallback(
            lambda i: 0 if manager.IndexToNode(i) == 0 else 1
        )
        routing.AddDimensionWithVehicleCapacity(
            count, 0, [v.max_stops or n for v in vehicles], True, "Count"
        )

    if reduced.allow_drops:
        for node, stop in enumerate(reduced.stops, start=1):
            penalty = bound * PRIORITY_WEIGHT[stop.priority]
            routing.AddDisjunction([manager.NodeToIndex(node)], penalty)

    cancelled = False

    def stop_requested() -> bool:
        nonlocal cancelled
        cancelled = cancelled or should_cancel()
        return cancelled

    routing.AddSearchMonitor(routing.solver().CustomLimit(stop_requested))

    params = pywrapcp.DefaultRoutingSearchParameters()
    params.first_solution_strategy = routing_enums_pb2.FirstSolutionStrategy.PATH_CHEAPEST_ARC
    params.local_search_metaheuristic = (
        routing_enums_pb2.LocalSearchMetaheuristic.GUIDED_LOCAL_SEARCH
    )
    params.time_limit.FromSeconds(reduced.time_limit_s)

    assignment = routing.SolveWithParameters(params)
    if cancelled:
        return Solution("CANCELLED", [], [], None, elapsed_ms())
    if assignment is None:
        infeasible = routing.status() == routing_enums_pb2.RoutingSearchStatus.ROUTING_INFEASIBLE
        return Solution(
            "INFEASIBLE" if infeasible else "NO_SOLUTION_FOUND", [], [], None, elapsed_ms()
        )

    routes = []
    for v, vehicle in enumerate(vehicles):
        index = assignment.Value(routing.NextVar(routing.Start(v)))
        stop_ids = []
        while not routing.IsEnd(index):
            stop_ids.append(reduced.stops[manager.IndexToNode(index) - 1].id)
            index = assignment.Value(routing.NextVar(index))
        if stop_ids:
            routes.append(build_route(reduced, vehicle.id, stop_ids))

    dropped = [
        reduced.stops[node - 1]
        for node in range(1, n)
        if assignment.Value(routing.NextVar(manager.NodeToIndex(node))) == manager.NodeToIndex(node)
    ]
    if dropped:
        over_weight = sum(demands) > sum(v.capacity_g for v in vehicles)
        over_count = any(v.max_stops is not None for v in vehicles) and n - 1 > sum(
            v.max_stops or n for v in vehicles
        )
        reason = "DROPPED_CAPACITY" if over_weight or over_count else "DROPPED_BY_SOLVER"
        unassigned += [Unassigned(s.id, reason) for s in dropped]

    return Solution(
        status="SOLVED",
        routes=routes,
        unassigned=unassigned,
        objective=assignment.ObjectiveValue(),
        wall_ms=elapsed_ms(),
        meta={"first_solution": "PATH_CHEAPEST_ARC", "metaheuristic": "GUIDED_LOCAL_SEARCH"},
    )
