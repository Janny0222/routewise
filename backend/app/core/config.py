"""Centralized, environment-driven configuration.

Every tunable lives here so nothing is hardcoded in services. Values come from
environment variables (or backend/.env), validated by Pydantic at startup: a bad
config fails fast instead of failing on the first request.
"""

from functools import lru_cache
from typing import Literal

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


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

    enable_docs: bool = True
    log_level: str = "INFO"
    log_json: bool = False

    @property
    def is_development(self) -> bool:
        return self.env == "development"


@lru_cache
def get_settings() -> Settings:
    return Settings()  # values come from the environment
