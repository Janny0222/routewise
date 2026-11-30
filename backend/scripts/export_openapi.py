"""Print the API's OpenAPI schema as JSON (no server or database needed).

Used by the frontend's `npm run gen:api` to generate TypeScript types, so the two
sides can't silently drift apart.
"""

import json
import sys

from app.core.config import Settings
from app.main import create_app


def main() -> None:
    settings = Settings(
        env="test",
        jwt_secret="openapi-export-only-not-a-real-secret-0000",  # noqa: S106
        enable_docs=True,
    )
    schema = create_app(settings).openapi()
    json.dump(schema, sys.stdout, indent=2, sort_keys=True)
    sys.stdout.write("\n")


if __name__ == "__main__":
    main()
