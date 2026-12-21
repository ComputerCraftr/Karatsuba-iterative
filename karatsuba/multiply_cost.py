# Copyright (c) 2021-2026 John "ComputerCraftr" Studnicka
"""Estimate work in 16-bit limb products."""

from functools import cache, lru_cache

from karatsuba.baseline import number_base_bit_shift


@lru_cache(maxsize=1024)
def estimate_cold_work_from_bits(bits_x: int, bits_y: int, cutoff_bits: int = 16) -> float:
    """Estimate cold Karatsuba work using operand widths."""
    if bits_x <= 0 or bits_y <= 0:
        return 0.0

    d1 = (bits_x + number_base_bit_shift - 1) // number_base_bit_shift
    d2 = (bits_y + number_base_bit_shift - 1) // number_base_bit_shift
    cutoff_limbs = max(1, cutoff_bits // number_base_bit_shift)

    @cache
    def _rec_limbs(l1: int, l2: int) -> float:
        if l1 <= cutoff_limbs or l2 <= cutoff_limbs:
            return float(l1 * l2)
        m2 = min(l1, l2) >> 1
        if m2 == 0:
            return float(l1 * l2)
        w0 = _rec_limbs(m2, m2)
        w1 = _rec_limbs(l1 - m2, l2 - m2)
        return w0 + 2 * w1

    return _rec_limbs(d1, d2)


def karatsuba_cold_work(
    x: int,
    y: int,
    cutoff_bits: int = 16,
    memo: dict[tuple[int, int], int] | None = None,
) -> int:
    """Count exact cold limb products under midpoint Karatsuba."""
    if x == 0 or y == 0:
        return 0

    ax, ay = abs(x), abs(y)
    if ax > ay:
        ax, ay = ay, ax

    key = (ax, ay)
    if memo is not None and key in memo:
        return memo[key]

    bx, by = ax.bit_length(), ay.bit_length()
    lx = (bx + number_base_bit_shift - 1) // number_base_bit_shift
    ly = (by + number_base_bit_shift - 1) // number_base_bit_shift

    if (
        bx <= cutoff_bits
        or by <= cutoff_bits
        or bx <= number_base_bit_shift
        or by <= number_base_bit_shift
    ):
        res = lx * ly
        if memo is not None:
            memo[key] = res
        return res

    m2 = lx >> 1
    m2_shift = m2 * number_base_bit_shift
    mask = (1 << m2_shift) - 1
    high1, low1 = ax >> m2_shift, ax & mask
    high2, low2 = ay >> m2_shift, ay & mask

    w0 = karatsuba_cold_work(low1, low2, cutoff_bits, memo)
    w1 = karatsuba_cold_work(low1 + high1, low2 + high2, cutoff_bits, memo)
    w2 = karatsuba_cold_work(high1, high2, cutoff_bits, memo)

    res = w0 + w1 + w2
    if memo is not None:
        memo[key] = res
    return res
