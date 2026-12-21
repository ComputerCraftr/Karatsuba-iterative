"""Bounded cache-aware selection of multiplication splits."""

from karatsuba.memo_cache import MemoCache
from karatsuba.planner import PlannerCacheSynopsis

_LIMB_BITS = 16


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
    dx = (x.bit_length() + _LIMB_BITS - 1) // _LIMB_BITS
    dy = (y.bit_length() + _LIMB_BITS - 1) // _LIMB_BITS
    small, large = min(dx, dy), max(dx, dy)
    toom_shift = ((large + 2) // 3) * _LIMB_BITS
    legal_toom = min(x.bit_length(), y.bit_length()) >= toom3_min_bits and (large + 2) // 3 <= (small - 1) // 2
    fallback = (3, toom_shift) if legal_toom else (2, (small // 2) * _LIMB_BITS)
    if not cache.enabled or not synopsis or not synopsis.valuable_widths:
        return fallback

    # A coarse cost model penalizes unbalanced children before crediting a hit.
    # A bounded list makes planning cost independent of cache size.
    best = fallback
    best_score = float("inf")
    candidates = {fallback}
    for width in synopsis.valuable_widths[:8]:
        for shift in (width, small * _LIMB_BITS - width):
            if _LIMB_BITS <= shift < small * _LIMB_BITS:
                candidates.add((2, shift))
            if legal_toom and toom_shift <= shift <= ((small - 1) // 2) * _LIMB_BITS:
                candidates.add((3, shift))
    for kind, shift in sorted(candidates):
        mask = (1 << shift) - 1
        low_x, low_y = x & mask, y & mask
        high_x, high_y = x >> (shift * (kind - 1)), y >> (shift * (kind - 1))
        low_hit = cache.peek(low_x, low_y)
        high_hit = cache.peek(high_x, high_y)
        if (kind, shift) != fallback and low_hit is None and high_hit is None:
            continue
        # Approximate recursive work using the child widths; Toom has five children.
        exponent = 1.585 if kind == 2 else 1.465
        chunk = max(shift, max(x.bit_length(), y.bit_length()) - shift * (kind - 1))
        score = ((shift / _LIMB_BITS) ** exponent + 2 * (chunk / _LIMB_BITS) ** exponent) if kind == 2 else 5 * (chunk / _LIMB_BITS) ** exponent
        if low_hit is not None:
            score -= min((shift / _LIMB_BITS) ** exponent, low_hit.recompute_work)
        if high_hit is not None:
            score -= min((chunk / _LIMB_BITS) ** exponent, high_hit.recompute_work)
        if score < best_score:
            best, best_score = (kind, shift), score
    return best
