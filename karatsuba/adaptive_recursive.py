# Copyright (c) 2021-2026 John "ComputerCraftr" Studnicka
"""Recursive cache-aware multiplication using adaptive bit splits."""

from __future__ import annotations

from collections.abc import Callable
from time import perf_counter_ns
from typing import TYPE_CHECKING

from karatsuba.adaptive_multiply import _MIN_SEARCH_BITS
from karatsuba.baseline import number_base_bit_shift
from karatsuba.hybrid_stats import HybridMultiplicationStats
from karatsuba.planner import PlannerCacheSynopsis
from karatsuba.splits import choose_split
from karatsuba.toom3 import interpolate

if TYPE_CHECKING:
    from karatsuba.baseline import KaratsubaStats
    from karatsuba.memo_cache import MemoCache


_K2, _T3 = 2, 3
type _Recurse = Callable[[int, int, int, _Recurse], tuple[int, int]]


def _record_split(
    stats: KaratsubaStats, hints: PlannerCacheSynopsis | None, kind: int, shift: int
) -> None:
    stats.splits += 1
    stats.nodes_encountered += 1
    if hints and hints.valuable_widths:
        stats.nodes_eligible += 1
        stats.planner_invocations += 1
    else:
        stats.planner_bypasses += 1
    if isinstance(stats, HybridMultiplicationStats):
        stats.karatsuba_nodes += kind == _K2
        stats.toom3_nodes += kind == _T3
        stats.split_counts[kind, shift] = stats.split_counts.get((kind, shift), 0) + 1


def adaptive_multiply_recursive(  # noqa: PLR0913
    multiplicand: int,
    multiplier: int,
    cache: MemoCache,
    stats: KaratsubaStats | None = None,
    *,
    synopsis: PlannerCacheSynopsis | None = None,
    toom3_min_bits: int = 512,
) -> int:
    """Multiply with recursive splitting and the same cache policy as the stack engine.

    Statistics count recursive nodes and depth. Explicit stack counters are unused.
    """
    if not multiplicand or not multiplier:
        return 0
    x, y = abs(multiplicand), abs(multiplier)
    if stats is not None:
        stats.eval_nodes += 1
        stats.max_tree_depth = max(stats.max_tree_depth, 1)
    if cache.enabled:
        entry = cache.get(x, y)
        if entry is not None:
            return -entry.product if (multiplicand < 0) != (multiplier < 0) else entry.product
    cutoff = max(cache.cutoff_bits, number_base_bit_shift)
    bx, by = x.bit_length(), y.bit_length()
    if bx <= cutoff or by <= cutoff:
        result = multiplicand * multiplier
        work = ((bx + 15) >> 4) * ((by + 15) >> 4)
        if stats is not None:
            stats.base_multiplications += 1
            stats.base_limb_products += work
        if cache.enabled:
            cache.insert(x, y, abs(result), work)
        return result
    result = _multiply_nonbase(x, y, cache, stats, synopsis, toom3_min_bits, cutoff)
    return -result if (multiplicand < 0) != (multiplier < 0) else result


def _multiply_nonbase(  # noqa: C901, PLR0913, PLR0915, PLR0917 -- share state across child calls
    x: int,
    y: int,
    cache: MemoCache,
    stats: KaratsubaStats | None,
    synopsis: PlannerCacheSynopsis | None,
    toom3_min_bits: int,
    cutoff: int,
) -> int:
    """Set up shared recursive state only after the root checks have missed."""
    if synopsis is None and len(cache):
        synopsis = PlannerCacheSynopsis.recent(cache)
    floor = cache.min_cache_bits

    # Passing the callable explicitly avoids a cycle retaining the cache.
    def recurse(a: int, b: int, depth: int, rec: _Recurse) -> tuple[int, int]:
        if stats is not None and depth != 1:
            stats.eval_nodes += 1
            stats.max_tree_depth = max(stats.max_tree_depth, depth)
        bx, by = a.bit_length(), b.bit_length()
        admit = cache.enabled and (depth == 1 or (bx >= floor and by >= floor))
        if admit and depth != 1:
            hit = cache.get(a, b)
            if hit is not None:
                return hit.product, hit.recompute_work
        if bx <= cutoff or by <= cutoff:
            product = a * b
            work = ((bx + 15) >> 4) * ((by + 15) >> 4)
            if stats is not None:
                stats.base_multiplications += 1
                stats.base_limb_products += work
        else:
            hints = synopsis if bx >= _MIN_SEARCH_BITS and by >= _MIN_SEARCH_BITS else None
            if stats is None:
                kind, shift = choose_split(a, b, cache, hints, toom3_min_bits)
            else:
                start = perf_counter_ns()
                kind, shift = choose_split(a, b, cache, hints, toom3_min_bits, stats=stats)
                stats.planner_time_ns += perf_counter_ns() - start
                _record_split(stats, hints, kind, shift)
            mask = (1 << shift) - 1
            a0, b0 = a & mask, b & mask
            a1, b1 = a >> shift, b >> shift
            p0, w0 = rec(a0, b0, depth + 1, rec)
            if kind == _K2:
                p1, w1 = rec(a0 + a1, b0 + b1, depth + 1, rec)
                p2, w2 = rec(a1, b1, depth + 1, rec)
                product = (p2 << (2 * shift)) + ((p1 - p2 - p0) << shift) + p0
                work = w0 + w1 + w2
            else:
                a2, b2 = a1 >> shift, b1 >> shift
                a1, b1 = a1 & mask, b1 & mask
                p1, w1 = rec(a0 + a1 + a2, b0 + b1 + b2, depth + 1, rec)
                na, nb = a0 - a1 + a2, b0 - b1 + b2
                pn, wn = rec(abs(na), abs(nb), depth + 1, rec)
                if (na < 0) != (nb < 0):
                    pn = -pn
                p2, w2 = rec(a0 + 2 * a1 + 4 * a2, b0 + 2 * b1 + 4 * b2, depth + 1, rec)
                p4, w4 = rec(a2, b2, depth + 1, rec)
                product = interpolate(shift, (p0, p1, pn, p2, p4))
                work = w0 + w1 + wn + w2 + w4
        if admit:
            cache.insert(a, b, product, work)
        return product, work

    return recurse(x, y, 1, recurse)[0]
