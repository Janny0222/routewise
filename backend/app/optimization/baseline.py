"""The comparison baseline: what a dispatcher gets by loading in pick order.

Each delivery, in the order picked, goes into the first vehicle (in vehicle order)
that still has room and a road from its current last stop; none → ``DOES_NOT_FIT``.
Same matrix and same preflight as the optimizer, so the comparison is fair.
"""

import time

from app.optimization.model import Problem, Solution, Unassigned, build_route
from app.optimization.preflight import preflight


def baseline(problem: Problem) -> Solution:
    started = time.monotonic()
    reduced, unassigned = preflight(problem)
    loads = [0] * len(reduced.vehicles)
    lists: list[list[int]] = [[] for _ in reduced.vehicles]
    for i, stop in enumerate(reduced.stops, start=1):
        for v, vehicle in enumerate(reduced.vehicles):
            last = lists[v][-1] if lists[v] else 0
            fits = loads[v] + stop.demand_g <= vehicle.capacity_g
            room = vehicle.max_stops is None or len(lists[v]) < vehicle.max_stops
            if fits and room and reduced.arc(last, i) is not None:
                lists[v].append(i)
                loads[v] += stop.demand_g
                break
        else:
            unassigned.append(Unassigned(stop.id, "DOES_NOT_FIT"))
    routes = [
        build_route(reduced, vehicle.id, [reduced.stops[i - 1].id for i in nodes])
        for vehicle, nodes in zip(reduced.vehicles, lists, strict=True)
        if nodes
    ]
    return Solution(
        status="SOLVED",
        routes=routes,
        unassigned=unassigned,
        objective=sum(r.distance_m for r in routes),
        wall_ms=int((time.monotonic() - started) * 1000),
    )
