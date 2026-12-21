# Copyright (c) 2021-2026 John "ComputerCraftr" Studnicka
"""Bounded cache-aware selection of multiplication splits."""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from karatsuba.memo_cache import MemoCache, MemoEntry
    from karatsuba.planner import PlannerCacheSynopsis

_LIMB_BITS = 16
_KARATSUBA = 2
_TOOM = 3
_MAX_WIDTHS = 8


def _cost(kind: int, shift: int, max_bits: int) -> tuple[float, float, float]:
    exponent = 1.585 if kind == _KARATSUBA else 1.465
    chunk = max(shift, max_bits - shift * (kind - 1))
    low = (shift / _LIMB_BITS) ** exponent
    high = (chunk / _LIMB_BITS) ** exponent
    total = low + 2 * high if kind == _KARATSUBA else 5 * high
    return total, low, high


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


def choose_split(
    x: int,
    y: int,
    cache: MemoCache,
    synopsis: PlannerCacheSynopsis | None,
    toom3_min_bits: int,
) -> tuple[int, int]:
    """Choose an algorithm and shift for positive, non-base operands.

    Width hints are advisory. Every proposed reuse is verified against the cache.
    """
    bx, by = x.bit_length(), y.bit_length()
    dx = (bx + _LIMB_BITS - 1) // _LIMB_BITS
    dy = (by + _LIMB_BITS - 1) // _LIMB_BITS
    small, large = min(dx, dy), max(dx, dy)
    toom_shift = ((large + 2) // 3) * _LIMB_BITS
    legal_toom = min(bx, by) >= toom3_min_bits and (large + 2) // 3 <= (small - 1) // 2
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
        key = (a, b) if a <= b else (b, a)
        if key not in probes:
            probes[key] = cache.get(a, b, is_plan_probe=True)
        return probes[key]

    best = fallback
    best_score = _cost(*fallback, max(bx, by))[0]
    for kind, shift in sorted(candidates):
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
    return best
