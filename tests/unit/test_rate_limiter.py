from knowledge_base.collection.rate_limiter import RateLimiter


def test_rate_limiter_waits_for_remaining_interval() -> None:
    times = iter([0.0, 0.25, 1.0])
    sleeps: list[float] = []
    limiter = RateLimiter(
        1.0,
        clock=lambda: next(times),
        sleep=sleeps.append,
    )

    limiter.wait()
    limiter.wait()

    assert sleeps == [0.75]
