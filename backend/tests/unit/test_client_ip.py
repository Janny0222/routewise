"""Rate-limit keys: an IPv6 visitor controls a whole /64, so that's one bucket."""

from types import SimpleNamespace
from typing import Any

from pydantic import SecretStr

from app.core.config import Settings
from app.core.rate_limit import client_ip


def request(settings: Settings, forwarded: str) -> Any:
    return SimpleNamespace(
        app=SimpleNamespace(state=SimpleNamespace(settings=settings)),
        headers={"x-routewise-client-ip": forwarded, "x-proxy-secret": "s" * 32},
        client=None,
    )


def test_ipv6_is_keyed_by_its_64(settings: Settings) -> None:
    proxied = settings.model_copy(update={"trust_proxy": True, "proxy_secret": SecretStr("s" * 32)})

    a = client_ip(request(proxied, "2001:db8:1:2::1"))
    b = client_ip(request(proxied, "2001:db8:1:2:ffff:ffff:ffff:fffe"))
    other = client_ip(request(proxied, "2001:db8:1:3::1"))
    v4 = client_ip(request(proxied, "203.0.113.9"))

    assert a == b
    assert a != other
    assert v4 == "203.0.113.9"
