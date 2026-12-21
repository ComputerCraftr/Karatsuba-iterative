"""Measure unbounded production cache growth and separate FIFO pressure."""

import json
import random
import sys
from statistics import median
from time import perf_counter_ns
from typing import TYPE_CHECKING

from benchmarks.release_audit import FifoCache
from karatsuba import (
    HybridMultiplicationStats,
    MemoCache,
    PlannerCacheSynopsis,
    adaptive_multiply_iterative,
)

if TYPE_CHECKING:
    from collections.abc import Iterator

WIDTHS = tuple(range(128, 4097, 16))
CAPACITY = 1024
SEEDS = (71, 83, 101)


def number(rng: random.Random, bits: int) -> int:
    """Return a positive operand of exactly the requested length."""
    return rng.getrandbits(bits) | (1 << (bits - 1))


def unrelated(seed: int, count: int) -> list[tuple[int, int, int]]:
    """Cycle through all legal limb widths, with no dependency on the query."""
    rng = random.Random(seed + 3000)
    pairs = []
    for index in range(count):
        width = WIDTHS[index % len(WIDTHS)]
        x = number(rng, width)
        y = number(rng, width)
        pairs.append((x, y, x * y))
    return pairs


def populated(mode: str, pairs: list[tuple[int, int, int]]) -> MemoCache:
    """Create fresh state outside the clock without modifying production ownership."""
    cache = FifoCache(128, CAPACITY) if mode == "fifo" else MemoCache(128)
    for u, v, p in pairs:
        cache.insert(u, v, p, (u.bit_length() // 16) ** 2)
    assert len(cache) == len(pairs)
    return cache


def widths(cache: MemoCache) -> int:
    """Count distinct live limb widths from the current entries."""
    return len({(n.bit_length() + 15) // 16 for pair, _ in cache.entries_snapshot() for n in pair})


def pressure(seed: int, mode: str, count: int) -> dict[str, object]:
    """Measure a signed miss against one initial population."""
    pairs = unrelated(seed, count)
    rng = random.Random(seed)
    x, y = -number(rng, 4096), number(rng, 4096)
    samples = []
    for _ in range(8):
        cache = populated(mode, pairs)
        start = perf_counter_ns()
        hints = PlannerCacheSynopsis.build_from_cache(cache) if mode == "full" else None
        value = adaptive_multiply_iterative(x, y, cache, synopsis=hints)
        samples.append(perf_counter_ns() - start)
        assert value == x * y
    cache = populated(mode, pairs)
    initial = widths(cache)
    stats = HybridMultiplicationStats()
    hints = PlannerCacheSynopsis.build_from_cache(cache) if mode == "full" else None
    assert adaptive_multiply_iterative(x, y, cache, stats, synopsis=hints) == x * y
    evictions = cache.evictions if isinstance(cache, FifoCache) else 0
    assert cache.exec_hits == cache.plan_hits == 0
    assert len(cache) + evictions == count + cache.exec_probes
    return {
        "seed": seed,
        "mode": mode,
        "initial": count,
        "final": len(cache),
        "widths_before": initial,
        "widths_after": widths(cache),
        "evictions": evictions,
        "execution_probes": cache.exec_probes,
        "planning_probes": cache.plan_probes,
        "execution_hits": cache.exec_hits,
        "planning_hits": cache.plan_hits,
        "samples_ns": samples[1:],
        "median_ns": median(samples[1:]),
    }


def trap(large: int, short: int, seed: int) -> dict[str, object]:
    """Preload a real low chunk at the wider operand's balanced Toom width."""
    rng = random.Random(seed)
    width = ((large + 47) // 48) * 16
    mask = (1 << width) - 1
    x, y = number(rng, large), number(rng, short)
    low = (x & mask, y & mask)
    cache = MemoCache(128)
    entry = cache.insert(*low, low[0] * low[1], width**2 // 256)
    stats = HybridMultiplicationStats()
    assert adaptive_multiply_iterative(-x, y, cache, stats) == -x * y
    root = next(iter(stats.split_counts))
    assert root[0] == 2
    return {
        "large": large,
        "short": short,
        "seed": seed,
        "lure": width,
        "chunks": [(n + width - 1) // width for n in (large, short)],
        "root": root,
        "lure_plan_hits": entry.plan_hits,
        "lure_exec_hits": entry.exec_hits,
        "all_exec_hits": cache.exec_hits,
        "descendant_toom": stats.toom3_nodes,
    }


def sweep() -> Iterator[dict[str, object]]:
    """Keep bounded stress rows separate from production rows."""
    for seed in SEEDS:
        for mode in ("default", "full"):
            for count in (0, 1, len(WIDTHS), 4 * len(WIDTHS), 16 * len(WIDTHS), 64 * len(WIDTHS)):
                yield pressure(seed, mode, count)
        for count in (CAPACITY - 400, CAPACITY - 1, CAPACITY):
            yield pressure(seed, "fifo", count)


if __name__ == "__main__":
    sys.stdout.write(
        json.dumps(
            {
                "sizes": list(sweep()),
                "traps": [trap(bits, 1024, seed) for bits in (2048, 3072, 4096) for seed in SEEDS],
            }
        )
    )
