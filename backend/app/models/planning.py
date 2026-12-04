"""Route plans, optimization jobs and their results (architecture doc §F, Phase 6).

Every table carries workspace_id, and references between tenant rows use composite
(workspace_id, id) foreign keys, so the database itself refuses a plan that points
at another workspace's depot, deliveries or vehicles.
"""

from datetime import date, datetime
from typing import Any
from uuid import UUID

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    PrimaryKeyConstraint,
    String,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, CreatedAtMixin, TimestampMixin, UUIDPkMixin
from app.domain import (
    FailureReason,
    GeometrySource,
    JobStage,
    JobStatus,
    Objective,
    PlanStatus,
    RouteKind,
    RouteStatus,
    StopSource,
    StopStatus,
)
from app.models.columns import str_enum, workspace_fk


def same_workspace(column: str, table: str, name: str) -> ForeignKeyConstraint:
    return ForeignKeyConstraint(
        ["workspace_id", column],
        [f"{table}.workspace_id", f"{table}.id"],
        name=name,
        ondelete="CASCADE",
    )


class RoutePlan(UUIDPkMixin, TimestampMixin, Base):
    __tablename__ = "route_plans"
    __table_args__ = (
        UniqueConstraint("workspace_id", "id", name="uq_route_plans_workspace_id_id"),
        same_workspace("warehouse_id", "warehouses", "fk_route_plans_depot_same_workspace"),
        Index("ix_route_plans_workspace_created", "workspace_id", "created_at"),
    )

    workspace_id: Mapped[UUID] = workspace_fk()
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    warehouse_id: Mapped[UUID] = mapped_column(nullable=False)
    allow_drops: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    objective: Mapped[Objective] = mapped_column(
        str_enum(Objective, "objective"),
        nullable=False,
        default=Objective.DISTANCE,
        server_default=Objective.DISTANCE.value,
    )
    status: Mapped[PlanStatus] = mapped_column(
        str_enum(PlanStatus, "plan_status"), nullable=False, default=PlanStatus.DRAFT
    )
    #: Bumped on every change to depot / deliveries / vehicles / drops, so a result
    #: computed from an older selection can be shown as stale.
    selection_version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    created_by: Mapped[UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    # Dispatch (Phase 7a). The published result is the plan's latest completed job at
    # publish time; its rows are immutable, so this pointer is the frozen version.
    plan_date: Mapped[date | None] = mapped_column(Date)
    published_job_id: Mapped[UUID | None] = mapped_column()
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    published_by: Mapped[UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))


class RoutePlanDelivery(Base):
    """Deliveries chosen for a plan; ``seq`` is the pick order (the baseline order)."""

    __tablename__ = "route_plan_deliveries"
    __table_args__ = (
        PrimaryKeyConstraint("route_plan_id", "delivery_id"),
        UniqueConstraint("route_plan_id", "seq", name="uq_route_plan_deliveries_seq"),
        same_workspace("route_plan_id", "route_plans", "fk_rpd_plan_same_workspace"),
        same_workspace("delivery_id", "deliveries", "fk_rpd_delivery_same_workspace"),
    )

    workspace_id: Mapped[UUID] = workspace_fk()
    route_plan_id: Mapped[UUID] = mapped_column(nullable=False)
    delivery_id: Mapped[UUID] = mapped_column(nullable=False)
    seq: Mapped[int] = mapped_column(Integer, nullable=False)


class RoutePlanVehicle(Base):
    __tablename__ = "route_plan_vehicles"
    __table_args__ = (
        PrimaryKeyConstraint("route_plan_id", "vehicle_id"),
        UniqueConstraint("route_plan_id", "seq", name="uq_route_plan_vehicles_seq"),
        same_workspace("route_plan_id", "route_plans", "fk_rpv_plan_same_workspace"),
        same_workspace("vehicle_id", "vehicles", "fk_rpv_vehicle_same_workspace"),
    )

    workspace_id: Mapped[UUID] = workspace_fk()
    route_plan_id: Mapped[UUID] = mapped_column(nullable=False)
    vehicle_id: Mapped[UUID] = mapped_column(nullable=False)
    seq: Mapped[int] = mapped_column(Integer, nullable=False)


class OptimizationJob(UUIDPkMixin, CreatedAtMixin, Base):
    __tablename__ = "optimization_jobs"
    __table_args__ = (
        UniqueConstraint("workspace_id", "id", name="uq_optimization_jobs_workspace_id_id"),
        UniqueConstraint("workspace_id", "idempotency_key", name="uq_jobs_idempotency_key"),
        same_workspace("route_plan_id", "route_plans", "fk_jobs_plan_same_workspace"),
        # One queued/processing job per plan, enforced by the database.
        Index(
            "uq_jobs_one_active_per_plan",
            "route_plan_id",
            unique=True,
            postgresql_where=text("status IN ('queued', 'processing')"),
        ),
        Index(
            "ix_jobs_queued",
            "status",
            "created_at",
            postgresql_where=text("status = 'queued'"),
        ),
        CheckConstraint("attempts >= 0", name="attempts_non_negative"),
    )

    workspace_id: Mapped[UUID] = workspace_fk()
    route_plan_id: Mapped[UUID] = mapped_column(nullable=False)
    plan_selection_version: Mapped[int] = mapped_column(Integer, nullable=False)
    idempotency_key: Mapped[str] = mapped_column(String(64), nullable=False)
    status: Mapped[JobStatus] = mapped_column(
        str_enum(JobStatus, "job_status"), nullable=False, default=JobStatus.QUEUED
    )
    stage: Mapped[JobStage | None] = mapped_column(str_enum(JobStage, "job_stage"))
    attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    lease_expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    cancel_requested: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    solver_params: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)
    solver_status: Mapped[str | None] = mapped_column(String(32))
    objective_value: Mapped[int | None] = mapped_column(BigInteger)
    wall_ms: Mapped[int | None] = mapped_column(Integer)
    error_code: Mapped[str | None] = mapped_column(String(64))
    error_detail: Mapped[str | None] = mapped_column(String(500))
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_by: Mapped[UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))


