"""The optimization worker: one separate process next to the API (architecture doc §C).

The API process starts it from its lifespan (``start_worker``) and stops it on
shutdown. It runs OR-Tools away from the API's event loop, claims one job at a time
from Postgres, and recovers jobs whose lease expired after a restart.
"""

import asyncio
import contextlib
import multiprocessing
import sys
from datetime import UTC, datetime
from multiprocessing.process import BaseProcess
from multiprocessing.synchronize import Event as ProcessEvent

import structlog

from app.core.config import Settings, get_settings
from app.core.logging import configure_logging
from app.db.session import build_engine, build_sessionmaker
from app.demo.upkeep import DemoUpkeep
from app.integrations.routing.factory import build_router
from app.services.optimization_jobs import recover_expired, run_one_job

log = structlog.get_logger(__name__)


async def _loop(settings: Settings, stop: ProcessEvent) -> None:
    engine = build_engine(settings)
    sessions = build_sessionmaker(engine)
    router = build_router(settings)
    log.info("worker.started")
    # Demo upkeep runs beside the job loop, not inside it: building the template can
    # take minutes, and a visitor's Optimize must not wait for it.
    upkeep = asyncio.create_task(_upkeep_loop(DemoUpkeep(sessions, router, settings), stop))
    try:
        while not stop.is_set():
            try:
                async with sessions() as db:
                    await recover_expired(db)
                job_id = await run_one_job(sessions, router, settings)
            except Exception:
                log.exception("worker.loop_error")
                job_id = None
            if job_id is None:
                await asyncio.sleep(settings.job_poll_s)
    finally:
        upkeep.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await upkeep
        client = getattr(router, "_client", None)
        if client is not None:
            await client.aclose()
        await engine.dispose()
        log.info("worker.stopped")


async def _upkeep_loop(upkeep: DemoUpkeep, stop: ProcessEvent) -> None:
    while not stop.is_set():
        await upkeep.tick(datetime.now(UTC))
        await asyncio.sleep(5)


def main(stop: ProcessEvent) -> None:
    settings = get_settings()
    configure_logging(settings)
    # psycopg's async driver needs a selector loop on Windows (dev only).
    factory = asyncio.SelectorEventLoop if sys.platform == "win32" else None
    asyncio.run(_loop(settings, stop), loop_factory=factory)


def start_worker() -> tuple[BaseProcess, ProcessEvent]:
    ctx = multiprocessing.get_context("spawn")
    stop = ctx.Event()
    process = ctx.Process(target=main, args=(stop,), name="optimization-worker", daemon=True)
    process.start()
    return process, stop


def stop_worker(process: BaseProcess, stop: ProcessEvent, timeout: float = 15.0) -> None:
    stop.set()
    process.join(timeout)
    if process.is_alive():
        process.terminate()
        process.join(5)
