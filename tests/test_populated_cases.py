"""Prove that only a descendant can find the constructed cross-call key."""

import pytest

from benchmarks.populated_cases import descendant_case
from karatsuba import (
    HybridMultiplicationStats,
    MemoCache,
    PlannerCacheSynopsis,
    adaptive_multiply_iterative,
)
from karatsuba.splits import choose_split


@pytest.mark.parametrize("bits", [4096, 8192])
@pytest.mark.parametrize("cutoff", [128, 1024])
def test_descendant_only(bits: int, cutoff: int) -> None:
    case = descendant_case(bits, 12501)
    cache = MemoCache(cutoff)
    x, y = case.first
    assert adaptive_multiply_iterative(x, y, cache) == x * y
    assert case.target is not None
    target = cache.peek(*case.target)
    eligible = bits == 8192 or cutoff == 128
    assert (target is not None) == eligible

    x, y = case.second
    hints = PlannerCacheSynopsis.recent(cache)
    root = choose_split(abs(x), abs(y), cache, hints, 512)
    assert root == (3, ((bits + 47) // 48) * 16)
    assert cache.plan_hits == 0
    assert cache.peek(x, y) is None
    stats = HybridMultiplicationStats()
    assert adaptive_multiply_iterative(x, y, cache, stats) == x * y
    assert cache.exec_hits == stats.adaptive_plans_selected == int(eligible)
    if target is not None:
        assert target.exec_hits == target.plan_hits == 1
        assert (3, bits // 4096 * 448) in stats.split_counts
