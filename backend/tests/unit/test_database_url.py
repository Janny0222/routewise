"""Neon and Render hand out plain `postgresql://` URLs; the app needs the psycopg driver."""

import pytest

from app.core.config import Settings, normalize_database_url

NEON = "postgresql://app:pw@ep-x.ap-southeast-1.aws.neon.tech/routewise?sslmode=require&channel_binding=require"


@pytest.mark.parametrize(
    ("given", "expected"),
    [
        (NEON, NEON.replace("postgresql://", "postgresql+psycopg://", 1)),
        ("postgres://a:b@h/db", "postgresql+psycopg://a:b@h/db"),
        ("postgresql+psycopg://a:b@h/db", "postgresql+psycopg://a:b@h/db"),
        ("  postgresql://a:b@h/db\n", "postgresql+psycopg://a:b@h/db"),
    ],
)
def test_normalize_database_url(given: str, expected: str) -> None:
    assert normalize_database_url(given) == expected


def test_settings_accepts_a_pasted_neon_url() -> None:
    settings = Settings(database_url=NEON, jwt_secret="x" * 32)
    assert settings.database_url.startswith("postgresql+psycopg://")
    assert settings.database_url.endswith("sslmode=require&channel_binding=require")
