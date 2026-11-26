from app.core.rate_limit import FixedWindowLimiter


class FakeClock:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


def test_allows_up_to_limit_then_blocks() -> None:
    limiter = FixedWindowLimiter(limit=3, window_s=60, clock=FakeClock())

    results = [limiter.hit("k").allowed for _ in range(4)]

    assert results == [True, True, True, False]


def test_window_resets_after_expiry() -> None:
    clock = FakeClock()
    limiter = FixedWindowLimiter(limit=1, window_s=60, clock=clock)
    limiter.hit("k")

    blocked = limiter.hit("k")
    clock.now += 61
    allowed_again = limiter.hit("k")

    assert not blocked.allowed
    assert blocked.retry_after_s == 60
    assert allowed_again.allowed


def test_keys_are_independent() -> None:
    limiter = FixedWindowLimiter(limit=1, window_s=60, clock=FakeClock())
    limiter.hit("a")

    assert limiter.hit("b").allowed
