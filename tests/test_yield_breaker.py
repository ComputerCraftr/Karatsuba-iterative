"""Check that a planning hit can never masquerade as executed work."""

from benchmarks.yield_breaker import Meter, Window
from karatsuba import MemoCache


def test_meter_credits_only_observed_execution() -> None:
    source = MemoCache()
    source.insert(17, 19, 323, 1)
    for replay in (True, False):
        cache = Meter(source, replay=replay)
        assert cache.peek(17, 19)
        assert cache.get(19, 17, is_plan_probe=True)
        assert not cache.executed
        cache.get(-19, 17)
        assert len(cache.executed) == int(not replay)
        assert cache.exec_hits == len(cache.executed)
        assert cache.peeks == 1
    assert source.exec_hits == 0


def test_bounded_retry_and_recovery() -> None:
    window = Window()
    for _ in range(2):
        assert window.sample()
        window.observe(useful=False)
    assert not any(window.sample() for _ in range(4))
    assert window.sample()
    window.observe(useful=True)
    assert window.sample()
    window.observe(useful=False)
    assert window.sample()
