"""Build (or confirm) the demo template locally: `uv run python -m scripts.build_demo_template`.

Production doesn't need this: the worker builds the template on its own.
"""

import asyncio
import sys

from app.core.config import get_settings
from app.db.session import build_engine, build_sessionmaker
from app.demo.template import ensure_template
from app.integrations.routing.factory import build_router


async def main() -> None:
    settings = get_settings()
    engine = build_engine(settings)
    try:
        template_id = await ensure_template(
            build_sessionmaker(engine), build_router(settings), settings
        )
        print(f"demo template ready: {template_id}")  # noqa: T201
    finally:
        await engine.dispose()


if __name__ == "__main__":
    factory = asyncio.SelectorEventLoop if sys.platform == "win32" else None
    asyncio.run(main(), loop_factory=factory)
