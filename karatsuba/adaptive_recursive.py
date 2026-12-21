# Copyright (c) 2021-2026 John "ComputerCraftr" Studnicka
"""Recursive cache-aware multiplication using adaptive bit splits."""

from __future__ import annotations

from typing import TYPE_CHECKING

from karatsuba.adaptive_multiply import _MIN_SEARCH_BITS, adaptive_multiply_iterative
from karatsuba.baseline import number_base_bit_shift
from karatsuba.planner import PlannerCacheSynopsis
from karatsuba.splits import choose_split
from karatsuba.toom3 import interpolate

if TYPE_CHECKING:
    from collections.abc import Callable

    from karatsuba.baseline import KaratsubaStats
    from karatsuba.memo_cache import MemoCache


type _Recurse = Callable[[int, int, int, _Recurse], tuple[int, int]]


def adaptive_multiply_recursive(  # noqa: PLR0913, C901, PLR0915
    multiplicand: int,
    multiplier: int,
    cache: MemoCache,
    stats: KaratsubaStats | None = None,
    *,
    synopsis: PlannerCacheSynopsis | None = None,
    toom3_min_bits: int = 512,
) -> int:
    """Multiply with recursive splitting and the same cache policy as the stack engine.

    Instrumented calls use the stack engine, including its stack-specific counters.
    """
    if stats is not None:
        return adaptive_multiply_iterative(
            multiplicand,
            multiplier,
            cache,
            stats,
            synopsis=synopsis,
            toom3_min_bits=toom3_min_bits,
        )
    if not multiplicand or not multiplier:
        return 0
    x, y = abs(multiplicand), abs(multiplier)
    negative = (multiplicand < 0) != (multiplier < 0)
    if cache.enabled:
        entry = cache.get(x, y)
        if entry is not None:
            return -entry.product if negative else entry.product
    cutoff = max(cache.cutoff_bits, number_base_bit_shift)
    bx, by = x.bit_length(), y.bit_length()
    if bx <= cutoff or by <= cutoff:
        result = x * y
        if cache.enabled:
            cache.insert(x, y, result, ((bx + 15) >> 4) * ((by + 15) >> 4))
        return -result if negative else result
    if synopsis is None and len(cache):
        synopsis = PlannerCacheSynopsis.recent(cache)
    floor = cache.min_cache_bits

    def recurse(a: int, b: int, depth: int, rec: _Recurse) -> tuple[int, int]:
        bx, by = a.bit_length(), b.bit_length()
        admit = cache.enabled and (depth == 1 or (bx >= floor and by >= floor))
        if admit and depth != 1:
            hit = cache.get(a, b)
            if hit is not None:
                return hit.product, hit.recompute_work
        if bx <= cutoff or by <= cutoff:
            product = a * b
            work = ((bx + 15) >> 4) * ((by + 15) >> 4)
        else:
            hints = synopsis if bx >= _MIN_SEARCH_BITS and by >= _MIN_SEARCH_BITS else None
            kind, shift = choose_split(a, b, cache, hints, toom3_min_bits)
            mask = (1 << shift) - 1
            a0, b0 = a & mask, b & mask
            a1, b1 = a >> shift, b >> shift
            p0, w0 = rec(a0, b0, depth + 1, rec)
            if kind == 2:  # noqa: PLR2004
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

    result, _ = recurse(x, y, 1, recurse)
    return -result if negative else result
