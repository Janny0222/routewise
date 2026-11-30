from dataclasses import dataclass

from app.models import User, Workspace, WorkspaceMember
from app.permissions import Role


@dataclass(frozen=True)
class WorkspaceContext:
    """Who is acting, in which workspace, with which role. Built by the tenant guard
    (api.deps.get_workspace_context) and passed into services."""

    workspace: Workspace
    membership: WorkspaceMember
    user: User

    @property
    def role(self) -> Role:
        return self.membership.role
