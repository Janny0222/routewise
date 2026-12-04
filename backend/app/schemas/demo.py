from uuid import UUID

from pydantic import BaseModel

from app.schemas.auth import MeOut


class DemoStartOut(MeOut):
    """The signed-in guest owner, plus the sandbox they own."""

    workspace_id: UUID


class DemoHealthOut(BaseModel):
    status: str
