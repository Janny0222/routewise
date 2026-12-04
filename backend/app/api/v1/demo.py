"""One-click demo: a private MetroSwift sandbox per visitor, no sign-up.

POST /demo clones the ready template for a new guest owner (plus a guest driver, so
the visitor can see the driver's side too) and signs the owner in. Sandboxes expire
after DEMO_TTL_DAYS and the worker purges them.
"""

from datetime import UTC, datetime, timedelta
from urllib.parse import urlsplit

from fastapi import APIRouter, Request, Response, status
from sqlalchemy import delete, select, text

from app.api.deps import CurrentUser, DbDep, SettingsDep
from app.api.v1.auth import _me
from app.core.config import Settings
from app.core.cookies import set_auth_cookies
from app.core.errors import AppError
from app.core.rate_limit import client_ip, rate_limit
from app.db.base import new_id
from app.demo import clone
from app.demo.template import delete_orphan_guests
from app.models import User, Workspace, WorkspaceMember
from app.permissions import Role
from app.schemas.auth import MeOut, UserOut
from app.schemas.demo import DemoHealthOut, DemoStartOut
from app.services import auth as auth_service
from app.services.auth import UNUSABLE_PASSWORD, guest_email

router = APIRouter(prefix="/demo", tags=["demo"])

PREPARING_RETRY_S = 10
DEMO_LOCK_KEY = 0x0DE30  # pg_advisory_xact_lock key for sandbox creation


def _require_same_site(request: Request, settings: Settings) -> None:
    """Refuse cross-site browser posts: a page elsewhere must not be able to create
    sandboxes from its visitors' browsers or swap their session for a guest's.
    Browsers send Sec-Fetch-Site (or at least Origin) on a POST; clients that send
    neither aren't browsers, so they can't be used for this."""
    site = request.headers.get("sec-fetch-site")
    if site is not None:
        allowed = site in ("same-origin", "none")
    else:
        origin = request.headers.get("origin")
        allowed = origin is None or origin == _origin(settings.frontend_url)
    if not allowed:
        raise AppError(403, "CSRF_FAILED", "Open the demo from the RouteWise site.")


def _origin(url: str) -> str:
    parts = urlsplit(url)
    return f"{parts.scheme}://{parts.netloc}"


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
    _require_same_site(request, settings)

    # Waiting for the template doesn't count against the visitor's hourly limit.
    template = await clone.ready_template(db)
    if template is None:
        raise AppError(
            503,
            "DEMO_PREPARING",
            "The demo company is being prepared. Try again in a few seconds.",
            details={"retry_after_s": PREPARING_RETRY_S},
            headers={"Retry-After": str(PREPARING_RETRY_S)},
        )

    async def per_ip(r: Request) -> str:
        return client_ip(r)

    limiters = request.app.state.limiters
    await rate_limit(limiters["demo"], per_ip)(request)
    if not limiters["demo_global"].hit("all").allowed:
        raise AppError(503, "DEMO_BUSY", "The demo is busy right now. Try again in a few minutes.")

    # Serialize the live-count check, then make room by recycling the oldest sandbox:
    # a full demo must never lock visitors out until sandboxes expire days later.
    await db.execute(text("SELECT pg_advisory_xact_lock(:k)"), {"k": DEMO_LOCK_KEY})
    live = list(
        await db.scalars(
            select(Workspace.id)
            .where(Workspace.demo_expires_at > datetime.now(UTC))
            .order_by(Workspace.created_at)
        )
    )
    excess = len(live) - settings.demo_max_live + 1
    if excess > 0:
        await db.execute(
            delete(Workspace)
            .where(Workspace.id.in_(live[:excess]))
            .execution_options(synchronize_session=False)
        )
        await delete_orphan_guests(db)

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

    # Each switch writes a refresh-token row: limit per sandbox (the owner and driver
    # guests share one bucket), so a scripted loop can't fill the database.
    sandbox = await db.scalar(mine.limit(1))

    async def per_sandbox(_: Request) -> str:
        return str(sandbox)

    await rate_limit(request.app.state.limiters["demo_switch"], per_sandbox)(request)
    # The old guest session isn't revoked: its refresh cookie is scoped to /api/v1/auth
    # and never reaches this endpoint. The browser's cookies are replaced below, and
    # the purge removes both guests (and their tokens) with the sandbox.
    tokens = await auth_service.issue_session(
        db, other, settings, request.headers.get("user-agent")
    )
    await db.commit()
    set_auth_cookies(response, tokens, settings)
    return await _me(db, UserOut.model_validate(other))
