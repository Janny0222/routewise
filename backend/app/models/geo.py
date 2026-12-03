from datetime import date, datetime
from typing import Any
from uuid import UUID

from sqlalchemy import Date, DateTime, ForeignKey, Integer, String, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, UUIDPkMixin


class GeocodingCache(Base):
    """Provider results keyed by a hash of the normalized query. Not tenant data:
    it holds only address strings and coordinates, shared to save provider calls."""

    __tablename__ = "geocoding_cache"

    provider: Mapped[str] = mapped_column(String(32), primary_key=True)
    query_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    normalized_query: Mapped[str] = mapped_column(String(400), nullable=False)
    results: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, nullable=False)
    fetched_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class ApiUsageDaily(UUIDPkMixin, Base):
    """Per-day counters of external provider calls (our own accounting; it may not
    match how a provider counts)."""

    __tablename__ = "api_usage_daily"
    __table_args__ = (
        UniqueConstraint(
            "workspace_id",
            "provider",
            "endpoint",
            "day",
            name="uq_api_usage_daily_key",
            postgresql_nulls_not_distinct=True,
        ),
    )

    workspace_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("workspaces.id", ondelete="CASCADE"), index=True
    )
    provider: Mapped[str] = mapped_column(String(32), nullable=False)
    endpoint: Mapped[str] = mapped_column(String(32), nullable=False)
    day: Mapped[date] = mapped_column(Date, nullable=False)
    requests: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    cache_hits: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    errors: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    rate_limited: Mapped[int] = mapped_column(Integer, nullable=False, default=0)


class RoutingPairCache(Base):
    """One origin→destination pair from a road matrix. Pairs (not whole matrices) are
    cached so any later set of stops reuses what's already known. `None` distance means
    no road connects the pair — also worth remembering."""

    __tablename__ = "routing_pair_cache"

    provider: Mapped[str] = mapped_column(String(32), primary_key=True)
    profile: Mapped[str] = mapped_column(String(32), primary_key=True)
    origin_key: Mapped[str] = mapped_column(String(32), primary_key=True)
    dest_key: Mapped[str] = mapped_column(String(32), primary_key=True)
    distance_m: Mapped[int | None] = mapped_column(Integer)
    duration_s: Mapped[int | None] = mapped_column(Integer)
    fetched_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class RoutingRouteCache(Base):
    """A road route for one exact waypoint sequence (directions). Same stops in another
    order are a different route, so the key is the ordered sequence."""

    __tablename__ = "routing_route_cache"

    provider: Mapped[str] = mapped_column(String(32), primary_key=True)
    profile: Mapped[str] = mapped_column(String(32), primary_key=True)
    #: sha256 of the ordered waypoint keys.
    waypoints_key: Mapped[str] = mapped_column(String(64), primary_key=True)
    distance_m: Mapped[int] = mapped_column(Integer, nullable=False)
    duration_s: Mapped[int] = mapped_column(Integer, nullable=False)
    coordinates: Mapped[list[list[float]]] = mapped_column(JSONB, nullable=False)
    leg_distances_m: Mapped[list[int]] = mapped_column(JSONB, nullable=False)
    leg_durations_s: Mapped[list[int]] = mapped_column(JSONB, nullable=False)
    fetched_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
