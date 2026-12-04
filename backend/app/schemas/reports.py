"""Reports and API usage (Phase 7c). Every figure comes from stored records."""

from datetime import date
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class _Ranged(BaseModel):
    model_config = ConfigDict(populate_by_name=True, serialize_by_alias=True)

    from_: date = Field(alias="from")
    to: date


class Count(BaseModel):
    key: str
    count: int


class DeliveryTotals(BaseModel):
    stops: int
    delivered: int
    failed: int
    pending: int


class OnTime(BaseModel):
    with_window: int
    on_time: int


class DeliveryDay(BaseModel):
    day: date
    delivered: int
    failed: int
    pending: int


class DeliveriesReport(_Ranged):
    totals: DeliveryTotals
    completion_rate: float | None
    on_time: OnTime
    by_day: list[DeliveryDay]
    failure_reasons: list[Count]
    #: Some counted outcomes were generated for the demo (stop source = sample).
    includes_sample: bool = False


class FleetRow(BaseModel):
    vehicle_id: UUID | None
    name: str
    routes: int
    completed_routes: int
    stops: int
    planned_distance_m: int
    planned_duration_s: int
    avg_load_pct: float | None
    estimated_cost_centavos: int


class FleetReport(_Ranged):
    vehicles: list[FleetRow]
    totals: FleetRow
    #: Some routes' outcomes (completed routes) were generated for the demo.
    includes_sample: bool = False


class Runs(BaseModel):
    total: int
    completed: int
    failed: int
    cancelled: int


class Savings(BaseModel):
    compared_runs: int
    skipped_runs: int
    distance_m: int
    duration_s: int
    cost_centavos: int


class OptimizationReport(_Ranged):
    runs: Runs
    avg_solve_ms: int | None
    failure_codes: list[Count]
    savings: Savings
    unassigned_reasons: list[Count]
    objectives: list[Count]


class UsageDay(BaseModel):
    day: date
    provider: str
    endpoint: str
    requests: int
    cache_hits: int
    errors: int
    rate_limited: int


class UsageToday(BaseModel):
    provider: str
    endpoint: str
    workspace_used: int
    workspace_budget: int
    global_used: int
    global_budget: int
    status: Literal["ok", "warning", "exhausted"]


class UsageOut(_Ranged):
    days: list[UsageDay]
    today: list[UsageToday]
