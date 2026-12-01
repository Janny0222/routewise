"""OpenStreetMap Nominatim (public OSMF instance by default).

Usage policy (operations.osmfoundation.org/policies/nominatim): at most 1 request per
second for the whole application, an identifying User-Agent, cache results, no heavy
bulk use. The throttle below is process-wide; RouteWise runs one backend process.
"""

import asyncio
import time
from collections.abc import Awaitable, Callable
from typing import Any

import httpx

from app.integrations.geocoding.base import GeocodeCandidate, Precision, ProviderError

_MIN_INTERVAL_S = 1.0
_lock = asyncio.Lock()
_last_call = 0.0


def _precision(place_rank: int) -> tuple[Precision, float]:
    """Nominatim's place_rank → how specific the match is (and our confidence)."""
    if place_rank >= 28:  # house, building, POI
        return "address", 0.95
    if place_rank >= 26:  # street
        return "street", 0.8
    if place_rank >= 17:  # neighbourhood, barangay, village
        return "area", 0.5
    return "city", 0.25


class NominatimProvider:
    name = "nominatim"

    def __init__(
        self,
        client: httpx.AsyncClient,
        base_url: str,
        user_agent: str,
        clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
    ) -> None:
        self._client = client
        self._base_url = base_url.rstrip("/")
        self._user_agent = user_agent
        self._clock = clock
        self._sleep = sleep

    async def _throttle(self) -> None:
        global _last_call
        wait = _last_call + _MIN_INTERVAL_S - self._clock()
        if wait > 0:
            await self._sleep(wait)
        _last_call = self._clock()

    async def search(self, query: str, country: str, limit: int) -> list[GeocodeCandidate]:
        async with _lock:
            await self._throttle()
            try:
                response = await self._client.get(
                    f"{self._base_url}/search",
                    params={
                        "q": query,
                        "format": "jsonv2",
                        "countrycodes": country,
                        "limit": limit,
                    },
                    headers={"User-Agent": self._user_agent, "Accept-Language": "en"},
                    timeout=8.0,
                )
            except httpx.TimeoutException as exc:
                raise ProviderError("Nominatim timed out", transient=True) from exc
            except httpx.HTTPError as exc:
                raise ProviderError("Nominatim unreachable", transient=True) from exc

        if response.status_code in (403, 429):
            raise ProviderError("Nominatim rate limit", transient=False, rate_limited=True)
        if response.status_code >= 500:
            raise ProviderError(f"Nominatim error {response.status_code}", transient=True)
        if response.status_code != 200:
            raise ProviderError(f"Nominatim error {response.status_code}", transient=False)

        candidates = []
        for item in response.json():
            candidate = _parse(item)
            if candidate:
                candidates.append(candidate)
        return candidates


def _parse(item: dict[str, Any]) -> GeocodeCandidate | None:
    try:
        lat, lng = float(item["lat"]), float(item["lon"])
    except (KeyError, TypeError, ValueError):
        return None
    if not (-90 <= lat <= 90 and -180 <= lng <= 180):
        return None
    precision, confidence = _precision(int(item.get("place_rank", 0)))
    return GeocodeCandidate(
        label=str(item.get("display_name", ""))[:300],
        lat=lat,
        lng=lng,
        confidence=confidence,
        precision=precision,
        provider="nominatim",
    )
