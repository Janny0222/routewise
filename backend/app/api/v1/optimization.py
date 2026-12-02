from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Header, status

from app.api.deps import DbDep, SettingsDep, require
from app.core.errors import AppError
from app.permissions import Permission
from app.schemas.route_plans import JobOut
from app.services import optimization_jobs, route_plans
from app.services.context import WorkspaceContext

router = APIRouter(prefix="/workspaces/{workspace_id}", tags=["optimization"])

ReadCtx = Annotated[WorkspaceContext, Depends(require(Permission.RESOURCES_READ))]
PlanCtx = Annotated[WorkspaceContext, Depends(require(Permission.PLANS_WRITE))]


@router.post(
    "/route-plans/{plan_id}/optimize",
    status_code=status.HTTP_202_ACCEPTED,
    response_model=JobOut,
)
async def optimize(
    plan_id: UUID,
    ctx: PlanCtx,
    db: DbDep,
    settings: SettingsDep,
    idempotency_key: Annotated[str | None, Header(alias="Idempotency-Key")] = None,
) -> JobOut:
    """Queue an optimization run. Repeat the same Idempotency-Key to get the same job."""
    key = (idempotency_key or "").strip()
    if not key or len(key) > 64:
        raise AppError(
            400,
            "IDEMPOTENCY_KEY_REQUIRED",
            "Send an Idempotency-Key header (1–64 characters) so retries don't run twice.",
        )
    plan = await route_plans.get_plan(db, ctx, plan_id, lock=True)
    job = await optimization_jobs.submit(db, ctx, settings, plan, key)
    return route_plans.job_out(job)


@router.get("/optimization-jobs/{job_id}", response_model=JobOut)
async def get_job(job_id: UUID, ctx: ReadCtx, db: DbDep) -> JobOut:
    return route_plans.job_out(await optimization_jobs.get_job(db, ctx, job_id))


@router.post(
    "/optimization-jobs/{job_id}/cancel",
    status_code=status.HTTP_202_ACCEPTED,
    response_model=JobOut,
)
async def cancel_job(job_id: UUID, ctx: PlanCtx, db: DbDep) -> JobOut:
    job = await optimization_jobs.get_job(db, ctx, job_id)
    return route_plans.job_out(await optimization_jobs.cancel(db, job))