class OptimizedRoute(UUIDPkMixin, Base):
    """One vehicle's route in a job's result: ``optimized`` or the ``baseline``."""

    __tablename__ = "optimized_routes"
    __table_args__ = (
        UniqueConstraint("workspace_id", "id", name="uq_optimized_routes_workspace_id_id"),
        UniqueConstraint("job_id", "kind", "vehicle_id", name="uq_optimized_routes_vehicle"),
        same_workspace("job_id", "optimization_jobs", "fk_routes_job_same_workspace"),
        same_workspace("vehicle_id", "vehicles", "fk_routes_vehicle_same_workspace"),
        ForeignKeyConstraint(
            ["workspace_id", "driver_id"],
            ["drivers.workspace_id", "drivers.id"],
            name="fk_routes_driver_same_workspace",
        ),
        Index("ix_optimized_routes_driver", "driver_id"),
    )

    workspace_id: Mapped[UUID] = workspace_fk()
    job_id: Mapped[UUID] = mapped_column(nullable=False, index=True)
    vehicle_id: Mapped[UUID] = mapped_column(nullable=False)
    kind: Mapped[RouteKind] = mapped_column(str_enum(RouteKind, "route_kind"), nullable=False)
    seq: Mapped[int] = mapped_column(Integer, nullable=False)  # vehicle order in the plan
    distance_m: Mapped[int] = mapped_column(Integer, nullable=False)
    drive_s: Mapped[int] = mapped_column(Integer, nullable=False)
    service_s: Mapped[int] = mapped_column(Integer, nullable=False)
    load_g: Mapped[int] = mapped_column(BigInteger, nullable=False)
    fuel_ml: Mapped[int] = mapped_column(Integer, nullable=False)
    cost_centavos: Mapped[int] = mapped_column(BigInteger, nullable=False)
    geometry: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    geometry_source: Mapped[GeometrySource] = mapped_column(
        str_enum(GeometrySource, "geometry_source"), nullable=False
    )
    driver_id: Mapped[UUID | None] = mapped_column()
    status: Mapped[RouteStatus] = mapped_column(
        str_enum(RouteStatus, "route_status"),
        nullable=False,
        default=RouteStatus.NOT_STARTED,
        server_default=RouteStatus.NOT_STARTED.value,
    )
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    #: Planned depot departure and return (Phase 7b; null for older results).
    planned_start: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    planned_end: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class RouteStop(UUIDPkMixin, Base):
    __tablename__ = "route_stops"
    __table_args__ = (
        UniqueConstraint("route_id", "seq", name="uq_route_stops_seq"),
        same_workspace("route_id", "optimized_routes", "fk_stops_route_same_workspace"),
        same_workspace("delivery_id", "deliveries", "fk_stops_delivery_same_workspace"),
    )

    workspace_id: Mapped[UUID] = workspace_fk()
    route_id: Mapped[UUID] = mapped_column(nullable=False, index=True)
    delivery_id: Mapped[UUID] = mapped_column(nullable=False)
    seq: Mapped[int] = mapped_column(Integer, nullable=False)
    leg_distance_m: Mapped[int] = mapped_column(Integer, nullable=False)
    leg_duration_s: Mapped[int] = mapped_column(Integer, nullable=False)
    load_after_g: Mapped[int] = mapped_column(BigInteger, nullable=False)
    #: Planned arrival (= start of service) from road travel times; not a live ETA.
    planned_arrival: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    status: Mapped[StopStatus] = mapped_column(
        str_enum(StopStatus, "stop_status"),
        nullable=False,
        default=StopStatus.PENDING,
        server_default=StopStatus.PENDING.value,
    )
    failure_reason: Mapped[FailureReason | None] = mapped_column(
        str_enum(FailureReason, "failure_reason")
    )
    note: Mapped[str | None] = mapped_column(String(300))
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    completed_by: Mapped[UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    #: `sample` marks demo history outcomes, so every view that counts them can say so.
    source: Mapped[StopSource] = mapped_column(
        str_enum(StopSource, "stop_source"),
        nullable=False,
        default=StopSource.DRIVER,
        server_default=StopSource.DRIVER.value,
    )


class UnassignedDelivery(Base):
    """A delivery left off a result (optimized or baseline), always with a reason."""

    __tablename__ = "unassigned_deliveries"
    __table_args__ = (
        PrimaryKeyConstraint("job_id", "kind", "delivery_id"),
        same_workspace("job_id", "optimization_jobs", "fk_unassigned_job_same_workspace"),
        same_workspace("delivery_id", "deliveries", "fk_unassigned_delivery_same_workspace"),
    )

    workspace_id: Mapped[UUID] = workspace_fk()
    job_id: Mapped[UUID] = mapped_column(nullable=False)
    kind: Mapped[RouteKind] = mapped_column(str_enum(RouteKind, "route_kind"), nullable=False)
    delivery_id: Mapped[UUID] = mapped_column(nullable=False)
    reason_code: Mapped[str] = mapped_column(String(48), nullable=False)
    detail: Mapped[str | None] = mapped_column(String(300))
