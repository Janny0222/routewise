"""Delete expired demo sandboxes and the guests that belonged only to them."""

from datetime import datetime

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.demo.template import delete_orphan_guests
from app.models import Workspace


async def purge_expired(db: AsyncSession, now: datetime) -> int:
    """Remove sandboxes whose `demo_expires_at` has passed (tenant rows cascade).
    Templates have no expiry, so they are never touched. Commits; returns the count."""
    expired = list(
        await db.scalars(
            select(Workspace.id).where(
                Workspace.demo_expires_at.is_not(None), Workspace.demo_expires_at <= now
            )
        )
    )
    if expired:
        await db.execute(
            delete(Workspace)
            .where(Workspace.id.in_(expired))
            .execution_options(synchronize_session=False)
        )
    await delete_orphan_guests(db)
    await db.commit()
    return len(expired)
