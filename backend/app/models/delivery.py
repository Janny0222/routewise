from datetime import datetime
from decimal import Decimal
from uuid import UUID

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, CreatedAtMixin, TimestampMixin, UUIDPkMixin
from app.domain import DeliveryStatus, GeoSource, LocationStatus, Priority
from app.models.columns import deleted_at, str_enum, workspace_fk
from app.models.fleet import coord_checks


class Delivery(UUIDPkMixin, TimestampMixin, Base):
    __tablename__ = "deliveries"
    __table_args__ = (
        UniqueConstraint("workspace_id", "id", name="uq_deliveries_workspace_id_id"),
        *coord_checks(),
        CheckConstraint("weight_kg >= 0", name="weight_non_negative"),
        CheckConstraint("volume_m3 IS NULL OR volume_m3 >= 0", name="volume_non_negative"),
        CheckConstraint("service_minutes BETWEEN 0 AND 240", name="service_minutes_range"),
        CheckConstraint(
            "window_start IS NULL OR window_end IS NULL OR window_start < window_end",
            name="window_order",
        ),
        Index(
            "uq_deliveries_reference",
            "workspace_id",
            "reference",
            unique=True,
            postgresql_where=text("deleted_at IS NULL"),
        ),
        Index("ix_deliveries_workspace_status", "workspace_id", "status", "deleted_at"),
        Index("ix_deliveries_workspace_created", "workspace_id", "created_at"),
    )

    workspace_id: Mapped[UUID] = workspace_fk()
    reference: Mapped[str] = mapped_column(String(64), nullable=False)
    customer_name: Mapped[str] = mapped_column(String(120), nullable=False)
    address: Mapped[str] = mapped_column(String(300), nullable=False)
    lat: Mapped[float | None] = mapped_column(Float)
    lng: Mapped[float | None] = mapped_column(Float)
    location_status: Mapped[LocationStatus] = mapped_column(
        str_enum(LocationStatus, "location_status"), nullable=False, default=LocationStatus.PENDING
    )
    geocode_source: Mapped[GeoSource | None] = mapped_column(str_enum(GeoSource, "geo_source"))
    geocode_label: Mapped[str | None] = mapped_column(String(300))
    contact_phone: Mapped[str | None] = mapped_column(String(32))
    weight_kg: Mapped[Decimal] = mapped_column(Numeric(10, 2), nullable=False, default=Decimal("0"))
    volume_m3: Mapped[Decimal | None] = mapped_column(Numeric(8, 3))
    priority: Mapped[Priority] = mapped_column(
        str_enum(Priority, "priority"), nullable=False, default=Priority.NORMAL
    )
    window_start: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    window_end: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    service_minutes: Mapped[int] = mapped_column(Integer, nullable=False, default=5)
    notes: Mapped[str | None] = mapped_column(Text)
    status: Mapped[DeliveryStatus] = mapped_column(
        str_enum(DeliveryStatus, "delivery_status"), nullable=False, default=DeliveryStatus.PENDING
    )
    deleted_at: Mapped[datetime | None] = deleted_at()


class DeliveryStatusHistory(UUIDPkMixin, CreatedAtMixin, Base):
    """Append-only record of every status change."""

    __tablename__ = "delivery_status_history"
    __table_args__ = (Index("ix_delivery_history_delivery", "delivery_id", "created_at"),)

    workspace_id: Mapped[UUID] = workspace_fk()
    delivery_id: Mapped[UUID] = mapped_column(
        ForeignKey("deliveries.id", ondelete="CASCADE"), nullable=False
    )
    from_status: Mapped[DeliveryStatus | None] = mapped_column(
        str_enum(DeliveryStatus, "history_from_status")
    )
    to_status: Mapped[DeliveryStatus] = mapped_column(
        str_enum(DeliveryStatus, "history_to_status"), nullable=False
    )
    reason: Mapped[str | None] = mapped_column(String(300))
    actor_user_id: Mapped[UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
