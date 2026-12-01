import httpx
import pytest

from app.integrations.geocoding.base import ProviderError
from app.integrations.geocoding.nominatim import NominatimProvider

RESULTS = [
    {
        "display_name": "SM Megamall, EDSA, Mandaluyong",
        "lat": "14.5850",
        "lon": "121.0567",
        "place_rank": 30,
    },
    {"display_name": "EDSA, Mandaluyong", "lat": "14.58", "lon": "121.05", "place_rank": 26},
    {"display_name": "Wack-Wack, Mandaluyong", "lat": "14.59", "lon": "121.04", "place_rank": 20},
    {"display_name": "Mandaluyong", "lat": "14.57", "lon": "121.03", "place_rank": 16},
]


class FakeClock:
    def __init__(self) -> None:
        self.now = 100.0
        self.slept: list[float] = []

    def time(self) -> float:
        return self.now

    async def sleep(self, seconds: float) -> None:
        self.slept.append(seconds)
        self.now += seconds


def provider(handler: httpx.MockTransport, clock: FakeClock | None = None) -> NominatimProvider:
    clock = clock or FakeClock()
    return NominatimProvider(
        client=httpx.AsyncClient(transport=handler),
        base_url="https://nominatim.example",
        user_agent="RouteWise-test/0",
        clock=clock.time,
        sleep=clock.sleep,
    )


async def test_maps_place_rank_to_precision_and_confidence() -> None:
    seen: dict[str, str] = {}

    def handle(request: httpx.Request) -> httpx.Response:
        seen.update(request.url.params)
        seen["ua"] = request.headers["user-agent"]
        return httpx.Response(200, json=RESULTS)

    candidates = await provider(httpx.MockTransport(handle)).search("SM Megamall", "ph", 5)

    assert [c.precision for c in candidates] == ["address", "street", "area", "city"]
    assert candidates[0].lat == 14.585 and candidates[0].lng == 121.0567
    assert candidates[0].confidence >= 0.9 > candidates[3].confidence
    assert seen["countrycodes"] == "ph" and seen["format"] == "jsonv2" and seen["limit"] == "5"
    assert seen["ua"] == "RouteWise-test/0"


async def test_spaces_requests_at_least_one_second_apart() -> None:
    clock = FakeClock()
    p = provider(httpx.MockTransport(lambda r: httpx.Response(200, json=[])), clock)

    await p.search("a", "ph", 1)
    await p.search("b", "ph", 1)

    assert clock.slept and clock.slept[-1] == pytest.approx(1.0)


@pytest.mark.parametrize(("status", "transient"), [(429, False), (503, True)])
async def test_http_errors_become_provider_errors(status: int, transient: bool) -> None:
    p = provider(httpx.MockTransport(lambda r: httpx.Response(status)))

    with pytest.raises(ProviderError) as exc:
        await p.search("x", "ph", 1)
    assert exc.value.transient is transient
