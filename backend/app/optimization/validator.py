"""Independent check of any solution against the problem — not trusting the solver.

Every stop once (routed or unassigned), loads and stop counts within each vehicle,
no road-less arc, and distances/times re-summed from the matrix.
"""

from collections import Counter

from app.optimization.model import Problem, Solution, build_route


class ResultInvalid(Exception):
    pass


def validate(problem: Problem, solution: Solution) -> None:
    vehicles = {v.id: v for v in problem.vehicles}
    stop_ids = {s.id for s in problem.stops}
    seen = Counter(
        [s for r in solution.routes for s in r.stop_ids] + [u.stop_id for u in solution.unassigned]
    )
    if set(seen) != stop_ids:
        missing, extra = stop_ids - set(seen), set(seen) - stop_ids
        raise ResultInvalid(f"stops missing {sorted(missing)} or unknown {sorted(extra)}")
    if dupes := sorted(s for s, n in seen.items() if n > 1):
        raise ResultInvalid(f"stops placed more than once: {dupes}")
    if any(not u.reason for u in solution.unassigned):
        raise ResultInvalid("an unassigned stop has no reason")
    used = Counter(r.vehicle_id for r in solution.routes)
    if any(v not in vehicles or n > 1 for v, n in used.items()):
        raise ResultInvalid("a route uses an unknown vehicle or a vehicle twice")
    for route in solution.routes:
        vehicle = vehicles[route.vehicle_id]
        if not route.stop_ids:
            raise ResultInvalid(f"route for {route.vehicle_id} is empty")
        try:
            # Re-drive the route from its reported departure: roads, windows, working
            # day and span are all re-checked from the matrix, not taken from the solver.
            expected = build_route(problem, route.vehicle_id, route.stop_ids, route.start_s)
        except ValueError as exc:
            raise ResultInvalid(f"route for {route.vehicle_id}: {exc}") from exc
        if expected != route:
            raise ResultInvalid(f"route for {route.vehicle_id} doesn't match the matrix")
        if route.load_g > vehicle.capacity_g:
            raise ResultInvalid(f"{route.vehicle_id} overloaded: {route.load_g} g")
        if vehicle.max_stops is not None and len(route.stop_ids) > vehicle.max_stops:
            raise ResultInvalid(f"{route.vehicle_id} has more than {vehicle.max_stops} stops")
