import httpx

from app.core.config import Settings
from app.integrations.geocoding.base import GeocodingProvider
from app.integrations.geocoding.fixture import FixtureProvider
from app.integrations.geocoding.nominatim import NominatimProvider


def build_geocoder(settings: Settings) -> GeocodingProvider:
    if settings.geocoder == "fixture":
        return FixtureProvider()
    return NominatimProvider(
        client=httpx.AsyncClient(),
        base_url=settings.nominatim_url,
        user_agent=settings.nominatim_user_agent,
    )
