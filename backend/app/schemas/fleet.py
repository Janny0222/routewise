from datetime import datetime, time
from decimal import Decimal
from typing import Annotated, Self
from uuid import UUID

from pydantic import BaseModel, Field, StringConstraints, model_validator

from app.domain import DriverStatus, FuelType, GeoSource, VehicleStatus, VehicleType
from app.schemas.common import ORMModel, PatchModel

Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]
Address = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=300)]
Phone = Annotated[str, StringConstraints(strip_whitespace=True, max_length=32)]
Code = Annotated[
    str, StringConstraints(strip_whitespace=True, to_upper=True, min_length=1, max_length=32)
]
Plate = Annotated[str, StringConstraints(strip_whitespace=True, to_upper=True, max_length=20)]
Lat = Annotated[float, Field(ge=-90, le=90)]
Lng = Annotated[float, Field(ge=-180, le=180)]
PositiveMoney = Annotated[Decimal, Field(gt=0, max_digits=10, decimal_places=2)]


class CoordinatesMixin(BaseModel):
    lat: Lat | None = None
    lng: Lng | None = None

    @model_validator(mode="after")
    def _both_or_neither(self) -> Self:
        if (self.lat is None) != (self.lng is None):
            raise ValueError("Give both latitude and longitude, or neither.")
        return self


# --- warehouses --------------------------------------------------------------------


class WarehouseIn(CoordinatesMixin):
    name: Name
    address: Address
    opens_at: time | None = None
    closes_at: time | None = None


class WarehouseUpdate(CoordinatesMixin, PatchModel):
    NULLABLE = frozenset({"lat", "lng", "opens_at", "closes_at"})

    name: Name | None = None
    address: Address | None = None
    opens_at: time | None = None
    closes_at: time | None = None


class WarehouseOut(ORMModel):
    id: UUID
    name: str
    address: str
    lat: float | None
    lng: float | None
    geocode_source: GeoSource | None
    opens_at: time | None
    closes_at: time | None
    is_default: bool
    created_at: datetime


# --- drivers -----------------------------------------------------------------------


class DriverIn(BaseModel):
    name: Name
    #: The member account (Driver role) that will see this driver's routes.
    user_id: UUID | None = None
    phone: Phone | None = None
    status: DriverStatus = DriverStatus.AVAILABLE
    shift_start: time | None = None
    shift_end: time | None = None
    notes: Annotated[str, StringConstraints(max_length=1000)] | None = None


class DriverUpdate(PatchModel):
    NULLABLE = frozenset({"phone", "shift_start", "shift_end", "notes", "user_id"})

    name: Name | None = None
    user_id: UUID | None = None
    phone: Phone | None = None
    status: DriverStatus | None = None
    shift_start: time | None = None
    shift_end: time | None = None
    notes: Annotated[str, StringConstraints(max_length=1000)] | None = None


class DriverOut(ORMModel):
    id: UUID
    name: str
    user_id: UUID | None
    phone: str | None
    status: DriverStatus
    shift_start: time | None
    shift_end: time | None
    notes: str | None
    created_at: datetime


# --- vehicles ----------------------------------------------------------------------


class VehicleIn(BaseModel):
    name: Name
    code: Code
    plate_number: Plate | None = None
    type: VehicleType
    capacity_kg: PositiveMoney
    capacity_m3: Annotated[Decimal, Field(gt=0, max_digits=8, decimal_places=2)] | None = None
    fuel_type: FuelType = FuelType.GASOLINE
    km_per_liter: Annotated[Decimal, Field(gt=0, max_digits=6, decimal_places=2)]
    status: VehicleStatus = VehicleStatus.AVAILABLE
    max_stops: Annotated[int, Field(gt=0, le=200)] | None = None
    max_route_minutes: Annotated[int, Field(gt=0, le=1440)] | None = None
    shift_start: time | None = None
    shift_end: time | None = None
    driver_id: UUID | None = None


class VehicleUpdate(PatchModel):
    NULLABLE = frozenset(
        {
            "plate_number",
            "capacity_m3",
            "max_stops",
            "max_route_minutes",
            "shift_start",
            "shift_end",
            "driver_id",
        }
    )

    name: Name | None = None
    code: Code | None = None
    plate_number: Plate | None = None
    type: VehicleType | None = None
    capacity_kg: PositiveMoney | None = None
    capacity_m3: Annotated[Decimal, Field(gt=0, max_digits=8, decimal_places=2)] | None = None
    fuel_type: FuelType | None = None
    km_per_liter: Annotated[Decimal, Field(gt=0, max_digits=6, decimal_places=2)] | None = None
    status: VehicleStatus | None = None
    max_stops: Annotated[int, Field(gt=0, le=200)] | None = None
    max_route_minutes: Annotated[int, Field(gt=0, le=1440)] | None = None
    shift_start: time | None = None
    shift_end: time | None = None
    driver_id: UUID | None = None


class VehicleOut(ORMModel):
    id: UUID
    name: str
    code: str
    plate_number: str | None
    type: VehicleType
    capacity_kg: Decimal
    capacity_m3: Decimal | None
    fuel_type: FuelType
    km_per_liter: Decimal
    status: VehicleStatus
    max_stops: int | None
    max_route_minutes: int | None
    shift_start: time | None
    shift_end: time | None
    driver_id: UUID | None
    created_at: datetime
