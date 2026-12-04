"""Demo housekeeping the optimization worker runs when it has nothing else to do."""

from datetime import UTC, datetime, timedelta

import structlog

from app.core.config import Settings
from app.demo.purge import purge_expired
from app.demo.template import ensure_template
from app.integrations.routing.base import RoutingProvider
from app.services.optimization_jobs import SessionFactory

log = structlog.get_logger(__name__)

CHECK_EVERY = timedelta(seconds=60)
#: A failed build (provider down, budget used up) is retried slowly, so it can't
#: burn the daily provider quota by retrying every minute.
RETRY_AFTER_FAILURE = timedelta(minutes=15)
PURGE_EVERY = timedelta(hours=1)


async def purge_with(sessions: SessionFactory) -> int:
    async with sessions() as db:
        return await purge_expired(db, datetime.now(UTC))


class DemoUpkeep:
    def __init__(
        self, sessions: SessionFactory, router: RoutingProvider, settings: Settings
    ) -> None:
        self.sessions = sessions
        self.router = router
        self.settings = settings
        self._next_template_check: datetime | None = None
        self._next_purge: datetime | None = None

    async def tick(self, now: datetime) -> None:
        if not self.settings.demo_enabled:
            return
        if self._next_template_check is None or now >= self._next_template_check:
            try:
                await ensure_template(self.sessions, self.router, self.settings)
                self._next_template_check = now + CHECK_EVERY
            except Exception:
                log.exception("demo.template_failed")
                self._next_template_check = now + RETRY_AFTER_FAILURE
        if self._next_purge is None or now >= self._next_purge:
            self._next_purge = now + PURGE_EVERY
            try:
                removed = await purge_with(self.sessions)
                if removed:
                    log.info("demo.sandboxes_purged", count=removed)
            except Exception:
                log.exception("demo.purge_failed")
