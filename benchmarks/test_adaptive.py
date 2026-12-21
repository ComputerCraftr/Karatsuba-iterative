"""Time the adaptive engine with fixed initial cache states."""

from typing import TYPE_CHECKING

import pytest

from benchmarks.compare import cases
from karatsuba import MemoCache, adaptive_multiply_iterative

if TYPE_CHECKING:
    from benchmarks import Benchmark


@pytest.mark.parametrize("bits", [256, 1024, 4096])
@pytest.mark.parametrize("label", ["cold-1to1", "warm-exact", "warm-aligned-low", "warm-off-low"])
def test_adaptive(benchmark: Benchmark, bits: int, label: str) -> None:
    _, x, y, seeds = next(case for case in cases(bits, 42) if case[0] == label)
    cache = MemoCache(cutoff_bits=128)

    def setup() -> None:
        cache.reset_all()
        for a, b in seeds:
            adaptive_multiply_iterative(a, b, cache)

    def run() -> int:
        return adaptive_multiply_iterative(x, y, cache)

    result = benchmark.pedantic(run, setup=setup, iterations=1, rounds=10)
    assert result == x * y
