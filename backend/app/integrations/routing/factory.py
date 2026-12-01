import httpx

from app.core.config import Settings
from app.integrations.routing.base import RoutingProvider
from app.integrations.routing.estimate import EstimateRouter
from app.integrations.routing.ors import OrsRouter


def build_router(settings: Settings) -> RoutingProvider:
    if settings.router == "estimate":
        return EstimateRouter()
    if settings.ors_api_key is None or not settings.ors_api_key.get_secret_value().strip():
        # Fail loudly at startup rather than quietly serving straight lines as roads.
        raise RuntimeError("ROUTER=ors needs ORS_API_KEY (your HeiGIT openrouteservice key).")
    return OrsRouter(
        client=httpx.AsyncClient(),
        base_url=settings.ors_base_url,
        api_key=settings.ors_api_key.get_secret_value(),
        profile=settings.ors_profile,
    )
