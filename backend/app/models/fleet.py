from datetime import datetime, time
from decimal import Decimal
from uuid import UUID

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Float,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    Time,
    UniqueConstraint,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, TimestampMixin, UUIDPkMixin
from app.domain import DriverStatus, FuelType, GeoSource, VehicleStatus, VehicleType
from app.models.columns import deleted_at, str_enum, workspace_fk


def coord_checks() -> tuple[CheckConstraint, ...]:
    """Fresh constraint objects per table (a Constraint can belong to only one table)."""
    return (
        CheckConstraint("lat IS NULL OR (lat BETWEEN -90 AND 90)", name="lat_range"),
        CheckConstraint("lng IS NULL OR (lng BETWEEN -180 AND 180)", name="lng_range"),
        CheckConstraint("(lat IS NULL) = (lng IS NULL)", name="lat_lng_together"),
    )


class Warehouse(UUIDPkMixin, TimestampMixin, Base):
    """A depot: where routes start and (by default) end."""

    __tablename__ = "warehouses"
    __table_args__ = (
        UniqueConstraint("workspace_id", "id", name="uq_warehouses_workspace_id_id"),
        *coord_checks(),
        Index(
            "uq_warehouses_default",
            "workspace_id",
            unique=True,
            postgresql_where=text("is_default AND deleted_at IS NULL"),
        ),
    )

    workspace_id: Mapped[UUID] = workspace_fk()
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    address: Mapped[str] = mapped_column(String(300), nullable=False)
    lat: Mapped[float | None] = mapped_column(Float)
    lng: Mapped[float | None] = mapped_column(Float)
    geocode_source: Mapped[GeoSource | None] = mapped_column(str_enum(GeoSource, "geo_source"))
    opens_at: Mapped[time | None] = mapped_column(Time)
    closes_at: Mapped[time | None] = mapped_column(Time)
    is_default: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    deleted_at: Mapped[datetime | None] = deleted_at()


class Driver(UUIDPkMixin, TimestampMixin, Base):
    __tablename__ = "drivers"
    # (workspace_id, id) is unique so vehicles can reference drivers *within* a tenant.
    __table_args__ = (
        UniqueConstraint("workspace_id", "id", name="uq_drivers_workspace_id_id"),
        # One driver record per member account in a workspace.
        Index(
            "uq_drivers_user",
            "workspace_id",
            "user_id",
            unique=True,
            postgresql_where=text("user_id IS NOT NULL AND deleted_at IS NULL"),
        ),
    )

    workspace_id: Mapped[UUID] = workspace_fk()
    # The member account (Driver role) that sees this driver's routes (Phase 7a).
    user_id: Mapped[UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    phone: Mapped[str | None] = mapped_column(String(32))
    status: Mapped[DriverStatus] = mapped_column(
        str_enum(DriverStatus, "driver_status"), nullable=False, default=DriverStatus.AVAILABLE
    )
    shift_start: Mapped[time | None] = mapped_column(Time)
    shift_end: Mapped[time | None] = mapped_column(Time)
    notes: Mapped[str | None] = mapped_column(Text)
    deleted_at: Mapped[datetime | None] = deleted_at()


class Vehicle(UUIDPkMixin, TimestampMixin, Base):
    __tablename__ = "vehicles"
    __table_args__ = (
        UniqueConstraint("workspace_id", "id", name="uq_vehicles_workspace_id_id"),
        # Composite FK: the database itself refuses a driver from another workspace.
        ForeignKeyConstraint(
            ["workspace_id", "driver_id"],
            ["drivers.workspace_id", "drivers.id"],
            name="fk_vehicles_driver_same_workspace",
        ),
        CheckConstraint("capacity_kg > 0", name="capacity_positive"),
        CheckConstraint("capacity_m3 IS NULL OR capacity_m3 > 0", name="volume_positive"),
        CheckConstraint("km_per_liter > 0", name="efficiency_positive"),
        CheckConstraint("max_stops IS NULL OR max_stops > 0", name="max_stops_positive"),
        CheckConstraint(
            "max_route_minutes IS NULL OR max_route_minutes > 0", name="max_route_positive"
        ),
        Index(
            "uq_vehicles_code",
            "workspace_id",
            "code",
            unique=True,
            postgresql_where=text("deleted_at IS NULL"),
        ),
    )

    workspace_id: Mapped[UUID] = workspace_fk()
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    code: Mapped[str] = mapped_column(String(32), nullable=False)
    plate_number: Mapped[str | None] = mapped_column(String(20))
    type: Mapped[VehicleType] = mapped_column(str_enum(VehicleType, "vehicle_type"), nullable=False)
    capacity_kg: Mapped[Decimal] = mapped_column(Numeric(10, 2), nullable=False)
    capacity_m3: Mapped[Decimal | None] = mapped_column(Numeric(8, 2))
    fuel_type: Mapped[FuelType] = mapped_column(
        str_enum(FuelType, "fuel_type"), nullable=False, default=FuelType.GASOLINE
    )
    km_per_liter: Mapped[Decimal] = mapped_column(Numeric(6, 2), nullable=False)
    status: Mapped[VehicleStatus] = mapped_column(
        str_enum(VehicleStatus, "vehicle_status"), nullable=False, default=VehicleStatus.AVAILABLE
    )
    max_stops: Mapped[int | None] = mapped_column(Integer)
    max_route_minutes: Mapped[int | None] = mapped_column(Integer)
    shift_start: Mapped[time | None] = mapped_column(Time)
    shift_end: Mapped[time | None] = mapped_column(Time)
    driver_id: Mapped[UUID | None] = mapped_column()
    deleted_at: Mapped[datetime | None] = deleted_at()
