# Copyright (c) 2021-2026 John "ComputerCraftr" Studnicka
"""Bounded cache-aware selection of multiplication splits."""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from karatsuba.baseline import KaratsubaStats
    from karatsuba.memo_cache import MemoCache, MemoEntry
    from karatsuba.planner import PlannerCacheSynopsis

_LIMB_BITS = 16
_KARATSUBA = 2
_TOOM = 3
_MAX_WIDTHS = 3


def _cost(kind: int, shift: int, max_bits: int) -> tuple[float, float, float]:
    # Both algorithms send children to the same mixed engine. Use a common
    # exponent between log2(3) and log3(5) so their costs stay comparable.
    low = (shift / _LIMB_BITS) ** 1.5
    high = ((max_bits - shift * (kind - 1)) / _LIMB_BITS) ** 1.5
    # At Toom's three interior evaluation points, allow for interpolation.
    interior = max(low, high) * (1 if kind == _KARATSUBA else 3.1)
    return low + high + interior, low, high


def _candidates(
    widths: tuple[int, ...], small: int, large: int, *, legal_toom: bool
) -> set[tuple[int, int]]:
    candidates: set[tuple[int, int]] = set()
    for width in widths[:_MAX_WIDTHS]:
        if not _LIMB_BITS <= width < small * _LIMB_BITS:
            continue
        for shift in (width, small * _LIMB_BITS - width):
            if _LIMB_BITS <= shift < small * _LIMB_BITS:
                candidates.add((_KARATSUBA, shift))
        if legal_toom:
            # High Toom chunks start at twice the split width.
            for shift in (
                width,
                (small * _LIMB_BITS - width) // 2,
                (large * _LIMB_BITS - width) // 2,
            ):
                if (
                    shift % _LIMB_BITS == 0
                    and (large + 2) // 3 * _LIMB_BITS <= shift <= (small - 1) // 2 * _LIMB_BITS
                ):
                    candidates.add((_TOOM, shift))
    return candidates


def choose_split(  # noqa: PLR0913, C901 -- score one bounded set per node
    x: int,
    y: int,
    cache: MemoCache,
    synopsis: PlannerCacheSynopsis | None,
    toom3_min_bits: int,
    *,
    stats: KaratsubaStats | None = None,
    record_probes: bool = True,
) -> tuple[int, int]:
    """Choose an algorithm and shift for positive, non-base operands.

    Width hints are advisory. Every proposed reuse is verified against the cache.
    """
    bx, by = x.bit_length(), y.bit_length()
    dx = (bx + _LIMB_BITS - 1) // _LIMB_BITS
    dy = (by + _LIMB_BITS - 1) // _LIMB_BITS
    small, large = (dx, dy) if dx <= dy else (dy, dx)
    toom_limbs = (large + 2) // 3
    toom_shift = toom_limbs * _LIMB_BITS
    legal_toom = bx >= toom3_min_bits and by >= toom3_min_bits and 2 * toom_limbs < small
    fallback = (_TOOM, toom_shift) if legal_toom else (_KARATSUBA, small // 2 * _LIMB_BITS)
    if not cache.enabled or not synopsis or not synopsis.valuable_widths:
        return fallback

    candidates = _candidates(synopsis.valuable_widths, small, large, legal_toom=legal_toom)
    candidates.discard(fallback)
    if not candidates:
        return fallback

    # Probe each exact pair only once, including pairs shared by different splits.
    probes: dict[tuple[int, int], MemoEntry | None] = {}

    def probe(a: int, b: int) -> MemoEntry | None:
        if a.bit_length() < cache.min_cache_bits or b.bit_length() < cache.min_cache_bits:
            return None
        key = (a, b) if a <= b else (b, a)
        if key not in probes:
            probes[key] = cache.get(a, b, is_plan_probe=True) if record_probes else cache.peek(a, b)
        return probes[key]

    best = fallback
    best_score = _cost(*fallback, max(bx, by))[0]
    # Include savings already available at the default split before moving it.
    if stats is not None:
        stats.candidate_plans_evaluated += len(candidates) + 1
    for kind, shift in (fallback, *sorted(candidates)):
        mask = (1 << shift) - 1
        low_hit = probe(x & mask, y & mask)
        high_hit = probe(x >> (shift * (kind - 1)), y >> (shift * (kind - 1)))
        if low_hit is None and high_hit is None:
            continue
        score, low_cost, high_cost = _cost(kind, shift, max(bx, by))
        if low_hit is not None:
            score -= min(low_cost, low_hit.recompute_work)
        if high_hit is not None:
            score -= min(high_cost, high_hit.recompute_work)
        if score < best_score:
            best, best_score = (kind, shift), score
    if stats is not None:
        stats.adaptive_plans_selected += best != fallback
        stats.adaptive_plans_rejected += best == fallback
    return best
