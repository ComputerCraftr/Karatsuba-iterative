"""Validate matched-tree arithmetic, work and exact cache entries."""

import random

import pytest

from benchmarks.matched_exact import Counts, multiply
from karatsuba import MemoCache, adaptive_multiply_iterative, karatsuba_multiply_iterative
from karatsuba.planner import PlannerCacheSynopsis


@pytest.mark.parametrize("bits", [128, 511, 1024, 2048, 4096])
@pytest.mark.parametrize("cutoff", [128, 1024])
def test_matched_entries(bits: int, cutoff: int) -> None:
    """Mixed recursion matches public exact products and all stored work values."""
    rng = random.Random(bits + cutoff)
    x, y = rng.getrandbits(bits), rng.getrandbits(bits)
    actual, expected = MemoCache(cutoff_bits=cutoff), MemoCache(cutoff_bits=cutoff)
    assert multiply(-x, y, actual, tree="mixed", reads=True, writes=True) == -x * y
    assert adaptive_multiply_iterative(-x, y, expected, synopsis=PlannerCacheSynopsis(())) == -x * y
    left = {key: (v.product, v.recompute_work) for key, v in actual.entries_snapshot()}
    right = {key: (v.product, v.recompute_work) for key, v in expected.entries_snapshot()}
    assert left == right
    assert multiply(y, -x, actual, tree="mixed", reads=True, writes=True) == -x * y


@pytest.mark.parametrize("mode", [(False, False), (True, False), (False, True), (True, True)])
def test_k2_modes(mode: tuple[bool, bool]) -> None:
    """Every read and write control follows the same K2 multiplication tree."""
    x, y = (1 << 2047) + 513, (1 << 2015) + 377
    cache = MemoCache(cutoff_bits=128)
    counts = Counts()
    result = multiply(-x, y, cache, tree="k2", reads=mode[0], writes=mode[1], counts=counts)
    assert result == karatsuba_multiply_iterative(-x, y, cutoff_bits=128)
    assert counts.k2 > 0
    assert counts.toom == 0
