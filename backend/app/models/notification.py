from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy import DateTime, ForeignKey, Index
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, CreatedAtMixin, UUIDPkMixin
from app.domain import NotificationType
from app.models.columns import str_enum, workspace_fk


class Notification(UUIDPkMixin, CreatedAtMixin, Base):
    """One in-app message for one member of one workspace (spec §notifications).

    `payload` is a display snapshot taken when the event happened, so later renames
    don't rewrite history; the frontend builds the wording from `type` + `payload`.
    """

    __tablename__ = "notifications"
    __table_args__ = (
        Index("ix_notifications_user_ws_read", "user_id", "workspace_id", "read_at"),
        Index("ix_notifications_user_ws_created", "user_id", "workspace_id", "created_at"),
    )

    workspace_id: Mapped[UUID] = workspace_fk()
    user_id: Mapped[UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    type: Mapped[NotificationType] = mapped_column(
        str_enum(NotificationType, "notification_type"), nullable=False
    )
    payload: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)
    read_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
