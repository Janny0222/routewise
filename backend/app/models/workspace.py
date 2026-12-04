from datetime import datetime
from decimal import Decimal
from uuid import UUID

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    Enum,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import CITEXT
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, CreatedAtMixin, TimestampMixin, UUIDPkMixin
from app.permissions import Role

workspace_role = Enum(
    Role,
    name="workspace_role",
    values_callable=lambda roles: [r.value for r in roles],
)


class Workspace(UUIDPkMixin, TimestampMixin, Base):
    __tablename__ = "workspaces"

    name: Mapped[str] = mapped_column(String(80), nullable=False)
    slug: Mapped[str] = mapped_column(String(100), unique=True, nullable=False)
    timezone: Mapped[str] = mapped_column(String(64), nullable=False, default="Asia/Manila")
    currency: Mapped[str] = mapped_column(String(3), nullable=False, default="PHP")
    distance_unit: Mapped[str] = mapped_column(String(2), nullable=False, default="km")
    created_by: Mapped[UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # One-click demo: a sandbox expires and is purged; the template (built from the
    # seed version below) is never visible to anyone and is only cloned when ready.
    demo_expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    demo_template_version: Mapped[int | None] = mapped_column(Integer)
    demo_ready_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class WorkspaceMember(Base):
    __tablename__ = "workspace_members"

    workspace_id: Mapped[UUID] = mapped_column(
        ForeignKey("workspaces.id", ondelete="CASCADE"), primary_key=True
    )
    user_id: Mapped[UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), primary_key=True, index=True
    )
    role: Mapped[Role] = mapped_column(workspace_role, nullable=False)
    joined_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class WorkspaceInvitation(UUIDPkMixin, CreatedAtMixin, Base):
    __tablename__ = "workspace_invitations"
    __table_args__ = (
        # At most one *pending* invitation per email per workspace.
        Index(
            "uq_workspace_invitations_pending",
            "workspace_id",
            "email",
            unique=True,
            postgresql_where=text("accepted_at IS NULL AND revoked_at IS NULL"),
        ),
    )

    workspace_id: Mapped[UUID] = mapped_column(
        ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False
    )
    email: Mapped[str] = mapped_column(CITEXT, nullable=False)
    role: Mapped[Role] = mapped_column(workspace_role, nullable=False)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    invited_by: Mapped[UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    accepted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class WorkspaceSettings(TimestampMixin, Base):
    __tablename__ = "workspace_settings"
    __table_args__ = (
        CheckConstraint("solver_time_limit_s BETWEEN 1 AND 60", name="solver_time_limit"),
        CheckConstraint(
            "fuel_price_per_l >= 0 AND driver_hourly_cost >= 0 AND maint_cost_per_km >= 0",
            name="non_negative_costs",
        ),
    )

    workspace_id: Mapped[UUID] = mapped_column(
        ForeignKey("workspaces.id", ondelete="CASCADE"), primary_key=True
    )
    fuel_price_per_l: Mapped[Decimal] = mapped_column(
        Numeric(10, 2), nullable=False, default=Decimal("62.50")
    )
    driver_hourly_cost: Mapped[Decimal] = mapped_column(
        Numeric(10, 2), nullable=False, default=Decimal("100.00")
    )
    maint_cost_per_km: Mapped[Decimal] = mapped_column(
        Numeric(10, 2), nullable=False, default=Decimal("0.00")
    )
    solver_time_limit_s: Mapped[int] = mapped_column(Integer, nullable=False, default=10)
    allow_drops_default: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
