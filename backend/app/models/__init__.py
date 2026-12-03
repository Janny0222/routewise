"""Import every model so `Base.metadata` is complete (Alembic autogenerate relies on it)."""

from app.models.activity import ActivityLog
from app.models.delivery import Delivery, DeliveryStatusHistory
from app.models.fleet import Driver, Vehicle, Warehouse
from app.models.geo import ApiUsageDaily, GeocodingCache, RoutingPairCache, RoutingRouteCache
from app.models.notification import Notification
from app.models.planning import (
    OptimizationJob,
    OptimizedRoute,
    RoutePlan,
    RoutePlanDelivery,
    RoutePlanVehicle,
    RouteStop,
    UnassignedDelivery,
)
from app.models.user import PasswordResetToken, RefreshToken, User
from app.models.workspace import (
    Workspace,
    WorkspaceInvitation,
    WorkspaceMember,
    WorkspaceSettings,
)

__all__ = [
    "ActivityLog",
    "ApiUsageDaily",
    "Delivery",
    "DeliveryStatusHistory",
    "Driver",
    "GeocodingCache",
    "Notification",
    "OptimizationJob",
    "OptimizedRoute",
    "PasswordResetToken",
    "RefreshToken",
    "RoutePlan",
    "RoutePlanDelivery",
    "RoutePlanVehicle",
    "RouteStop",
    "RoutingPairCache",
    "RoutingRouteCache",
    "UnassignedDelivery",
    "User",
    "Vehicle",
    "Warehouse",
    "Workspace",
    "WorkspaceInvitation",
    "WorkspaceMember",
    "WorkspaceSettings",
]
