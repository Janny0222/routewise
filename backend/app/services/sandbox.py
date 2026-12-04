from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Workspace


async def is_demo_sandbox(db: AsyncSession, workspace_id: UUID) -> bool:
    """A visitor's demo copy (it expires), not a real workspace or the template."""
    expires = await db.scalar(select(Workspace.demo_expires_at).where(Workspace.id == workspace_id))
    return expires is not None
