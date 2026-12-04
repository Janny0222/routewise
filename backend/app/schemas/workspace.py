from datetime import datetime
from decimal import Decimal
from typing import Annotated, Literal
from uuid import UUID
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import AfterValidator, BaseModel, Field, StringConstraints

from app.permissions import Role
from app.schemas.common import NormalizedEmail, ORMModel


def _valid_timezone(value: str) -> str:
    try:
        ZoneInfo(value)
    except (ZoneInfoNotFoundError, ValueError) as exc:
        raise ValueError("Use an IANA time zone such as Asia/Manila.") from exc
    return value


TimeZoneName = Annotated[str, StringConstraints(max_length=64), AfterValidator(_valid_timezone)]
CurrencyCode = Annotated[str, StringConstraints(pattern=r"^[A-Z]{3}$")]
WorkspaceName = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)
]
Money = Annotated[Decimal, Field(ge=0, max_digits=10, decimal_places=2)]


class WorkspaceCreate(BaseModel):
    name: WorkspaceName
    timezone: TimeZoneName = "Asia/Manila"
    currency: CurrencyCode = "PHP"
    distance_unit: Literal["km", "mi"] = "km"


class WorkspaceUpdate(BaseModel):
    name: WorkspaceName | None = None
    timezone: TimeZoneName | None = None
    currency: CurrencyCode | None = None
    distance_unit: Literal["km", "mi"] | None = None


class WorkspaceOut(BaseModel):
    id: UUID
    name: str
    slug: str
    timezone: str
    currency: str
    distance_unit: str
    role: Role
    created_at: datetime
    demo_expires_at: datetime | None = None


class WorkspaceSettingsOut(ORMModel):
    fuel_price_per_l: Decimal
    driver_hourly_cost: Decimal
    maint_cost_per_km: Decimal
    solver_time_limit_s: int
    allow_drops_default: bool


class WorkspaceSettingsUpdate(BaseModel):
    fuel_price_per_l: Money | None = None
    driver_hourly_cost: Money | None = None
    maint_cost_per_km: Money | None = None
    solver_time_limit_s: Annotated[int, Field(ge=1, le=60)] | None = None
    allow_drops_default: bool | None = None


class MemberOut(BaseModel):
    user_id: UUID
    email: str
    full_name: str
    role: Role
    joined_at: datetime


class MemberRoleUpdate(BaseModel):
    role: Role


class InvitationCreate(BaseModel):
    email: NormalizedEmail
    role: Role


class InvitationOut(ORMModel):
    id: UUID
    email: str
    role: Role
    expires_at: datetime
    created_at: datetime


class InvitationCreated(InvitationOut):
    # Returned only to the inviting admin. The MVP sends no email in production, so
    # the admin shares this link with the invitee directly.
    accept_url: str
