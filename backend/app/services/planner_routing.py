"""Planner checks: is every chosen stop reachable by road, and what does the route
look like in a given order? Inputs are validated against the workspace first."""

from dataclasses import dataclass
from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppError, not_found
from app.domain import EDITABLE_DELIVERY_STATUSES, LocationStatus
from app.integrations.routing.base import LngLat
from app.models import Delivery, Warehouse
from app.services.context import WorkspaceContext
from app.services.fleet import get_active
from app.services.routing import RoutingGateway


@dataclass(frozen=True)
class Stops:
    depot: LngLat
    deliveries: list[Delivery]

    @property
    def points(self) -> list[LngLat]:
        return [self.depot] + [LngLat(d.lng or 0.0, d.lat or 0.0) for d in self.deliveries]


async def load_stops(
    db: AsyncSession, ctx: WorkspaceContext, warehouse_id: UUID, delivery_ids: list[UUID]
) -> Stops:
    if len(set(delivery_ids)) != len(delivery_ids):
        raise AppError(422, "DUPLICATE_STOPS", "Each delivery can appear only once.")
    depot = await get_active(db, Warehouse, ctx.workspace.id, warehouse_id, "Depot")
    if depot.lat is None or depot.lng is None:
        raise AppError(422, "DEPOT_NOT_LOCATED", "Set the depot's location on the map first.")

    rows = await db.scalars(
        select(Delivery).where(
            Delivery.workspace_id == ctx.workspace.id,
            Delivery.deleted_at.is_(None),
            Delivery.id.in_(delivery_ids),
        )
    )
    found = {d.id: d for d in rows}
    if len(found) != len(delivery_ids):
        raise not_found("Delivery")
    ordered = [found[i] for i in delivery_ids]

    blocked = [d.reference for d in ordered if d.status not in EDITABLE_DELIVERY_STATUSES]
    if blocked:
        raise AppError(
            422,
            "DELIVERY_NOT_PLANNABLE",
            "These deliveries can't be planned in their current status: " + ", ".join(blocked),
            {"references": blocked},
        )
    unlocated = [
        d.reference
        for d in ordered
        if d.location_status != LocationStatus.VERIFIED or d.lat is None or d.lng is None
    ]
    if unlocated:
        raise AppError(
            422,
            "DELIVERY_NOT_LOCATED",
            "Set a location for these deliveries first: " + ", ".join(unlocated),
            {"references": unlocated},
        )
    return Stops(depot=LngLat(depot.lng, depot.lat), deliveries=ordered)


async def check_access(
    gateway: RoutingGateway, ctx: WorkspaceContext, stops: Stops
) -> dict[str, Any]:
    matrix = await gateway.matrix(ctx.workspace.id, stops.points)
    d, t = matrix.distances_m, matrix.durations_s
    n = len(stops.points)
    results = []
    for k, delivery in enumerate(stops.deliveries, start=1):
        out_ok = d[0][k] is not None
        back_ok = d[k][0] is not None
        others_blocked = sum(
            1 for j in range(1, n) if j != k and (d[k][j] is None or d[j][k] is None)
        )
        issue = None
        if not (out_ok and back_ok):
            issue = "No road connects this stop with the depot. Check its pin."
        elif others_blocked:
            issue = f"No road to or from {others_blocked} other selected stop(s)."
        results.append(
            {
                "delivery_id": delivery.id,
                "from_depot_m": d[0][k],
                "from_depot_s": t[0][k],
                "to_depot_m": d[k][0],
                "to_depot_s": t[k][0],
                "reachable": issue is None,
                "issue": issue,
            }
        )
    return {
        "estimated": matrix.estimated,
        "stops": results,
        "unreachable_count": sum(1 for r in results if not r["reachable"]),
    }


async def preview_route(
    gateway: RoutingGateway, ctx: WorkspaceContext, stops: Stops, return_to_depot: bool
) -> dict[str, Any]:
    waypoints = stops.points + ([stops.depot] if return_to_depot else [])
    route = await gateway.route(ctx.workspace.id, waypoints)
    return {
        "estimated": route.estimated,
        "distance_m": route.distance_m,
        "duration_s": route.duration_s,
        "geometry": {"type": "LineString", "coordinates": [list(c) for c in route.coordinates]},
        "legs": [
            {"distance_m": dm, "duration_s": ds}
            for dm, ds in zip(route.leg_distances_m, route.leg_durations_s, strict=False)
        ],
    }
