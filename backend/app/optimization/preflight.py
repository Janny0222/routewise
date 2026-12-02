"""Reasons found before solving, so the solver never wastes time on the impossible."""

from dataclasses import replace

from app.optimization.model import Problem, Stop, Unassigned


def _window_reachable(problem: Problem, node: int, stop: Stop) -> bool:
    """Can some vehicle serve this stop on time by itself (depot → stop → depot)?"""
    if stop.window is None:
        return True
    there, back = problem.arc(0, node), problem.arc(node, 0)
    if there is None or back is None:
        return False
    earliest, latest = stop.window
    for v in problem.vehicles:
        arrive = max(v.start_s + there[1], earliest)
        if arrive > latest:
            continue
        home = arrive + stop.service_s + back[1]
        if home > v.end_s:
            continue
        if v.max_route_s is not None and there[1] + stop.service_s + back[1] > v.max_route_s:
            continue
        return True
    return False


def preflight(problem: Problem) -> tuple[Problem, list[Unassigned]]:
    """Remove stops no road links with the depot, heavier than every vehicle, or whose
    delivery window no vehicle can meet even with a direct trip.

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
        elif not _window_reachable(problem, i, stop):
            removed.append(Unassigned(stop.id, "WINDOW_UNREACHABLE"))
        else:
            keep.append(i)
    if not removed:
        return problem, []
    nodes = [0, *keep]
    reduced = replace(
        problem,
        stops=[problem.stops[i - 1] for i in keep],
        distance_m=[[problem.distance_m[a][b] for b in nodes] for a in nodes],
        duration_s=[[problem.duration_s[a][b] for b in nodes] for a in nodes],
    )
    return reduced, removed
