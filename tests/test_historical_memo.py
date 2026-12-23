"""Retain useful Phase 1 memoization invariants on supported engines."""

from __future__ import annotations

import random

import pytest

from karatsuba import (
    KaratsubaStats,
    MemoCache,
    adaptive_multiply_iterative,
    adaptive_multiply_recursive,
)
from karatsuba.planner import PlannerCacheSynopsis


def k2_cold_work(x: int, y: int, cutoff: int) -> int:
    """Independently count radix-2^16 leaf products in the midpoint K2 tree."""
    x, y = abs(x), abs(y)
    bx, by = x.bit_length(), y.bit_length()
    if min(bx, by) <= max(16, cutoff):
        return ((bx + 15) // 16) * ((by + 15) // 16)
    shift = min((bx + 15) // 16, (by + 15) // 16) // 2 * 16
    mask = (1 << shift) - 1
    low_x, low_y = x & mask, y & mask
    high_x, high_y = x >> shift, y >> shift
    return (
        k2_cold_work(low_x, low_y, cutoff)
        + k2_cold_work(low_x + high_x, low_y + high_y, cutoff)
        + k2_cold_work(high_x, high_y, cutoff)
    )


@pytest.mark.parametrize("cutoff", [16, 128, 1024])
@pytest.mark.parametrize("bits", [257, 1024, 1537])
def test_exact_k2_work_and_engine_parity(cutoff: int, bits: int) -> None:
    """Cold work is checked against a separate tree, not an algebraic identity."""
    rng = random.Random(bits + cutoff)
    x = rng.getrandbits(bits) | (1 << (bits - 1))
    y = rng.getrandbits(bits) | (1 << (bits - 1))
    expected_work = k2_cold_work(x, y, cutoff)
    entries = []
    for engine in (adaptive_multiply_iterative, adaptive_multiply_recursive):
        cache = MemoCache(cutoff_bits=cutoff)
        stats = KaratsubaStats()
        assert (
            engine(x, y, cache, stats, synopsis=PlannerCacheSynopsis(()), toom3_min_bits=1_000_000)
            == x * y
        )
        root = cache.peek(x, y)
        assert root is not None
        assert root.recompute_work == expected_work
        assert stats.base_limb_products + cache.weighted_work_avoided == expected_work
        entries.append((stats, cache))
    left, right = entries
    assert left[0].eval_nodes == right[0].eval_nodes
    assert left[0].splits == right[0].splits
    assert left[0].base_multiplications == right[0].base_multiplications
    assert left[0].base_limb_products == right[0].base_limb_products
    assert left[0].max_tree_depth == right[0].max_tree_depth
    assert left[1].exec_probes == right[1].exec_probes
    assert left[1].exec_hits == right[1].exec_hits
    assert left[1].weighted_work_avoided == right[1].weighted_work_avoided
    assert [(key, e.product, e.recompute_work) for key, e in left[1].entries_snapshot()] == [
        (key, e.product, e.recompute_work) for key, e in right[1].entries_snapshot()
    ]


def test_signed_swapped_root_hits_and_metrics() -> None:
    """All signs and operand orders share the exact cached magnitude and work."""
    x, y = (1 << 420) + 159, (1 << 389) + 71
    cache = MemoCache(cutoff_bits=128)
    assert adaptive_multiply_recursive(x, y, cache) == x * y
    root = cache.peek(x, y)
    assert root is not None
    expected_work = root.recompute_work
    count = len(cache)
    cache.reset_metrics()
    for engine in (adaptive_multiply_iterative, adaptive_multiply_recursive):
        for a, b in ((x, y), (-x, y), (x, -y), (-x, -y), (y, -x)):
            stats = KaratsubaStats()
            assert engine(a, b, cache, stats) == a * b
            assert stats.base_limb_products == 0
            assert stats.pruned_work_fraction(expected_work) == 1.0
    assert len(cache) == count
    assert cache.exec_probes == 10
    assert cache.exec_hits == 10
    assert cache.weighted_work_avoided == 10 * expected_work
    assert cache.plan_probes == 0


def test_toom_negative_evaluation_keeps_cache_unsigned() -> None:
    """An actual negative Toom evaluation stores its magnitude in both engines."""
    shift = 352
    high = 1 << (shift - 1)
    middle = (1 << shift) - 1
    x = 1 + (middle << shift) + (high << (2 * shift))
    y = 7 + (9 << shift) + (high << (2 * shift))
    eval_x, eval_y = 1 - middle + high, 7 - 9 + high
    assert eval_x < 0 < eval_y
    for engine in (adaptive_multiply_iterative, adaptive_multiply_recursive):
        cache = MemoCache(cutoff_bits=128, min_cache_bits=0)
        assert engine(x, y, cache, synopsis=PlannerCacheSynopsis(())) == x * y
        entry = cache.peek(eval_x, eval_y)
        assert entry is not None
        assert entry.product == abs(eval_x * eval_y)
        assert all(
            a >= 0 and b >= 0 and item.product >= 0 for (a, b), item in cache.entries_snapshot()
        )


@pytest.mark.parametrize("bits", [4096, 6144, 8192])
def test_deep_signed_toom_engines(bits: int) -> None:
    """Retain the donor's multilevel signed coverage on both current engines."""
    rng = random.Random(123 + bits)
    x, y = -rng.getrandbits(bits), rng.getrandbits(bits)
    for engine in (adaptive_multiply_iterative, adaptive_multiply_recursive):
        assert engine(x, y, MemoCache(cutoff_bits=128), toom3_min_bits=256) == x * y
