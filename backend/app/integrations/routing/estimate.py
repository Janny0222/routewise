"""Straight-line estimator — a stand-in when no road data is available.

Great-circle distance × a detour factor, at an average urban speed. Every result is
flagged `estimated` and the UI labels it; it is never presented as a road route
(spec §11: straight lines only as clearly labeled fallback estimates).
"""

import math

from app.integrations.routing.base import LngLat, Matrix, RouteGeometry

DETOUR_FACTOR = 1.3  # roads are rarely straight
URBAN_SPEED_KMH = 30.0  # Metro Manila daytime average, roughly
_EARTH_RADIUS_M = 6_371_000


def haversine_m(a: LngLat, b: LngLat) -> float:
    phi1, phi2 = math.radians(a.lat), math.radians(b.lat)
    dphi = phi2 - phi1
    dlmb = math.radians(b.lng - a.lng)
    h = math.sin(dphi / 2) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(dlmb / 2) ** 2
    return 2 * _EARTH_RADIUS_M * math.asin(math.sqrt(h))


def _leg(a: LngLat, b: LngLat) -> tuple[int, int]:
    meters = haversine_m(a, b) * DETOUR_FACTOR
    seconds = meters / (URBAN_SPEED_KMH * 1000 / 3600)
    return round(meters), round(seconds)


class EstimateRouter:
    name = "estimate"
    estimated = True

    async def matrix(self, points: list[LngLat]) -> Matrix:
        legs = [[_leg(a, b) for b in points] for a in points]
        return Matrix(
            distances_m=[[d for d, _ in row] for row in legs],
            durations_s=[[s for _, s in row] for row in legs],
            estimated=True,
        )

    async def route(self, waypoints: list[LngLat]) -> RouteGeometry:
        legs = [_leg(a, b) for a, b in zip(waypoints, waypoints[1:], strict=False)]
        return RouteGeometry(
            coordinates=[p.as_tuple() for p in waypoints],
            distance_m=sum(d for d, _ in legs),
            duration_s=sum(s for _, s in legs),
            estimated=True,
            leg_distances_m=[d for d, _ in legs],
            leg_durations_s=[s for _, s in legs],
        )
