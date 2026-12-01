"""Reasons found before solving, so the solver never wastes time on the impossible."""

from app.optimization.model import Problem, Unassigned


def preflight(problem: Problem) -> tuple[Problem, list[Unassigned]]:
    """Remove stops no road links with the depot, or heavier than every vehicle.

    Returns the reduced problem (matrix rows/columns removed) and the removed stops.
    """
    biggest = max((v.capacity_g for v in problem.vehicles), default=0)
    keep: list[int] = []
    removed: list[Unassigned] = []
    for i, stop in enumerate(problem.stops, start=1):
        if problem.arc(0, i) is None or problem.arc(i, 0) is None:
            removed.append(Unassigned(stop.id, "UNREACHABLE"))
        elif stop.demand_g > biggest:
            removed.append(Unassigned(stop.id, "DEMAND_EXCEEDS_ANY_CAPACITY"))
        else:
            keep.append(i)
    if not removed:
        return problem, []
    nodes = [0, *keep]
    reduced = Problem(
        stops=[problem.stops[i - 1] for i in keep],
        vehicles=problem.vehicles,
        distance_m=[[problem.distance_m[a][b] for b in nodes] for a in nodes],
        duration_s=[[problem.duration_s[a][b] for b in nodes] for a in nodes],
        allow_drops=problem.allow_drops,
        time_limit_s=problem.time_limit_s,
    )
    return reduced, removed
