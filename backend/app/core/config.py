"""Centralized, environment-driven configuration.

Every tunable lives here so nothing is hardcoded in services. Values come from
environment variables (or backend/.env), validated by Pydantic at startup: a bad
config fails fast instead of failing on the first request.
"""

from functools import lru_cache
from typing import Literal

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


def normalize_database_url(url: str) -> str:
    """Accept the plain URL Neon shows (`postgresql://…?sslmode=require`) and pin the
    psycopg 3 driver, so a pasted connection string works as is."""
    url = url.strip()
    for prefix in ("postgresql://", "postgres://"):
        if url.startswith(prefix):
            return "postgresql+psycopg://" + url[len(prefix) :]
    return url


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    env: Literal["development", "test", "production"] = "development"

    database_url: str = "postgresql+psycopg://routewise:routewise@localhost:55432/routewise"
    # Neon's pooled endpoint (PgBouncer, transaction mode) can't use server-side
    # prepared statements, so psycopg must not create them.
    db_disable_prepared: bool = False
    db_pool_size: int = Field(default=5, ge=1, le=20)

    jwt_secret: SecretStr = Field(min_length=32)
    access_token_ttl_min: int = Field(default=15, ge=1, le=60)
    refresh_token_ttl_days: int = Field(default=14, ge=1, le=90)
    # Two tabs refreshing at once present the same token; the loser gets a fresh
    # session instead of a theft alarm if it arrives within this window.
    refresh_reuse_grace_s: int = Field(default=30, ge=0, le=120)
    password_reset_ttl_min: int = Field(default=30, ge=5, le=240)
    invitation_ttl_days: int = Field(default=7, ge=1, le=30)

    # Application-level abuse limits (per client IP, or IP + email for login).
    login_attempts_per_min: int = Field(default=10, ge=1)
    registrations_per_min: int = Field(default=5, ge=1)
    password_resets_per_15min: int = Field(default=5, ge=1)

    cookie_secure: bool = True
    cors_origins: list[str] = []
    # Behind the Cloudflare Pages Function proxy: it overwrites the client-IP header and
    # sends X-Proxy-Secret. The header is trusted only when that secret matches, so a
    # client calling the backend directly cannot choose its own rate-limit bucket.
    trust_proxy: bool = False
    proxy_secret: SecretStr | None = None
    client_ip_header: str = "x-routewise-client-ip"
    frontend_url: str = "http://localhost:5173"

    mail_provider: Literal["console", "memory", "disabled"] = "console"

    # Geocoding (spec §H). Nominatim: max 1 req/s app-wide, identify the app, cache.
    geocoder: Literal["nominatim", "fixture"] = "nominatim"
    nominatim_url: str = "https://nominatim.openstreetmap.org"
    nominatim_user_agent: str = "RouteWise/0.1 (portfolio demo)"
    geocode_country: str = "ph"
    geocode_daily_budget: int = Field(default=500, ge=0)
    # Each workspace's share of the day, so one busy team can't use up everyone's lookups.
    geocode_workspace_daily_budget: int = Field(default=200, ge=0)
    geocode_cache_days: int = Field(default=30, ge=1, le=365)
    geocode_requests_per_min: int = Field(default=60, ge=1)

    # Road routing (spec §C, §D, §H). "estimate" = labeled straight-line stand-in;
    # "ors" = openrouteservice on api.heigit.org with your own key (server-side only).
    router: Literal["ors", "estimate"] = "estimate"
    ors_api_key: SecretStr | None = None
    ors_base_url: str = "https://api.heigit.org/openrouteservice"
    ors_profile: str = "driving-car"
    max_matrix_locations: int = Field(default=32, ge=2, le=58)  # 58² < 3,500 cells
    max_route_waypoints: int = Field(default=50, ge=2, le=50)
    # Optimization caps (architecture doc §A demo limits): 30 stops → ≤ 32 matrix points.
    max_stops_per_optimization: int = Field(default=30, ge=1, le=30)
    max_vehicles_per_optimization: int = Field(default=5, ge=1, le=20)
    # Background optimization worker (architecture doc §C). Off in tests, which drive
    # run_one_job directly.
    worker_enabled: bool = True
    solver_max_time_limit_s: int = Field(default=30, ge=1, le=120)
    job_lease_s: int = Field(default=60, ge=5)
    job_heartbeat_s: float = Field(default=10.0, gt=0)
    job_poll_s: float = Field(default=1.0, gt=0)
    routing_matrix_daily_budget: int = Field(default=250, ge=0)
    routing_matrix_workspace_daily_budget: int = Field(default=100, ge=0)
    routing_directions_daily_budget: int = Field(default=1000, ge=0)
    routing_directions_workspace_daily_budget: int = Field(default=400, ge=0)
    routing_cache_enabled: bool = True
    routing_cache_days: int = Field(default=30, ge=1, le=365)

    # One-click demo (Phase 8): sandboxes cloned from a MetroSwift template.
    demo_enabled: bool = True
    demo_per_hour: int = Field(default=3, ge=1)  # new sandboxes per client IP
    demo_ttl_days: int = Field(default=7, ge=1, le=30)
    demo_max_live: int = Field(default=100, ge=1)  # free-tier DB size guard; oldest recycled
    demo_global_per_hour: int = Field(default=30, ge=1)  # new sandboxes, all visitors together
    # A sandbox's share of the provider budgets: small, so a few visitors can't use up
    # the day for everyone (cached pairs from the template cost nothing).
    demo_routing_matrix_daily_budget: int = Field(default=10, ge=0)
    demo_routing_directions_daily_budget: int = Field(default=40, ge=0)
    demo_geocode_daily_budget: int = Field(default=20, ge=0)
    demo_solver_time_limit_s: int = Field(default=5, ge=1, le=30)
    # Row caps per workspace (keep the free-tier database from filling up).
    demo_max_deliveries: int = Field(default=300, ge=1)
    demo_max_plans: int = Field(default=40, ge=1)
    demo_max_vehicles: int = Field(default=20, ge=1)
    demo_max_drivers: int = Field(default=20, ge=1)
    demo_max_warehouses: int = Field(default=10, ge=1)
    demo_max_optimizations: int = Field(default=60, ge=1)  # per sandbox, cloned runs included
    demo_switches_per_hour: int = Field(default=60, ge=1)  # owner ⇄ driver, per sandbox
    max_deliveries_per_workspace: int = Field(default=5000, ge=1)
    max_plans_per_workspace: int = Field(default=2000, ge=1)  # created in the last 30 days
    max_vehicles_per_workspace: int = Field(default=200, ge=1)
    max_drivers_per_workspace: int = Field(default=200, ge=1)
    max_warehouses_per_workspace: int = Field(default=50, ge=1)
    max_optimizations_per_day: int = Field(default=200, ge=1)

    enable_docs: bool = True
    log_level: str = "INFO"
    log_json: bool = False

    @field_validator("database_url")
    @classmethod
    def _driver(cls, value: str) -> str:
        return normalize_database_url(value)

    @property
    def is_development(self) -> bool:
        return self.env == "development"


@lru_cache
def get_settings() -> Settings:
    return Settings()  # values come from the environment
