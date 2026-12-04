from fastapi import APIRouter

from app.api.v1 import (
    auth,
    deliveries,
    demo,
    dispatch,
    fleet,
    geocoding,
    invitations,
    members,
    notifications,
    optimization,
    reports,
    route_plans,
    routing,
    workspaces,
)

api_router = APIRouter(prefix="/api/v1")
api_router.include_router(auth.router)
api_router.include_router(demo.router)
api_router.include_router(workspaces.router)
api_router.include_router(members.router)
api_router.include_router(invitations.router)
api_router.include_router(fleet.router)
api_router.include_router(deliveries.router)
api_router.include_router(geocoding.router)
api_router.include_router(routing.router)
api_router.include_router(route_plans.router)
api_router.include_router(optimization.router)
api_router.include_router(dispatch.router)
api_router.include_router(notifications.router)
api_router.include_router(reports.router)
