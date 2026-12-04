from fastapi import APIRouter

from app.api.deps import CurrentUser, DbDep, NoGuest
from app.api.v1.workspaces import workspace_out
from app.schemas.workspace import WorkspaceOut
from app.services import members as member_service

router = APIRouter(prefix="/invitations", tags=["invitations"])


@router.post("/{token}/accept", response_model=WorkspaceOut, dependencies=[NoGuest])
async def accept_invitation(token: str, user: CurrentUser, db: DbDep) -> WorkspaceOut:
    workspace, role = await member_service.accept_invitation(db, user, token)
    return workspace_out(workspace, role)
