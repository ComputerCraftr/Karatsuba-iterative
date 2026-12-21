import random
from dataclasses import asdict

import pytest

from karatsuba import (
    HybridMultiplicationStats,
    MemoCache,
    PlannerCacheSynopsis,
    adaptive_multiply_iterative,
    adaptive_multiply_recursive,
)


def assert_cache_equal(left: MemoCache, right: MemoCache) -> None:
    assert left.entries_snapshot() == right.entries_snapshot()
    assert (left.exec_probes, left.exec_hits, left.plan_probes, left.plan_hits) == (
        right.exec_probes,
        right.exec_hits,
        right.plan_probes,
        right.plan_hits,
    )
    assert left.weighted_work_avoided == right.weighted_work_avoided
    assert left.total_retained_bytes == right.total_retained_bytes
    assert left.access_epoch == right.access_epoch


def assert_stats_equal(left: HybridMultiplicationStats, right: HybridMultiplicationStats) -> None:
    left_values = asdict(left)
    right_values = asdict(right)
    # Time and stack high-water marks describe different execution mechanisms.
    for name in ("planner_time_ns", "max_frame_stack_size", "max_val_stack_size"):
        del left_values[name]
        del right_values[name]
    assert left_values == right_values


@pytest.mark.parametrize("with_stats", [False, True])
@pytest.mark.parametrize(
    ("cutoff", "floor", "enabled"), [(16, 0, True), (128, 256, True), (32, 0, False)]
)
def test_parity_for_signs_ratios_and_reuse(
    with_stats: bool,  # noqa: FBT001
    cutoff: int,
    floor: int,
    enabled: bool,  # noqa: FBT001
) -> None:
    rng = random.Random(193)
    left = MemoCache(cutoff, enabled=enabled, min_cache_bits=floor)
    right = MemoCache(cutoff, enabled=enabled, min_cache_bits=floor)
    for bits, ratio in ((0, 1), (17, 1), (128, 1), (513, 1), (1024, 2), (1024, 4)):
        x = rng.getrandbits(bits)
        y = rng.getrandbits(bits // ratio)
        for a, b in ((x, y), (-x, y), (y, -x), (-y, -x)):
            first = HybridMultiplicationStats() if with_stats else None
            second = HybridMultiplicationStats() if with_stats else None
            assert adaptive_multiply_iterative(a, b, left, first) == a * b
            assert adaptive_multiply_recursive(a, b, right, second) == a * b
            assert_cache_equal(left, right)
            if first is not None and second is not None:
                assert_stats_equal(first, second)


@pytest.mark.parametrize("with_stats", [False, True])
@pytest.mark.parametrize("explicit_hints", [False, True])
def test_descendant_cache_hit(with_stats: bool, explicit_hints: bool) -> None:  # noqa: FBT001
    rng = random.Random(71)
    low_x = rng.getrandbits(384) | (1 << 383)
    low_y = rng.getrandbits(384) | (1 << 383)
    child_x = (rng.getrandbits(640) | (1 << 639)) << 384 | low_x
    child_y = (rng.getrandbits(640) | (1 << 639)) << 384 | low_y
    x = (rng.getrandbits(1024) | (1 << 1023)) << 1024 | child_x
    y = (rng.getrandbits(1024) | (1 << 1023)) << 1024 | child_y
    left = MemoCache(64, min_cache_bits=0)
    right = MemoCache(64, min_cache_bits=0)
    for cache in (left, right):
        cache.insert(low_x, low_y, low_x * low_y, 10000)
    hints = PlannerCacheSynopsis.build_from_cache(left) if explicit_hints else None
    first = HybridMultiplicationStats() if with_stats else None
    second = HybridMultiplicationStats() if with_stats else None
    assert (
        adaptive_multiply_iterative(x, y, left, first, synopsis=hints, toom3_min_bits=99999)
        == x * y
    )
    assert (
        adaptive_multiply_recursive(x, y, right, second, synopsis=hints, toom3_min_bits=99999)
        == x * y
    )
    entry = left.peek(low_x, low_y)
    assert entry is not None
    assert entry.exec_hits > 0
    assert_cache_equal(left, right)
    if first is not None and second is not None:
        assert first.split_counts.get((2, 384), 0) > 0
        assert_stats_equal(first, second)


def test_negative_toom_evaluation_and_later_reuse() -> None:
    base = 1 << 192
    x = base**2 + (base - 1) * base + 5
    y = (base - 2) * base**2 + base + 7
    x_eval, y_eval = abs(5 - (base - 1) + 1), 7 - 1 + (base - 2)
    left, right = MemoCache(32, min_cache_bits=0), MemoCache(32, min_cache_bits=0)
    for cache in (left, right):
        cache.insert(x_eval, y_eval, x_eval * y_eval, 1000)
    first, second = HybridMultiplicationStats(), HybridMultiplicationStats()
    assert adaptive_multiply_iterative(x, y, left, first, toom3_min_bits=256) == x * y
    assert adaptive_multiply_recursive(x, y, right, second, toom3_min_bits=256) == x * y
    assert first.toom3_nodes > 0
    assert left.exec_hits > 0
    assert_cache_equal(left, right)
    assert_stats_equal(first, second)
    assert adaptive_multiply_iterative(-y_eval, x_eval, left) == -x_eval * y_eval
    assert adaptive_multiply_recursive(-y_eval, x_eval, right) == -x_eval * y_eval
    assert_cache_equal(left, right)
