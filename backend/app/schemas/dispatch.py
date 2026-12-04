from datetime import date, datetime
from typing import Annotated, Any, Literal, Self
from uuid import UUID

from pydantic import BaseModel, StringConstraints, model_validator

from app.domain import FailureReason, GeometrySource, RouteStatus, StopStatus


class DepotOut(BaseModel):
    name: str
    lat: float
    lng: float


class DriverStopOut(BaseModel):
    stop_id: UUID
    seq: int
    delivery_id: UUID
    reference: str
    customer_name: str
    address: str
    contact_phone: str | None
    weight_kg: float
    lat: float
    lng: float
    status: StopStatus
    failure_reason: FailureReason | None
    note: str | None
    completed_at: datetime | None
    #: From road travel times, no live traffic.
    planned_arrival: datetime | None
    window_start: datetime | None
    window_end: datetime | None


class DriverRouteOut(BaseModel):
    route_id: UUID
    plan_id: UUID
    plan_name: str
    plan_date: date | None
    vehicle_name: str
    driver_name: str | None
    status: RouteStatus
    started_at: datetime | None
    completed_at: datetime | None
    planned_start: datetime | None
    planned_end: datetime | None
    distance_m: int
    drive_s: int
    service_s: int
    geometry: dict[str, Any]
    geometry_source: GeometrySource
    depot: DepotOut
    stops: list[DriverStopOut]
    #: Some outcomes on this route were generated for the demo.
    sample: bool = False


class StopStatusIn(BaseModel):
    status: Literal["delivered", "failed"]
    reason: FailureReason | None = None
    note: Annotated[str, StringConstraints(strip_whitespace=True, max_length=300)] | None = None

    @model_validator(mode="after")
    def reason_rules(self) -> Self:
        if self.status == "failed" and self.reason is None:
            raise ValueError("Pick a reason for the failed delivery.")
        if self.reason == FailureReason.OTHER and not self.note:
            raise ValueError("Add a note when the reason is Other.")
        if self.status == "delivered" and self.reason is not None:
            raise ValueError("A delivered stop has no failure reason.")
        return self
