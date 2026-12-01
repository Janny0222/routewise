"""Reusable column builders for tenant tables."""

from datetime import datetime
from enum import StrEnum
from uuid import UUID

from sqlalchemy import DateTime, Enum, ForeignKey
from sqlalchemy.orm import Mapped, mapped_column


def str_enum(enum: type[StrEnum], name: str) -> Enum:
    """A StrEnum stored as VARCHAR with a CHECK constraint (no native PG type)."""
    return Enum(
        enum,
        name=name,
        native_enum=False,
        create_constraint=True,
        length=24,
        values_callable=lambda members: [m.value for m in members],
        validate_strings=True,
    )


def workspace_fk() -> Mapped[UUID]:
    return mapped_column(
        ForeignKey("workspaces.id", ondelete="CASCADE"), index=True, nullable=False
    )


def deleted_at() -> Mapped[datetime | None]:
    return mapped_column(DateTime(timezone=True))
