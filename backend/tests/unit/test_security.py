from datetime import timedelta
from uuid import uuid4

import jwt
import pytest

from app.core.config import Settings
from app.core.errors import AppError
from app.core.security import (
    create_access_token,
    decode_access_token,
    hash_password,
    new_opaque_token,
    sha256_hex,
    verify_password,
)


def test_hash_differs_from_plaintext_and_verifies() -> None:
    hashed = hash_password("correct horse battery")

    assert hashed != "correct horse battery"
    assert hashed.startswith("$argon2id$")
    assert verify_password("correct horse battery", hashed)


def test_wrong_password_does_not_verify() -> None:
    hashed = hash_password("correct horse battery")

    assert not verify_password("wrong horse battery", hashed)


def test_access_token_roundtrip(settings: Settings) -> None:
    user_id = uuid4()

    token = create_access_token(user_id, session_version=3, settings=settings)
    claims = decode_access_token(token, settings)

    assert claims.user_id == user_id
    assert claims.session_version == 3


def test_expired_access_token_rejected(settings: Settings) -> None:
    token = create_access_token(uuid4(), 0, settings, lifetime=timedelta(seconds=-1))

    with pytest.raises(AppError) as exc:
        decode_access_token(token, settings)
    assert exc.value.code == "TOKEN_EXPIRED"
    assert exc.value.status_code == 401


def test_tampered_access_token_rejected(settings: Settings) -> None:
    token = create_access_token(uuid4(), 0, settings)
    tampered = token[:-2] + ("AA" if token[-2:] != "AA" else "BB")

    with pytest.raises(AppError) as exc:
        decode_access_token(tampered, settings)
    assert exc.value.code == "TOKEN_INVALID"


def test_token_with_wrong_type_rejected(settings: Settings) -> None:
    forged = jwt.encode(
        {"sub": str(uuid4()), "ver": 0, "type": "refresh", "exp": 9999999999},
        settings.jwt_secret.get_secret_value(),
        algorithm="HS256",
    )

    with pytest.raises(AppError) as exc:
        decode_access_token(forged, settings)
    assert exc.value.code == "TOKEN_INVALID"


def test_opaque_tokens_are_unique_and_hash_is_stable() -> None:
    a, b = new_opaque_token(), new_opaque_token()

    assert a != b
    assert len(a) >= 43
    assert sha256_hex(a) == sha256_hex(a)
    assert len(sha256_hex(a)) == 64
