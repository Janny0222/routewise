"""openrouteservice, hosted by HeiGIT at api.heigit.org (spec §C, §H).

Endpoints (ORS v2): POST {base}/v2/matrix/{profile} and
POST {base}/v2/directions/{profile}/geojson, coordinates in [lng, lat].
The key is personal and must stay server-side (HeiGIT FAQ).
Hosted limits: 3,500 matrix cells per request, 50 waypoints per route.
"""

from typing import Any

import httpx

from app.integrations.routing.base import LngLat, Matrix, RouteGeometry, RoutingError


def _int_or_none(value: Any) -> int | None:
    return None if value is None else int(round(float(value)))


def _error_message(response: httpx.Response) -> str:
    """ORS's own error text (e.g. code 2010 "Could not find routable point"), for logs."""
    try:
        error = response.json().get("error")
    except ValueError:
        return response.text[:200]
    if isinstance(error, dict):
        return f"{error.get('code')} {error.get('message')}"[:200]
    return str(error)[:200]


class OrsRouter:
    name = "ors"
    estimated = False

    def __init__(
        self, client: httpx.AsyncClient, base_url: str, api_key: str, profile: str
    ) -> None:
        self._client = client
        self._base = base_url.rstrip("/")
        self._key = api_key
        self._profile = profile

    async def _post(self, path: str, body: dict[str, Any], accept: str = "application/json") -> Any:
        try:
            response = await self._client.post(
                f"{self._base}{path}",
                json=body,
                headers={"Authorization": self._key, "Accept": accept},
                timeout=15.0,
            )
        except httpx.TimeoutException as exc:
            raise RoutingError("openrouteservice timed out", "transient") from exc
        except httpx.HTTPError as exc:
            raise RoutingError("openrouteservice unreachable", "transient") from exc

        if response.status_code == 403:
            # Both a used-up daily quota and a wrong/revoked key are 403 (verified
            # live: a bad key says "Access to this API has been disallowed").
            remaining = response.headers.get("x-ratelimit-remaining")
            if remaining == "0" or "quota" in response.text.lower():
                raise RoutingError("openrouteservice daily quota reached", "quota")
            raise RoutingError("openrouteservice refused the API key", "auth")
        if response.status_code == 429:  # per-minute limit
            raise RoutingError("openrouteservice rate limit", "rate_limited")
        if response.status_code >= 500:
            raise RoutingError(f"openrouteservice error {response.status_code}", "transient")
        if response.status_code != 200:
            raise RoutingError(
                f"openrouteservice rejected the request ({response.status_code}): "
                f"{_error_message(response)}",
                "bad_request",
            )
        return response.json()

    async def matrix(self, points: list[LngLat]) -> Matrix:
        data = await self._post(
            f"/v2/matrix/{self._profile}",
            {
                "locations": [list(p.as_tuple()) for p in points],
                "metrics": ["distance", "duration"],
                "units": "m",
            },
        )
        n = len(points)
        try:
            distances = [[_int_or_none(v) for v in row] for row in data["distances"]]
            durations = [[_int_or_none(v) for v in row] for row in data["durations"]]
        except (KeyError, TypeError, ValueError) as exc:
            raise RoutingError("openrouteservice matrix was malformed", "invalid_response") from exc
        square = len(distances) == n and len(durations) == n
        if not square or any(len(r) != n for r in distances + durations):
            raise RoutingError("openrouteservice matrix had the wrong size", "invalid_response")
        return Matrix(distances_m=distances, durations_s=durations, estimated=False)

    async def route(self, waypoints: list[LngLat]) -> RouteGeometry:
        data = await self._post(
            f"/v2/directions/{self._profile}/geojson",
            {"coordinates": [list(p.as_tuple()) for p in waypoints]},
            # The /geojson endpoint answers 406 unless geo+json is acceptable (verified live).
            accept="application/geo+json, application/json",
        )
        try:
            feature = data["features"][0]
            coords = [(float(c[0]), float(c[1])) for c in feature["geometry"]["coordinates"]]
            props = feature["properties"]
            summary = props.get("summary", {})
            segments = props.get("segments", [])
            return RouteGeometry(
                coordinates=coords,
                distance_m=_int_or_none(summary.get("distance", 0)) or 0,
                duration_s=_int_or_none(summary.get("duration", 0)) or 0,
                estimated=False,
                leg_distances_m=[_int_or_none(s.get("distance", 0)) or 0 for s in segments],
                leg_durations_s=[_int_or_none(s.get("duration", 0)) or 0 for s in segments],
            )
        except (KeyError, IndexError, TypeError, ValueError) as exc:
            raise RoutingError("openrouteservice route was malformed", "invalid_response") from exc
