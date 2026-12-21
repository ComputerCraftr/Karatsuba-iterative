import random

from karatsuba import HybridMultiplicationStats, MemoCache, PlannerCacheSynopsis
from karatsuba.adaptive_multiply import adaptive_multiply_iterative


def test_random_sizes_and_signs() -> None:
    rng = random.Random(419)
    for bits in (1, 15, 16, 17, 31, 32, 33, 127, 255, 256, 257, 511, 512, 513, 1024):
        for ratio in (1, 2, 4):
            x = rng.getrandbits(bits)
            y = rng.getrandbits(max(1, bits // ratio))
            cache = MemoCache(cutoff_bits=32)
            for a, b in ((x, y), (-x, y), (x, -y), (-x, -y), (y, x), (0, y)):
                assert adaptive_multiply_iterative(a, b, cache) == a * b


def test_disabled_cache_and_cold_work() -> None:
    x = (1 << 510) + 123456789
    y = (1 << 509) + 987654321
    cache = MemoCache(cutoff_bits=32, enabled=False)
    stats = HybridMultiplicationStats()
    assert adaptive_multiply_iterative(x, y, cache, stats, toom3_min_bits=99999) == x * y
    assert len(cache) == 0
    enabled = MemoCache(cutoff_bits=32)
    assert adaptive_multiply_iterative(x, y, enabled, toom3_min_bits=99999) == x * y
    entry = enabled.peek(x, y)
    assert entry is not None
    assert entry.recompute_work == stats.base_limb_products


def test_exact_swapped_and_signed_cache_hits() -> None:
    x, y = (1 << 400) + 123, (1 << 390) + 456
    cache = MemoCache(cutoff_bits=32)
    assert adaptive_multiply_iterative(x, y, cache) == x * y
    hits = cache.exec_hits
    assert adaptive_multiply_iterative(-y, x, cache) == -x * y
    assert cache.exec_hits == hits + 1


def test_toom_negative_evaluation_reuses_magnitude() -> None:
    width = 192
    base = 1 << width
    # At -1, the first operand is negative and the second positive.
    x = base**2 + (base - 1) * base + 5
    y = (base - 2) * base**2 + base + 7
    neg_x = abs(5 - (base - 1) + 1)
    pos_y = 7 - 1 + (base - 2)
    cache = MemoCache(cutoff_bits=32)
    cache.insert(neg_x, pos_y, neg_x * pos_y, 1000)
    hits = cache.exec_hits
    stats = HybridMultiplicationStats()
    assert adaptive_multiply_iterative(x, y, cache, stats, toom3_min_bits=256) == x * y
    assert stats.toom3_nodes > 0
    assert cache.exec_hits > hits


def test_descendant_hit_and_stale_hint() -> None:
    rng = random.Random(71)
    low_x = rng.getrandbits(384) | (1 << 383)
    low_y = rng.getrandbits(384) | (1 << 383)
    child_x = (rng.getrandbits(640) | (1 << 639)) << 384 | low_x
    child_y = (rng.getrandbits(640) | (1 << 639)) << 384 | low_y
    x = (rng.getrandbits(1024) | (1 << 1023)) << 1024 | child_x
    y = (rng.getrandbits(1024) | (1 << 1023)) << 1024 | child_y
    cache = MemoCache(cutoff_bits=64)
    cache.insert(low_x, low_y, low_x * low_y, 10000)
    hints = PlannerCacheSynopsis.build_from_cache(cache)
    stats = HybridMultiplicationStats()
    assert (
        adaptive_multiply_iterative(x, y, cache, stats, synopsis=hints, toom3_min_bits=99999)
        == x * y
    )
    assert stats.split_counts.get((2, 384), 0) > 0
    assert cache.exec_hits > 0
    cache.clear_entries()
    stale = HybridMultiplicationStats()
    assert (
        adaptive_multiply_iterative(x, y, cache, stale, synopsis=hints, toom3_min_bits=99999)
        == x * y
    )
    assert stale.split_counts.get((2, 384), 0) == 0


def test_thresholds_and_partial_limb_inputs() -> None:
    for size in (127, 128, 129, 511, 512, 513, 767, 768, 769, 1535, 1536, 1537, 8192):
        x = (1 << size) - 1
        y = (1 << (size - 1)) + 1
        cache = MemoCache(cutoff_bits=128)
        stats = HybridMultiplicationStats()
        assert adaptive_multiply_iterative(x, -y, cache, stats) == -(x * y)
        assert stats.splits == stats.karatsuba_nodes + stats.toom3_nodes
        assert stats.splits == stats.planner_bypasses + stats.planner_invocations
        assert stats.splits == sum(stats.split_counts.values())
        assert (stats.splits > 0) == (size > 128)
        assert (stats.toom3_nodes > 0) == (size >= 512)


def test_default_search_switches_from_toom_to_cached_halves() -> None:
    rng = random.Random(1001)
    a, b = (rng.getrandbits(512) | (1 << 511) for _ in range(2))
    x, y = (1 << 1023) + a, (1 << 1023) + b
    cache = MemoCache(cutoff_bits=128)
    adaptive_multiply_iterative(a, b, cache)
    stats = HybridMultiplicationStats()
    assert adaptive_multiply_iterative(x, y, cache, stats) == x * y
    assert stats.split_counts[2, 512] == 1
    assert stats.adaptive_plans_selected >= 1
    assert cache.plan_hits > 0
    assert cache.exec_hits > 0
