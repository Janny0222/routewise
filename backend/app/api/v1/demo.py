"""One-click demo: a private MetroSwift sandbox per visitor, no sign-up.

POST /demo clones the ready template for a new guest owner (plus a guest driver, so
the visitor can see the driver's side too) and signs the owner in. Sandboxes expire
after DEMO_TTL_DAYS and the worker purges them.
"""

from datetime import UTC, datetime, timedelta

from fastapi import APIRouter, Request, Response, status
from sqlalchemy import func, select

from app.api.deps import CurrentUser, DbDep, SettingsDep
from app.api.v1.auth import _me
from app.core.cookies import REFRESH_COOKIE, set_auth_cookies
from app.core.errors import AppError
from app.core.rate_limit import FixedWindowLimiter, client_ip, rate_limit
from app.db.base import new_id
from app.demo import clone
from app.models import User, Workspace, WorkspaceMember
from app.permissions import Role
from app.schemas.auth import MeOut, UserOut
from app.schemas.demo import DemoHealthOut, DemoStartOut
from app.services import auth as auth_service
from app.services.auth import UNUSABLE_PASSWORD, guest_email

router = APIRouter(prefix="/demo", tags=["demo"])

PREPARING_RETRY_S = 10


def _guest(name: str) -> User:
    user_id = new_id()
    return User(
        id=user_id,
        email=guest_email(user_id),
        password_hash=UNUSABLE_PASSWORD,
        full_name=name,
        is_guest=True,
    )


@router.get("/health", response_model=DemoHealthOut)
async def health() -> DemoHealthOut:
    """Cheap wake-up probe for the /demo screen while a free-tier backend cold-starts."""
    return DemoHealthOut(status="ok")


@router.post("", status_code=status.HTTP_201_CREATED, response_model=DemoStartOut)
async def start(
    request: Request, response: Response, db: DbDep, settings: SettingsDep
) -> DemoStartOut:
    if not settings.demo_enabled:
        raise AppError(404, "NOT_FOUND", "Not found.")

    async def key(r: Request) -> str:
        return client_ip(r)

    limiter: FixedWindowLimiter = request.app.state.limiters["demo"]
    await rate_limit(limiter, key)(request)

    template = await clone.ready_template(db)
    if template is None:
        raise AppError(
            503,
            "DEMO_PREPARING",
            "The demo company is being prepared. Try again in a few seconds.",
            details={"retry_after_s": PREPARING_RETRY_S},
            headers={"Retry-After": str(PREPARING_RETRY_S)},
        )
    live = await db.scalar(
        select(func.count())
        .select_from(Workspace)
        .where(Workspace.demo_expires_at > datetime.now(UTC))
    )
    if (live or 0) >= settings.demo_max_live:
        raise AppError(503, "DEMO_BUSY", "The demo is at capacity. Please try again later.")

    owner = _guest("Demo visitor")
    driver = _guest("Ina Reyes (demo driver)")
    db.add_all([owner, driver])
    await db.flush()
    sandbox = await clone.clone_sandbox(
        db, template, owner, driver, timedelta(days=settings.demo_ttl_days)
    )
    tokens = await auth_service.issue_session(
        db, owner, settings, request.headers.get("user-agent")
    )
    await db.commit()
    set_auth_cookies(response, tokens, settings)
    me = await _me(db, UserOut.model_validate(owner))
    return DemoStartOut(**me.model_dump(), workspace_id=sandbox.id)


@router.post("/switch", response_model=MeOut)
async def switch(
    request: Request, response: Response, user: CurrentUser, db: DbDep, settings: SettingsDep
) -> MeOut:
    """Swap between the sandbox's guest owner and its guest driver."""
    if not user.is_guest:
        raise AppError(403, "GUEST_NOT_ALLOWED", "Not available outside the demo.")
    mine = select(WorkspaceMember.workspace_id).where(WorkspaceMember.user_id == user.id)
    other = await db.scalar(
        select(User)
        .join(WorkspaceMember, WorkspaceMember.user_id == User.id)
        .join(Workspace, Workspace.id == WorkspaceMember.workspace_id)
        .where(
            WorkspaceMember.workspace_id.in_(mine),
            WorkspaceMember.user_id != user.id,
            WorkspaceMember.role.in_([Role.OWNER, Role.DRIVER]),
            User.is_guest.is_(True),
            Workspace.demo_expires_at.is_not(None),
        )
        .limit(1)
    )
    if other is None:
        raise AppError(403, "GUEST_NOT_ALLOWED", "Not available in this workspace.")
    await auth_service.logout(db, request.cookies.get(REFRESH_COOKIE))
    tokens = await auth_service.issue_session(
        db, other, settings, request.headers.get("user-agent")
    )
    await db.commit()
    set_auth_cookies(response, tokens, settings)
    return await _me(db, UserOut.model_validate(other))
