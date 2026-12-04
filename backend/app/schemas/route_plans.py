from datetime import date, datetime
from typing import Annotated, Any
from uuid import UUID

from pydantic import BaseModel, Field

from app.domain import (
    FailureReason,
    GeometrySource,
    JobStage,
    JobStatus,
    Objective,
    PlanStatus,
    RouteStatus,
    StopStatus,
)

PlanName = Annotated[str, Field(min_length=1, max_length=120)]
DeliveryIds = Annotated[list[UUID], Field(min_length=1, max_length=100)]
VehicleIds = Annotated[list[UUID], Field(min_length=1, max_length=20)]


class PlanIn(BaseModel):
    name: PlanName = "Route plan"
    warehouse_id: UUID
    delivery_ids: DeliveryIds  # in pick order — the baseline order
    vehicle_ids: VehicleIds
    allow_drops: bool = False
    #: The day the routes run (default: today in the workspace's time zone).
    plan_date: date | None = None
    objective: Objective = Objective.DISTANCE


class PlanPatch(BaseModel):
    name: PlanName | None = None
    warehouse_id: UUID | None = None
    delivery_ids: DeliveryIds | None = None
    vehicle_ids: VehicleIds | None = None
    allow_drops: bool | None = None
    plan_date: date | None = None
    objective: Objective | None = None


class JobOut(BaseModel):
    id: UUID
    route_plan_id: UUID
    status: JobStatus
    stage: JobStage | None
    error_code: str | None
    error_message: str | None
    time_limit_s: int | None
    created_at: datetime
    started_at: datetime | None
    finished_at: datetime | None


class PlanOut(BaseModel):
    id: UUID
    name: str
    warehouse_id: UUID
    allow_drops: bool
    objective: Objective
    status: PlanStatus
    delivery_ids: list[UUID]
    vehicle_ids: list[UUID]
    #: The queued/running job, if any (the planner resumes polling it after a reload).
    active_job: JobOut | None
    #: The most recent finished job (completed, failed or cancelled).
    last_job: JobOut | None
    plan_date: date | None
    published_at: datetime | None
    created_at: datetime
    updated_at: datetime
    #: Some outcomes on this plan's published routes were generated for the demo.
    sample: bool = False


class Assignment(BaseModel):
    vehicle_id: UUID
    driver_id: UUID


class PublishIn(BaseModel):
    #: Optional: the plan's own date is used; if sent, it must match it.
    plan_date: date | None = None
    assignments: Annotated[list[Assignment], Field(min_length=1, max_length=20)]


class AssignIn(BaseModel):
    driver_id: UUID


class StopOut(BaseModel):
    stop_id: UUID
    delivery_id: UUID
    reference: str
    seq: int
    leg_distance_m: int
    leg_duration_s: int
    load_after_kg: float
    planned_arrival: datetime | None
    window_start: datetime | None
    window_end: datetime | None
    lat: float
    lng: float
    status: StopStatus
    failure_reason: FailureReason | None
    note: str | None
    completed_at: datetime | None


class RouteOut(BaseModel):
    route_id: UUID
    vehicle_id: UUID
    vehicle_name: str
    capacity_kg: float
    distance_m: int
    drive_s: int
    service_s: int
    load_kg: float
    fuel_l: float
    cost_centavos: int
    geometry: dict[str, Any]
    geometry_source: GeometrySource
    driver_id: UUID | None
    driver_name: str | None
    status: RouteStatus
    started_at: datetime | None
    completed_at: datetime | None
    planned_start: datetime | None
    planned_end: datetime | None
    stops: list[StopOut]


class RouteSetOut(BaseModel):
    distance_m: int
    duration_s: int  # drive + service
    cost_centavos: int
    served: int
    routes: list[RouteOut]


class UnassignedOut(BaseModel):
    delivery_id: UUID
    reference: str
    reason_code: str
    detail: str | None


class Triple(BaseModel):
    """Baseline, optimized, and optimized − baseline (negative = less)."""

    baseline: int
    optimized: int
    delta: int


class ComparisonOut(BaseModel):
    distance_m: Triple
    duration_s: Triple
    cost_centavos: Triple
    served: Triple
    #: False when the two sides serve a different number of deliveries.
    like_for_like: bool


class ResultsOut(BaseModel):
    job_id: UUID
    #: True when the plan's selection changed after this result was computed.
    stale: bool
    solver_status: str | None
    time_limit_s: int | None
    wall_ms: int | None
    finished_at: datetime | None
    optimized: RouteSetOut
    baseline: RouteSetOut
    comparison: ComparisonOut
    unassigned: list[UnassignedOut]
    baseline_unassigned: list[UnassignedOut]
