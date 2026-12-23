"""Check that a planning hit can never masquerade as executed work."""

from benchmarks.live_yield import LIMIT, Live, stream
from benchmarks.yield_breaker import Meter, Window
from karatsuba import MemoCache, adaptive_multiply_iterative
from karatsuba.runtime_cost_model import WIDTHS, RuntimeCostProfile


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


def test_live_fifo_evicts_and_reuses_without_replay() -> None:
    """Observe a real eviction and verify exact prior-entry provenance after recovery."""
    profile = RuntimeCostProfile(
        16, 512, tuple(tuple(x * y for x in WIDTHS) for y in WIDTHS), 10, 100, 1
    )
    cache = Live(profile)
    requests = stream(512, 17001)
    old, new = requests[0], requests[-1]
    for pair in old[1]:
        assert adaptive_multiply_iterative(*pair, cache) == pair[0] * pair[1]
    for stage, _, pair in requests:
        if stage == "scan":
            assert adaptive_multiply_iterative(*pair, cache) == pair[0] * pair[1]
            assert cache.charged_bytes <= LIMIT
    assert cache.evictions > 0
    assert all(cache.peek(*pair) is None for pair in old[1])
    x, y = new[1][0]
    assert adaptive_multiply_iterative(x, y, cache) == x * y
    entry = cache.peek(x, y)
    assert entry is not None
    assert entry.exec_hits == 0
    assert adaptive_multiply_iterative(-y, x, cache) == -x * y
    assert cache.executed[-1] is entry
    assert entry.exec_hits == 1
