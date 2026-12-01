import json

import httpx
import pytest

from app.integrations.routing.base import LngLat, RoutingError
from app.integrations.routing.estimate import EstimateRouter
from app.integrations.routing.ors import OrsRouter

DEPOT = LngLat(121.0819, 14.5794)
MEGAMALL = LngLat(121.0567, 14.5850)
TRINOMA = LngLat(121.0336, 14.6531)


def ors(handler: httpx.MockTransport) -> OrsRouter:
    return OrsRouter(
        client=httpx.AsyncClient(transport=handler),
        base_url="https://api.heigit.example/openrouteservice",
        api_key="secret-key",
        profile="driving-car",
    )


async def test_ors_matrix_request_and_parsing() -> None:
    seen: dict[str, object] = {}

    def handle(request: httpx.Request) -> httpx.Response:
        seen["url"] = str(request.url)
        seen["auth"] = request.headers.get("authorization")
        seen["body"] = json.loads(request.content)
        return httpx.Response(
            200,
            json={
                "distances": [[0, 3120.4, None], [3301.6, 0, 9000], [None, 8800, 0]],
                "durations": [[0, 401.2, None], [420.9, 0, 1200], [None, 1100, 0]],
            },
        )

    matrix = await ors(httpx.MockTransport(handle)).matrix([DEPOT, MEGAMALL, TRINOMA])

    assert seen["url"] == "https://api.heigit.example/openrouteservice/v2/matrix/driving-car"
    assert seen["auth"] == "secret-key"
    assert seen["body"] == {
        "locations": [[121.0819, 14.5794], [121.0567, 14.585], [121.0336, 14.6531]],
        "metrics": ["distance", "duration"],
        "units": "m",
    }
    assert matrix.distances_m[0][1] == 3120
    assert matrix.durations_s[1][0] == 421
    # Unreachable pairs stay unknown — never 0.
    assert matrix.distances_m[0][2] is None and matrix.durations_s[2][0] is None
    assert matrix.estimated is False


async def test_ors_route_returns_road_geometry() -> None:
    def handle(request: httpx.Request) -> httpx.Response:
        assert request.url.path.endswith("/v2/directions/driving-car/geojson")
        # The live API answers 406 (code 2007) to this endpoint unless geo+json is accepted.
        assert "application/geo+json" in request.headers["accept"]
        assert json.loads(request.content) == {
            "coordinates": [[121.0819, 14.5794], [121.0567, 14.585]]
        }
        return httpx.Response(
            200,
            json={
                "type": "FeatureCollection",
                "features": [
                    {
                        "type": "Feature",
                        "geometry": {
                            "type": "LineString",
                            "coordinates": [
                                [121.0819, 14.5794],
                                [121.07, 14.58],
                                [121.0567, 14.585],
                            ],
                        },
                        "properties": {"summary": {"distance": 3120.4, "duration": 401.2}},
                    }
                ],
            },
        )

    route = await ors(httpx.MockTransport(handle)).route([DEPOT, MEGAMALL])

    assert route.coordinates[1] == (121.07, 14.58)
    assert (route.distance_m, route.duration_s, route.estimated) == (3120, 401, False)


# Bodies and headers below are what the hosted API actually returned (live probe,
# 2026-12-01). A wrong key and a used-up quota are both 403; only the body and the
# x-ratelimit-remaining header tell them apart.
@pytest.mark.parametrize(
    ("status", "body", "headers", "kind"),
    [
        (403, {"error": "Access to this API has been disallowed"}, {}, "auth"),
        (403, {"error": "Quota exceeded"}, {}, "quota"),
        (403, {"error": "x"}, {"x-ratelimit-remaining": "0"}, "quota"),
        (429, {"error": "x"}, {}, "rate_limited"),
        (503, {"error": "x"}, {}, "transient"),
        (
            404,
            {"error": {"code": 2010, "message": "Could not find routable point within a radius"}},
            {},
            "bad_request",
        ),
    ],
)
async def test_ors_errors_are_classified(
    status: int, body: dict[str, object], headers: dict[str, str], kind: str
) -> None:
    router = ors(httpx.MockTransport(lambda r: httpx.Response(status, json=body, headers=headers)))

    with pytest.raises(RoutingError) as exc:
        await router.matrix([DEPOT, MEGAMALL])
    assert exc.value.kind == kind


async def test_ors_rejects_a_malformed_matrix() -> None:
    router = ors(httpx.MockTransport(lambda r: httpx.Response(200, json={"distances": [[0]]})))

    with pytest.raises(RoutingError) as exc:
        await router.matrix([DEPOT, MEGAMALL])
    assert exc.value.kind == "invalid_response"


async def test_estimate_is_labeled_and_plausible() -> None:
    router = EstimateRouter()

    matrix = await router.matrix([DEPOT, MEGAMALL])
    route = await router.route([DEPOT, MEGAMALL, DEPOT])

    assert matrix.estimated is True and route.estimated is True
    # ~2.8 km straight line × 1.3 detour ≈ 3.6 km; at 30 km/h ≈ 7 minutes.
    assert 3300 < (matrix.distances_m[0][1] or 0) < 4000
    assert 380 < (matrix.durations_s[0][1] or 0) < 520
    assert matrix.distances_m[0][0] == 0
    assert route.coordinates == [DEPOT.as_tuple(), MEGAMALL.as_tuple(), DEPOT.as_tuple()]


def test_ors_without_a_key_fails_at_startup(settings: object) -> None:
    from app.core.config import Settings
    from app.integrations.routing.factory import build_router

    assert isinstance(settings, Settings)
    with pytest.raises(RuntimeError, match="ORS_API_KEY"):
        build_router(settings.model_copy(update={"router": "ors", "ors_api_key": None}))


def test_estimate_is_the_default_router(settings: object) -> None:
    from app.core.config import Settings
    from app.integrations.routing.factory import build_router

    assert isinstance(settings, Settings)
    assert build_router(settings).name == "estimate"


async def test_ors_unroutable_point_comes_back_as_null_pairs() -> None:
    # Live shape: a point no road reaches has null in its whole row and column,
    # including its own diagonal cell.
    body = {
        "distances": [[0.0, 3455.84, None], [3744.6, 0.0, None], [None, None, None]],
        "durations": [[0.0, 540.93, None], [592.8, 0.0, None], [None, None, None]],
    }
    router = ors(httpx.MockTransport(lambda r: httpx.Response(200, json=body)))

    matrix = await router.matrix([DEPOT, MEGAMALL, LngLat(119.0, 15.0)])

    assert matrix.distances_m[0] == [0, 3456, None]
    assert matrix.durations_s[2] == [None, None, None]
