"""VRP with time windows on Google OR-Tools' routing solver (architecture doc §D).

Capacity in grams; optional per-vehicle stop limit; arcs with no road are removed
from the search. A time dimension (travel + service, waiting allowed) enforces each
stop's window, each vehicle's working day and its maximum route length; after the
objective, routes leave as late and return as early as they can. The objective is
one unit end to end: meters, seconds, or thousandths of a centavo. Drops are
opt-in, with penalties above any possible objective total (scaled by priority).
Returns the best solution found in the time limit — never claimed optimal.
"""

import time
from collections.abc import Callable
from dataclasses import replace

from ortools.constraint_solver import pywrapcp, routing_enums_pb2

from app.optimization.model import (
    PRIORITY_WEIGHT,
    Problem,
    Solution,
    Unassigned,
    Vehicle,
    build_route,
)
from app.optimization.preflight import preflight

DAY_S = 24 * 3600
BALANCE_SPAN_COEFFICIENT = 100  # per second of the longest-route span


def _never() -> bool:
    return False


def solve(problem: Problem, should_cancel: Callable[[], bool] = _never) -> Solution:
    started = time.monotonic()

    def elapsed_ms() -> int:
        return int((time.monotonic() - started) * 1000)

    reduced, unassigned = preflight(problem)
    # A vehicle whose working day is empty (e.g. shift outside depot hours) can't
    # drive; leave it out rather than give the solver an impossible time range.
    reduced = replace(reduced, vehicles=[v for v in reduced.vehicles if v.start_s < v.end_s])
    if not reduced.stops:
        return Solution("SOLVED", [], unassigned, 0, elapsed_ms())
    if not reduced.vehicles:
        return Solution("NO_SOLUTION_FOUND", [], [], None, elapsed_ms())

    n = len(reduced.stops) + 1
    vehicles = reduced.vehicles
    manager = pywrapcp.RoutingIndexManager(n, len(vehicles), 0)
    routing = pywrapcp.RoutingModel(manager)
    service = [0, *(s.service_s for s in reduced.stops)]

    def nodes(i: int, j: int) -> tuple[int, int]:
        return manager.IndexToNode(i), manager.IndexToNode(j)

    def meters(a: int, b: int) -> int:
        return reduced.distance_m[a][b] or 0

    def seconds(a: int, b: int) -> int:
        return reduced.duration_s[a][b] or 0

    def cost_of(v: Vehicle, a: int, b: int) -> int:
        return meters(a, b) * v.centavos_per_m_milli + seconds(a, b) * v.centavos_per_s_milli

    # --- objective: one unit per mode -------------------------------------------------
    pairs = [(a, b) for a in range(n) for b in range(n) if a != b and reduced.arc(a, b)]
    objective = reduced.objective
    if objective == "cost" and not any(
        v.centavos_per_m_milli or v.centavos_per_s_milli for v in vehicles
    ):
        objective = "distance"  # no rates set: cost can't rank routes, distance can
    if objective == "cost":
        arc_max = max((cost_of(v, a, b) for v in vehicles for a, b in pairs), default=0)
        for v_index, v in enumerate(vehicles):

            def vehicle_cost(i: int, j: int, v: Vehicle = v) -> int:
                return cost_of(v, *nodes(i, j))

            routing.SetArcCostEvaluatorOfVehicle(
                routing.RegisterTransitCallback(vehicle_cost), v_index
            )
    else:
        unit = seconds if objective == "time" else meters
        arc_max = max((unit(a, b) for a, b in pairs), default=0)
        routing.SetArcCostEvaluatorOfAllVehicles(
            routing.RegisterTransitCallback(lambda i, j: unit(*nodes(i, j)))
        )
    # Larger than any possible routing total: every node leaves along one arc.
    bound = (arc_max + 1) * (n + len(vehicles) + 1)
    if objective == "vehicles":
        routing.SetFixedCostOfAllVehicles(bound)

    # --- roads, load, stop count ----------------------------------------------------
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

    # --- time: travel + service at the stop being left; waiting allowed ------------------
    def travel_and_service(i: int, j: int) -> int:
        a, b = nodes(i, j)
        return seconds(a, b) + service[a]

    routing.AddDimension(
        routing.RegisterTransitCallback(travel_and_service), DAY_S, DAY_S, False, "Time"
    )
    clock = routing.GetDimensionOrDie("Time")
    for node, stop in enumerate(reduced.stops, start=1):
        if stop.window is not None:
            clock.CumulVar(manager.NodeToIndex(node)).SetRange(*stop.window)
    for v_index, v in enumerate(vehicles):
        clock.CumulVar(routing.Start(v_index)).SetRange(v.start_s, v.end_s)
        clock.CumulVar(routing.End(v_index)).SetRange(v.start_s, v.end_s)
        if v.max_route_s is not None:
            clock.SetSpanUpperBoundForVehicle(v.max_route_s, v_index)
        # Finalizers run in order: earliest return first, then the latest departure that
        # keeps it — so a route never leaves early just to wait at a window.
        routing.AddVariableMinimizedByFinalizer(clock.CumulVar(routing.End(v_index)))
        routing.AddVariableMaximizedByFinalizer(clock.CumulVar(routing.Start(v_index)))
    if objective == "balance":
        clock.SetGlobalSpanCostCoefficient(BALANCE_SPAN_COEFFICIENT)

    # --- optional drops: penalty above any objective total -----------------------------
    if reduced.allow_drops:
        penalty_base = bound * (len(vehicles) + 2) + BALANCE_SPAN_COEFFICIENT * DAY_S
        for node, stop in enumerate(reduced.stops, start=1):
            routing.AddDisjunction(
                [manager.NodeToIndex(node)], penalty_base * PRIORITY_WEIGHT[stop.priority]
            )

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
    for v_index, vehicle in enumerate(vehicles):
        index = assignment.Value(routing.NextVar(routing.Start(v_index)))
        stop_ids = []
        while not routing.IsEnd(index):
            stop_ids.append(reduced.stops[manager.IndexToNode(index) - 1].id)
            index = assignment.Value(routing.NextVar(index))
        if stop_ids:
            start_s = assignment.Value(clock.CumulVar(routing.Start(v_index)))
            routes.append(build_route(reduced, vehicle.id, stop_ids, start_s))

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
        widest_day = max(v.end_s - v.start_s for v in vehicles)
        for stop in dropped:
            if over_weight or over_count:
                reason = "DROPPED_CAPACITY"
            elif stop.window is not None and stop.window[1] - stop.window[0] < widest_day:
                reason = "DROPPED_TIME_WINDOW"
            else:
                reason = "DROPPED_BY_SOLVER"
            unassigned.append(Unassigned(stop.id, reason))

    return Solution(
        status="SOLVED",
        routes=routes,
        unassigned=unassigned,
        objective=assignment.ObjectiveValue(),
        wall_ms=elapsed_ms(),
        meta={
            "first_solution": "PATH_CHEAPEST_ARC",
            "metaheuristic": "GUIDED_LOCAL_SEARCH",
            "objective": objective,
        },
    )
