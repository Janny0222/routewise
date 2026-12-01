from fastapi import APIRouter

from app.api.v1 import auth, fleet, invitations, members, workspaces

api_router = APIRouter(prefix="/api/v1")
api_router.include_router(auth.router)
api_router.include_router(workspaces.router)
api_router.include_router(members.router)
api_router.include_router(invitations.router)
api_router.include_router(fleet.router)
