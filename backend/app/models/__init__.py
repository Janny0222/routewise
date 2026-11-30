"""Import every model so `Base.metadata` is complete (Alembic autogenerate relies on it)."""

from app.models.activity import ActivityLog
from app.models.user import PasswordResetToken, RefreshToken, User
from app.models.workspace import (
    Workspace,
    WorkspaceInvitation,
    WorkspaceMember,
    WorkspaceSettings,
)

__all__ = [
    "ActivityLog",
    "PasswordResetToken",
    "RefreshToken",
    "User",
    "Workspace",
    "WorkspaceInvitation",
    "WorkspaceMember",
    "WorkspaceSettings",
]
