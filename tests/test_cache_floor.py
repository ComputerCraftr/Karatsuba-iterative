from __future__ import annotations

from typing import TYPE_CHECKING

from karatsuba import HybridMultiplicationStats, MemoCache, PlannerCacheSynopsis
from karatsuba.adaptive_multiply import adaptive_multiply_iterative

if TYPE_CHECKING:
    from karatsuba.memo_cache import MemoEntry


class SpyCache(MemoCache):
    """Record every access initiated by the multiplication engine."""

    def __init__(self, cutoff_bits: int = 16, *, min_cache_bits: int | None = None) -> None:
        """Initialize a cache with access recording."""
        super().__init__(cutoff_bits, min_cache_bits=min_cache_bits)
        self.lookups: list[tuple[int, int]] = []
        self.planning: list[tuple[int, int]] = []
        self.writes: list[tuple[int, int]] = []

    def get(self, x: int, y: int, *, is_plan_probe: bool = False) -> MemoEntry | None:
        """Record and perform an execution lookup."""
        (self.planning if is_plan_probe else self.lookups).append((x, y))
        return super().get(x, y, is_plan_probe=is_plan_probe)

    def peek(self, x: int, y: int) -> MemoEntry | None:
        """Record and perform a planner lookup."""
        self.planning.append((x, y))
        return super().peek(x, y)

    def insert(self, x: int, y: int, product: int, recompute_work: int) -> MemoEntry:
        """Record and store an entry."""
        self.writes.append((x, y))
        return super().insert(x, y, product, recompute_work)


def test_floor_configuration() -> None:
    assert MemoCache(cutoff_bits=8).min_cache_bits == 32
    assert MemoCache(cutoff_bits=80).min_cache_bits == 160
    assert MemoCache(cutoff_bits=1024).min_cache_bits == 768
    assert MemoCache(cutoff_bits=80, min_cache_bits=0).min_cache_bits == 0
    assert MemoCache(cutoff_bits=80, min_cache_bits=50).min_cache_bits == 50


def test_small_root_write_and_caller_supplied_swapped_hit() -> None:
    cache = SpyCache(min_cache_bits=512)
    stats = HybridMultiplicationStats()
    assert adaptive_multiply_iterative(-19, 23, cache, stats) == -437
    assert cache.lookups == [(19, 23)]
    assert cache.writes == [(19, 23)]
    assert stats.base_multiplications == 1
    before = cache.exec_hits
    hit_stats = HybridMultiplicationStats()
    assert adaptive_multiply_iterative(23, -19, cache, hit_stats) == -437
    assert cache.exec_hits == before + 1
    assert hit_stats.base_multiplications == 0


def test_floor_filters_descendant_reads_writes_and_planner_probes() -> None:
    floor = 96
    cache = SpyCache(cutoff_bits=16, min_cache_bits=floor)
    x = (1 << 1023) + (1 << 255) + (1 << 95) + 7
    y = (1 << 1022) + (1 << 254) + (1 << 95) + 13
    hints = PlannerCacheSynopsis((64, 96, 128, 192))
    stats = HybridMultiplicationStats()
    assert adaptive_multiply_iterative(-x, y, cache, stats, synopsis=hints) == -x * y
    assert stats.splits > 1
    assert stats.base_multiplications > 0
    assert cache.lookups[0] == (x, y)
    assert all(min(a.bit_length(), b.bit_length()) >= floor for a, b in cache.lookups[1:])
    assert all(min(a.bit_length(), b.bit_length()) >= floor for a, b in cache.writes)
    assert cache.planning
    assert all(min(a.bit_length(), b.bit_length()) >= floor for a, b in cache.planning)
    assert all(
        min(a.bit_length(), b.bit_length()) >= floor for (a, b), _ in cache.entries_snapshot()
    )


def test_floor_boundary_and_unbalanced_root() -> None:
    cache = SpyCache(min_cache_bits=64)
    x = (1 << 63) + 3
    y = (1 << 63) + 5
    root = (1 << 128) + x
    other = (1 << 128) + y
    assert adaptive_multiply_iterative(root, other, cache, toom3_min_bits=99999) == root * other
    assert (x, y) in cache.lookups
    assert (x, y) in cache.writes
    cache.lookups.clear()
    cache.writes.clear()
    large = (1 << 500) + 3
    assert adaptive_multiply_iterative(-large, 7, cache) == -large * 7
    assert cache.lookups == [(large, 7)]
    assert cache.writes == [(large, 7)]


def test_zero_floor_preserves_tiny_descendants() -> None:
    cache = SpyCache(cutoff_bits=16, min_cache_bits=0)
    x = (1 << 63) + 3
    y = (1 << 63) + 7
    assert adaptive_multiply_iterative(x, y, cache, toom3_min_bits=99999) == x * y
    assert any(min(a.bit_length(), b.bit_length()) < 16 for a, b in cache.lookups[1:])
    assert any(min(a.bit_length(), b.bit_length()) < 16 for a, b in cache.writes)
