from datetime import datetime
from typing import Self
from uuid import UUID

from pydantic import BaseModel, Field, field_validator, model_validator

from app.permissions import Role
from app.schemas.common import NormalizedEmail, ORMModel

PASSWORD_MIN = 10
PASSWORD_MAX = 128


class RegisterIn(BaseModel):
    email: NormalizedEmail
    password: str = Field(min_length=PASSWORD_MIN, max_length=PASSWORD_MAX)
    full_name: str = Field(min_length=1, max_length=120)

    @field_validator("full_name")
    @classmethod
    def _strip_name(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("Enter your name.")
        return v

    @model_validator(mode="after")
    def _password_not_email(self) -> Self:
        if self.password.strip().lower() == self.email:
            raise ValueError("Password can't be the same as your email.")
        return self


class LoginIn(BaseModel):
    email: NormalizedEmail
    # No length rules here: old accounts shouldn't be locked out by new policy.
    password: str = Field(min_length=1, max_length=PASSWORD_MAX)


class UserOut(ORMModel):
    id: UUID
    email: str
    full_name: str
    created_at: datetime
    is_guest: bool = False


class MembershipOut(BaseModel):
    workspace_id: UUID
    workspace_name: str
    role: Role
    demo_expires_at: datetime | None = None


class MeOut(BaseModel):
    user: UserOut
    memberships: list[MembershipOut]


class ForgotPasswordIn(BaseModel):
    email: NormalizedEmail


class ResetPasswordIn(BaseModel):
    token: str = Field(min_length=10, max_length=200)
    password: str = Field(min_length=PASSWORD_MIN, max_length=PASSWORD_MAX)
