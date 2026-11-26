from typing import Annotated

from fastapi import APIRouter, Depends, Request, Response, status

from app.api.deps import CurrentUser, DbDep, SettingsDep
from app.core.cookies import REFRESH_COOKIE, clear_auth_cookies, set_auth_cookies
from app.core.rate_limit import FixedWindowLimiter, client_ip, rate_limit
from app.repositories import users as user_repo
from app.schemas.auth import (
    ForgotPasswordIn,
    LoginIn,
    MembershipOut,
    MeOut,
    RegisterIn,
    ResetPasswordIn,
    UserOut,
)
from app.services import auth as auth_service
from app.services.mail import MailProvider

router = APIRouter(prefix="/auth", tags=["auth"])


def _limiter(request: Request, name: str) -> FixedWindowLimiter:
    limiter: FixedWindowLimiter = request.app.state.limiters[name]
    return limiter


async def _register_limit(request: Request) -> None:
    async def key(r: Request) -> str:
        return client_ip(r)

    await rate_limit(_limiter(request, "register"), key)(request)


async def _me(db: DbDep, user: UserOut) -> MeOut:
    memberships = await user_repo.list_memberships(db, user.id)
    return MeOut(
        user=user,
        memberships=[
            MembershipOut(workspace_id=ws.id, workspace_name=ws.name, role=role)
            for ws, role in memberships
        ],
    )


@router.post(
    "/register",
    status_code=status.HTTP_201_CREATED,
    response_model=UserOut,
    dependencies=[Depends(_register_limit)],
)
async def register(
    data: RegisterIn, request: Request, response: Response, db: DbDep, settings: SettingsDep
) -> UserOut:
    user, tokens = await auth_service.register(
        db, data, settings, request.headers.get("user-agent")
    )
    set_auth_cookies(response, tokens, settings)
    return UserOut.model_validate(user)


@router.post("/login", response_model=MeOut)
async def login(
    data: LoginIn, request: Request, response: Response, db: DbDep, settings: SettingsDep
) -> MeOut:
    # Keyed by IP + email: slows password guessing against one account without
    # letting one noisy IP lock everyone else out.
    async def key(r: Request) -> str:
        return f"{client_ip(r)}|{data.email}"

    await rate_limit(_limiter(request, "login"), key)(request)
    user, tokens = await auth_service.login(db, data, settings, request.headers.get("user-agent"))
    set_auth_cookies(response, tokens, settings)
    out = UserOut.model_validate(user)
    return await _me(db, out)


@router.post("/refresh", response_model=MeOut)
async def refresh(request: Request, response: Response, db: DbDep, settings: SettingsDep) -> MeOut:
    user, tokens = await auth_service.refresh_session(
        db, request.cookies.get(REFRESH_COOKIE), settings, request.headers.get("user-agent")
    )
    set_auth_cookies(response, tokens, settings)
    return await _me(db, UserOut.model_validate(user))


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
async def logout(request: Request, db: DbDep, settings: SettingsDep) -> Response:
    await auth_service.logout(db, request.cookies.get(REFRESH_COOKIE))
    response = Response(status_code=status.HTTP_204_NO_CONTENT)
    clear_auth_cookies(response, settings)
    return response


@router.get("/me", response_model=MeOut)
async def me(user: CurrentUser, db: DbDep) -> MeOut:
    return await _me(db, UserOut.model_validate(user))


def get_mail_provider(request: Request) -> MailProvider:
    provider: MailProvider = request.app.state.mail_provider
    return provider


async def _forgot_limit(request: Request) -> None:
    async def key(r: Request) -> str:
        return client_ip(r)

    await rate_limit(_limiter(request, "forgot_password"), key)(request)


@router.post(
    "/forgot-password",
    status_code=status.HTTP_202_ACCEPTED,
    dependencies=[Depends(_forgot_limit)],
)
async def forgot_password(
    data: ForgotPasswordIn,
    db: DbDep,
    settings: SettingsDep,
    mailer: Annotated[MailProvider, Depends(get_mail_provider)],
) -> dict[str, str]:
    await auth_service.request_password_reset(db, data.email, settings, mailer)
    return {"status": "accepted"}


@router.post("/reset-password", status_code=status.HTTP_204_NO_CONTENT)
async def reset_password(data: ResetPasswordIn, db: DbDep, settings: SettingsDep) -> Response:
    await auth_service.reset_password(db, data)
    response = Response(status_code=status.HTTP_204_NO_CONTENT)
    clear_auth_cookies(response, settings)
    return response
