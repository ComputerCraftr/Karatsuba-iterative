"""Check exact targets for the extra paired controls."""

import pytest

from benchmarks.matched_cases import cases
from benchmarks.populated_cases import cases as populated_cases
from karatsuba import MemoCache, PlannerCacheSynopsis, adaptive_multiply_iterative


@pytest.mark.parametrize("bits", [2048, 4096])
@pytest.mark.parametrize("cutoff", [128, 1024])
def test_matched_controls(bits: int, cutoff: int) -> None:
    matrix = cases(bits, 17001)
    assert matrix[:-3] == populated_cases(bits, 17001)
    for case in matrix[-3:]:
        cache = MemoCache(cutoff)
        x, y = case.first
        a, b = case.second
        assert x * y < 0
        assert case.target is not None
        assert adaptive_multiply_iterative(x, y, cache) == x * y
        target = cache.peek(*case.target)
        if case.label == "root-hit":
            assert a * b > 0
            assert target is cache.peek(a, b)
            expected = True
        else:
            ratio = int(case.label[0])
            assert a * b < 0
            assert b.bit_length() == ratio * a.bit_length() == bits
            assert cache.peek(a, b) is None
            expected = a.bit_length() > cutoff and a.bit_length() // 2 >= cache.min_cache_bits
        assert (target is not None) == expected
        hints = PlannerCacheSynopsis(())
        assert adaptive_multiply_iterative(a, b, cache, synopsis=hints) == a * b
        if target is not None:
            assert target.exec_hits == 1
