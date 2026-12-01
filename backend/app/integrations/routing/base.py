"""The routing contract every provider implements (spec §C, provider abstraction).

Units are integer meters and seconds (the optimizer works on integers). A pair no
road connects is `None` — never 0, never a guess.
"""

from dataclasses import dataclass, field
from typing import Literal, Protocol

ErrorKind = Literal["auth", "quota", "rate_limited", "transient", "invalid_response", "bad_request"]


@dataclass(frozen=True)
class LngLat:
    lng: float
    lat: float

    def as_tuple(self) -> tuple[float, float]:
        return (self.lng, self.lat)

    def key(self) -> str:
        """Cache key: 5 decimals ≈ 1 m, so the same pin always hits the same row."""
        return f"{self.lng:.5f},{self.lat:.5f}"


@dataclass(frozen=True)
class Matrix:
    distances_m: list[list[int | None]]
    durations_s: list[list[int | None]]
    #: True when produced by the straight-line estimator, not a road network.
    estimated: bool


@dataclass(frozen=True)
class RouteGeometry:
    coordinates: list[tuple[float, float]]  # [lng, lat] (GeoJSON order)
    distance_m: int
    duration_s: int
    estimated: bool
    leg_distances_m: list[int] = field(default_factory=list)
    leg_durations_s: list[int] = field(default_factory=list)


class RoutingError(Exception):
    def __init__(self, message: str, kind: ErrorKind) -> None:
        super().__init__(message)
        self.kind = kind

    @property
    def transient(self) -> bool:
        return self.kind == "transient"


class RoutingProvider(Protocol):
    name: str
    #: True when results are straight-line estimates (UI must say so).
    estimated: bool

    async def matrix(self, points: list[LngLat]) -> Matrix: ...

    async def route(self, waypoints: list[LngLat]) -> RouteGeometry: ...
