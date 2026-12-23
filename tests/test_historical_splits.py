"""Retain independent checks from the phase 2, 2.5 and 3 planner history."""

from __future__ import annotations

from functools import cache
from typing import TYPE_CHECKING

import pytest

from benchmarks import workload_generators
from karatsuba import (
    HybridMultiplicationStats,
    MemoCache,
    PlannerCacheSynopsis,
    adaptive_multiply_iterative,
    adaptive_multiply_recursive,
    karatsuba_cold_work,
)
from karatsuba.splits import choose_split

if TYPE_CHECKING:
    from collections.abc import Callable


@cache
def _exhaustive_frozen_cost(x: int, y: int, cached: frozenset[tuple[int, int]]) -> int:
    """Find minimum leaf limb work over all legal 16-bit Karatsuba splits.

    Cached products form a frozen set. Repeated child occurrences are counted
    each time, independent of the real engine's mutable cache.
    """
    x, y = sorted((x, y))
    if not x or not y or (x, y) in cached:
        return 0
    bx, by = x.bit_length(), y.bit_length()
    lx, ly = (bx + 15) // 16, (by + 15) // 16
    if min(bx, by) <= 16:
        return lx * ly
    costs = []
    for limbs in range(1, min(lx, ly)):
        shift = limbs * 16
        mask = (1 << shift) - 1
        x0, y0 = x & mask, y & mask
        x1, y1 = x >> shift, y >> shift
        children = ((x0, y0), (x1, y1), (x0 + x1, y0 + y1))
        costs.append(sum(_exhaustive_frozen_cost(a, b, cached) for a, b in children))
    return min(costs)


def test_exhaustive_small_frozen_split_oracle() -> None:
    """Check all legal root splits against an independent bounded oracle."""
    x = (1 << 63) + (17 << 32) + 123
    y = (1 << 62) + (29 << 32) + 321
    cached = frozenset({(123, 321)})
    optimum = _exhaustive_frozen_cost(x, y, cached)
    assert optimum > 0
    for shift in (16, 32, 48):
        mask = (1 << shift) - 1
        a0, b0, a1, b1 = x & mask, y & mask, x >> shift, y >> shift
        root_cost = sum(
            _exhaustive_frozen_cost(a, b, cached)
            for a, b in ((a0, b0), (a1, b1), (a0 + a1, b0 + b1))
        )
        assert root_cost >= optimum
    assert _exhaustive_frozen_cost(y, x, cached) == optimum


@pytest.mark.parametrize(
    "generator",
    [
        workload_generators.generate_workload_off_midpoint_lsb,
        workload_generators.generate_workload_off_midpoint_msb,
    ],
)
def test_historical_off_midpoint_products_and_accounting(
    generator: Callable[..., tuple[tuple[int, int], list[tuple[int, int]]]],
) -> None:
    """Retain original seeded cases without requiring the old planner choice."""
    (cx, cy), pairs = generator(count=1, total_bits=1536, cached_bits=512, seed=42)
    x, y = pairs[0]
    cache = MemoCache(cutoff_bits=16, min_cache_bits=0)
    cache.insert(cx, cy, cx * cy, karatsuba_cold_work(cx, cy))
    hints = PlannerCacheSynopsis.build_from_cache(cache)
    stats = HybridMultiplicationStats()
    assert (
        adaptive_multiply_iterative(x, y, cache, stats, synopsis=hints, toom3_min_bits=2048)
        == x * y
    )
    root = cache.peek(x, y)
    assert root is not None
    assert root.recompute_work == stats.base_limb_products + cache.weighted_work_avoided
    assert stats.planner_invocations + stats.planner_bypasses == stats.nodes_encountered
    assert stats.planner_invocations <= stats.nodes_eligible <= stats.nodes_encountered
    assert cache.plan_probes <= 32 * stats.planner_invocations


def test_phase25_karatsuba_choice_survives_toom_configuration() -> None:
    (cx, cy), pairs = workload_generators.generate_workload_off_midpoint_lsb(
        count=1, total_bits=1536, cached_bits=512, seed=42
    )
    x, y = pairs[0]
    cache = MemoCache(cutoff_bits=16)
    cache.insert(cx, cy, cx * cy, karatsuba_cold_work(cx, cy))
    hints = PlannerCacheSynopsis.build_from_cache(cache)
    kind, width = choose_split(x, y, cache, hints, 2048)
    assert kind == 2
    assert 0 < width < min(x.bit_length(), y.bit_length())
    assert choose_split(x, y, cache, hints, 4096) == (kind, width)


def test_historical_toom_eligibility_and_engine_parity() -> None:
    x, y = (1 << 1535) + (1 << 900) + 7, (1 << 1534) + (1 << 899) + 11
    cold = MemoCache(cutoff_bits=64)
    assert choose_split(x, y, cold, None, 512)[0] == 3
    iterative, recursive = MemoCache(cutoff_bits=64), MemoCache(cutoff_bits=64)
    assert adaptive_multiply_iterative(x, -y, iterative, toom3_min_bits=512) == -(x * y)
    assert adaptive_multiply_recursive(x, -y, recursive, toom3_min_bits=512) == -(x * y)
    assert iterative.peek(x, y) is not None
    assert recursive.peek(x, y) is not None
