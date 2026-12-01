"""The geocoding contract every provider implements (spec §C, provider abstraction)."""

from dataclasses import asdict, dataclass
from typing import Any, Literal, Protocol

Precision = Literal["address", "street", "area", "city"]


@dataclass(frozen=True)
class GeocodeCandidate:
    label: str
    lat: float
    lng: float
    #: 0..1, our own estimate from the provider's match level — not a provider score.
    confidence: float
    precision: Precision
    provider: str

    @property
    def confident(self) -> bool:
        """Precise enough to place a delivery without a person checking it."""
        return self.precision in ("address", "street") and self.confidence >= 0.8

    def to_json(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_json(cls, data: dict[str, Any]) -> "GeocodeCandidate":
        return cls(**data)


class ProviderError(Exception):
    def __init__(self, message: str, *, transient: bool, rate_limited: bool = False) -> None:
        super().__init__(message)
        self.transient = transient
        self.rate_limited = rate_limited


class GeocodingProvider(Protocol):
    name: str

    async def search(self, query: str, country: str, limit: int) -> list[GeocodeCandidate]: ...
