from datetime import datetime
from decimal import Decimal
from typing import Annotated, Literal, Self
from uuid import UUID

from pydantic import AwareDatetime, BaseModel, Field, StringConstraints, model_validator

from app.domain import DeliveryStatus, GeoSource, LocationStatus, Priority
from app.schemas.common import ORMModel, PatchModel
from app.schemas.fleet import Address, CoordinatesMixin, Lat, Lng, Name, Phone

Reference = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=64)]
Weight = Annotated[Decimal, Field(ge=0, max_digits=10, decimal_places=2)]
Volume = Annotated[Decimal, Field(ge=0, max_digits=8, decimal_places=3)]
ServiceMinutes = Annotated[int, Field(ge=0, le=240)]
Notes = Annotated[str, StringConstraints(max_length=1000)]


def _check_window(start: datetime | None, end: datetime | None) -> None:
    if start is not None and end is not None and start >= end:
        raise ValueError("The delivery window must end after it starts.")


class DeliveryIn(CoordinatesMixin):
    reference: Reference
    customer_name: Name
    address: Address
    contact_phone: Phone | None = None
    weight_kg: Weight = Decimal("0")
    volume_m3: Volume | None = None
    priority: Priority = Priority.NORMAL
    # AwareDatetime: times must carry an offset, so "09:00" can't silently mean UTC.
    window_start: AwareDatetime | None = None
    window_end: AwareDatetime | None = None
    service_minutes: ServiceMinutes = 5
    notes: Notes | None = None

    @model_validator(mode="after")
    def _window(self) -> Self:
        _check_window(self.window_start, self.window_end)
        return self


class DeliveryUpdate(CoordinatesMixin, PatchModel):
    NULLABLE = frozenset(
        {"lat", "lng", "contact_phone", "volume_m3", "window_start", "window_end", "notes"}
    )

    reference: Reference | None = None
    customer_name: Name | None = None
    address: Address | None = None
    contact_phone: Phone | None = None
    weight_kg: Weight | None = None
    volume_m3: Volume | None = None
    priority: Priority | None = None
    window_start: AwareDatetime | None = None
    window_end: AwareDatetime | None = None
    service_minutes: ServiceMinutes | None = None
    notes: Notes | None = None


class DeliveryOut(ORMModel):
    id: UUID
    reference: str
    customer_name: str
    address: str
    lat: float | None
    lng: float | None
    location_status: LocationStatus
    geocode_source: GeoSource | None
    geocode_label: str | None
    contact_phone: str | None
    weight_kg: Decimal
    volume_m3: Decimal | None
    priority: Priority
    window_start: datetime | None
    window_end: datetime | None
    service_minutes: int
    notes: str | None
    status: DeliveryStatus
    created_at: datetime
    updated_at: datetime


class LocationIn(BaseModel):
    lat: Lat
    lng: Lng
    label: Annotated[str, StringConstraints(strip_whitespace=True, max_length=300)] | None = None
    #: `manual` for a map pin; the provider name when a person picked a geocoder candidate.
    source: GeoSource = GeoSource.MANUAL


class CancelIn(BaseModel):
    reason: Annotated[str, StringConstraints(strip_whitespace=True, max_length=300)] | None = None


class StatusHistoryOut(ORMModel):
    from_status: DeliveryStatus | None
    to_status: DeliveryStatus
    reason: str | None
    created_at: datetime


class DeliverySummary(BaseModel):
    total: int
    by_status: dict[str, int]
    by_location_status: dict[str, int]


DeliverySort = Literal["-created_at", "created_at", "reference", "-priority", "customer_name"]
