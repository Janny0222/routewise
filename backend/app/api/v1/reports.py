"""Reports (spec: analytics from real records) and provider API usage."""

from datetime import date
from typing import Annotated

from fastapi import APIRouter, Depends, Query, Request

from app.api.deps import DbDep, require
from app.permissions import Permission
from app.schemas.reports import (
    DeliveriesReport,
    FleetReport,
    OptimizationReport,
    UsageDay,
    UsageOut,
    UsageToday,
)
from app.services import geocoding, reports, usage
from app.services.context import WorkspaceContext

router = APIRouter(prefix="/workspaces/{workspace_id}", tags=["reports"])

ReportsCtx = Annotated[WorkspaceContext, Depends(require(Permission.REPORTS_READ))]
UsageCtx = Annotated[WorkspaceContext, Depends(require(Permission.USAGE_READ))]
From = Annotated[date | None, Query(alias="from")]
To = Annotated[date | None, Query()]


def _range(ctx: WorkspaceContext, from_: date | None, to: date | None) -> tuple[date, date]:
    return reports.parse_range(from_, to, reports.local_today(ctx.workspace.timezone))


@router.get("/reports/deliveries", response_model=DeliveriesReport)
async def deliveries_report(
    ctx: ReportsCtx, db: DbDep, from_: From = None, to: To = None
) -> DeliveriesReport:
    start, end = _range(ctx, from_, to)
    return await reports.deliveries(db, ctx.workspace.id, start, end)


@router.get("/reports/fleet", response_model=FleetReport)
async def fleet_report(
    ctx: ReportsCtx, db: DbDep, from_: From = None, to: To = None
) -> FleetReport:
    start, end = _range(ctx, from_, to)
    return await reports.fleet(db, ctx.workspace.id, start, end)


@router.get("/reports/optimization", response_model=OptimizationReport)
async def optimization_report(
    ctx: ReportsCtx, db: DbDep, from_: From = None, to: To = None
) -> OptimizationReport:
    start, end = _range(ctx, from_, to)
    return await reports.optimization(db, ctx.workspace.id, ctx.workspace.timezone, start, end)


@router.get("/usage", response_model=UsageOut)
async def api_usage(
    request: Request, ctx: UsageCtx, db: DbDep, from_: From = None, to: To = None
) -> UsageOut:
    """Days are UTC: the counters and the providers' quotas reset at midnight UTC."""
    settings = request.app.state.settings
    start, end = reports.parse_range(from_, to, usage.today())
    budgets = [
        (
            settings.geocoder,
            geocoding.ENDPOINT,
            settings.geocode_workspace_daily_budget,
            settings.geocode_daily_budget,
        )
    ]
    if settings.router != "estimate":  # straight-line estimates call no provider
        budgets += [
            (
                settings.router,
                "matrix",
                settings.routing_matrix_workspace_daily_budget,
                settings.routing_matrix_daily_budget,
            ),
            (
                settings.router,
                "directions",
                settings.routing_directions_workspace_daily_budget,
                settings.routing_directions_daily_budget,
            ),
        ]
    rows, today = await usage.summary(db, ctx.workspace.id, start, end, budgets)
    return UsageOut(
        from_=start,
        to=end,
        days=[
            UsageDay(
                day=r.day,
                provider=r.provider,
                endpoint=r.endpoint,
                requests=r.requests,
                cache_hits=r.cache_hits,
                errors=r.errors,
                rate_limited=r.rate_limited,
            )
            for r in rows
        ],
        today=[UsageToday.model_validate(t) for t in today],
    )
