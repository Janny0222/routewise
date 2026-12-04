"""Test doubles shared across API tests."""

from app.integrations.routing.base import LngLat, Matrix, RouteGeometry


class FakeRoadRouter:
    """A non-estimated provider that records calls; pairs listed in `unreachable` are None."""

    name = "fake-road"
    estimated = False

    def __init__(self, unreachable: set[tuple[int, int]] | None = None) -> None:
        self.matrix_calls: list[int] = []
        self.route_calls: list[int] = []
        self.unreachable = unreachable or set()

    async def matrix(self, points: list[LngLat]) -> Matrix:
        self.matrix_calls.append(len(points))
        n = len(points)
        dist: list[list[int | None]] = [
            [
                None if (i, j) in self.unreachable else (0 if i == j else 1000 * (i + j))
                for j in range(n)
            ]
            for i in range(n)
        ]
        dur: list[list[int | None]] = [
            [None if v is None else v // 10 for v in row] for row in dist
        ]
        return Matrix(distances_m=dist, durations_s=dur, estimated=False)

    async def route(self, waypoints: list[LngLat]) -> RouteGeometry:
        self.route_calls.append(len(waypoints))
        return RouteGeometry(
            coordinates=[p.as_tuple() for p in waypoints],
            distance_m=1234,
            duration_s=321,
            estimated=False,
        )
