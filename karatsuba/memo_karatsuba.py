"""
Copyright (c) 2021-2026 John "ComputerCraftr" Studnicka

Memoized Iterative and Recursive Karatsuba multiplication implementations
using MemoCache for exact fixed-tree memoization.
"""

from karatsuba.baseline import KaratsubaStats, number_base_bit_shift
from karatsuba.memo_cache import MemoCache


def _memo_karatsuba_multiply_iterative_fast(
    x: int, y: int, cache: MemoCache
) -> tuple[int, int]:
    cutoff_bits = cache.cutoff_bits
    stack: list[tuple[int, int, int] | tuple[int, int, int, int, int]] = [(1, x, y)]
    val_stack: list[tuple[int, int]] = []

    while stack:
        item = stack.pop()
        if len(item) == 3:
            cx, cy = item[1], item[2]
            centry = cache.get(cx, cy)
            if centry is not None:
                val_stack.append((centry.product, centry.recompute_work))
            else:
                cbx, cby = cx.bit_length(), cy.bit_length()
                if (
                    cbx <= cutoff_bits
                    or cby <= cutoff_bits
                    or cbx <= number_base_bit_shift
                    or cby <= number_base_bit_shift
                ):
                    clx = (cbx + number_base_bit_shift - 1) // number_base_bit_shift
                    cly = (cby + number_base_bit_shift - 1) // number_base_bit_shift
                    cprod = cx * cy
                    ccw = clx * cly
                    cache.insert(cx, cy, cprod, ccw)
                    val_stack.append((cprod, ccw))
                else:
                    cd1 = (cbx + number_base_bit_shift - 1) // number_base_bit_shift
                    cd2 = (cby + number_base_bit_shift - 1) // number_base_bit_shift
                    m2 = min(cd1, cd2) >> 1
                    if m2 == 0:
                        clx = (cbx + number_base_bit_shift - 1) // number_base_bit_shift
                        cly = (cby + number_base_bit_shift - 1) // number_base_bit_shift
                        cprod = cx * cy
                        ccw = clx * cly
                        cache.insert(cx, cy, cprod, ccw)
                        val_stack.append((cprod, ccw))
                    else:
                        m2_shift = m2 * number_base_bit_shift
                        m_shift = m2_shift << 1
                        mask = (1 << m2_shift) - 1
                        high1 = cx >> m2_shift
                        low1 = cx & mask
                        high2 = cy >> m2_shift
                        low2 = cy & mask

                        stack.append((0, m_shift, m2_shift, cx, cy))
                        stack.append((1, high1, high2))
                        stack.append((1, low1 + high1, low2 + high2))
                        stack.append((1, low1, low2))
        else:
            m_shift, m2_shift, cx, cy = item[1], item[2], item[3], item[4]
            z2, w2 = val_stack.pop()
            z1, w1 = val_stack.pop()
            z0, w0 = val_stack.pop()

            cprod = (z2 << m_shift) + ((z1 - z2 - z0) << m2_shift) + z0
            ccw = w0 + w1 + w2
            cache.insert(cx, cy, cprod, ccw)
            val_stack.append((cprod, ccw))

    return val_stack[0]


def _memo_karatsuba_multiply_iterative_stats(
    x: int, y: int, cache: MemoCache, stats: KaratsubaStats
) -> tuple[int, int]:
    cutoff_bits = cache.cutoff_bits
    stack: list[tuple[int, int, int, int] | tuple[int, int, int, int, int, int]] = [
        (1, x, y, 1)
    ]
    val_stack: list[tuple[int, int]] = []

    while stack:
        stats.max_frame_stack_size = max(stats.max_frame_stack_size, len(stack))
        stats.max_val_stack_size = max(stats.max_val_stack_size, len(val_stack))

        item = stack.pop()
        if len(item) == 4:
            cx, cy, depth = item[1], item[2], item[3]
            stats.eval_nodes += 1
            stats.max_tree_depth = max(stats.max_tree_depth, depth)

            centry = cache.get(cx, cy)
            if centry is not None:
                val_stack.append((centry.product, centry.recompute_work))
            else:
                cbx, cby = cx.bit_length(), cy.bit_length()
                if (
                    cbx <= cutoff_bits
                    or cby <= cutoff_bits
                    or cbx <= number_base_bit_shift
                    or cby <= number_base_bit_shift
                ):
                    stats.base_multiplications += 1
                    clx = (cbx + number_base_bit_shift - 1) // number_base_bit_shift
                    cly = (cby + number_base_bit_shift - 1) // number_base_bit_shift
                    ccw = clx * cly
                    stats.base_limb_products += ccw
                    cprod = cx * cy
                    cache.insert(cx, cy, cprod, ccw)
                    val_stack.append((cprod, ccw))
                else:
                    cd1 = (cbx + number_base_bit_shift - 1) // number_base_bit_shift
                    cd2 = (cby + number_base_bit_shift - 1) // number_base_bit_shift
                    m2 = min(cd1, cd2) >> 1
                    if m2 == 0:
                        stats.base_multiplications += 1
                        clx = (cbx + number_base_bit_shift - 1) // number_base_bit_shift
                        cly = (cby + number_base_bit_shift - 1) // number_base_bit_shift
                        ccw = clx * cly
                        stats.base_limb_products += ccw
                        cprod = cx * cy
                        cache.insert(cx, cy, cprod, ccw)
                        val_stack.append((cprod, ccw))
                    else:
                        stats.splits += 1
                        m2_shift = m2 * number_base_bit_shift
                        m_shift = m2_shift << 1
                        mask = (1 << m2_shift) - 1
                        high1 = cx >> m2_shift
                        low1 = cx & mask
                        high2 = cy >> m2_shift
                        low2 = cy & mask

                        stack.append((0, m_shift, m2_shift, cx, cy, depth))
                        stack.append((1, high1, high2, depth + 1))
                        stack.append((1, low1 + high1, low2 + high2, depth + 1))
                        stack.append((1, low1, low2, depth + 1))
        else:
            m_shift, m2_shift, cx, cy = item[1], item[2], item[3], item[4]
            z2, w2 = val_stack.pop()
            z1, w1 = val_stack.pop()
            z0, w0 = val_stack.pop()

            cprod = (z2 << m_shift) + ((z1 - z2 - z0) << m2_shift) + z0
            ccw = w0 + w1 + w2
            cache.insert(cx, cy, cprod, ccw)
            val_stack.append((cprod, ccw))

    return val_stack[0]


def _memo_karatsuba_multiply_recursive_fast(
    x: int, y: int, cache: MemoCache
) -> tuple[int, int]:
    entry = cache.get(x, y)
    if entry is not None:
        return (entry.product, entry.recompute_work)

    cutoff_bits = cache.cutoff_bits
    bx, by = x.bit_length(), y.bit_length()
    if (
        bx <= cutoff_bits
        or by <= cutoff_bits
        or bx <= number_base_bit_shift
        or by <= number_base_bit_shift
    ):
        lx = (bx + number_base_bit_shift - 1) // number_base_bit_shift
        ly = (by + number_base_bit_shift - 1) // number_base_bit_shift
        prod = x * y
        cw = lx * ly
        cache.insert(x, y, prod, cw)
        return (prod, cw)

    d1 = (bx + number_base_bit_shift - 1) // number_base_bit_shift
    d2 = (by + number_base_bit_shift - 1) // number_base_bit_shift
    m2 = min(d1, d2) >> 1
    if m2 == 0:
        lx = (bx + number_base_bit_shift - 1) // number_base_bit_shift
        ly = (by + number_base_bit_shift - 1) // number_base_bit_shift
        prod = x * y
        cw = lx * ly
        cache.insert(x, y, prod, cw)
        return (prod, cw)

    m2_shift = m2 * number_base_bit_shift
    m_shift = m2_shift << 1
    mask = (1 << m2_shift) - 1
    high1 = x >> m2_shift
    low1 = x & mask
    high2 = y >> m2_shift
    low2 = y & mask

    z0, w0 = _memo_karatsuba_multiply_recursive_fast(low1, low2, cache)
    z1, w1 = _memo_karatsuba_multiply_recursive_fast(low1 + high1, low2 + high2, cache)
    z2, w2 = _memo_karatsuba_multiply_recursive_fast(high1, high2, cache)

    prod = (z2 << m_shift) + ((z1 - z2 - z0) << m2_shift) + z0
    cw = w0 + w1 + w2
    cache.insert(x, y, prod, cw)
    return (prod, cw)


def _memo_karatsuba_multiply_recursive_stats(
    x: int, y: int, cache: MemoCache, stats: KaratsubaStats, depth: int = 1
) -> tuple[int, int]:
    stats.eval_nodes += 1
    stats.max_tree_depth = max(stats.max_tree_depth, depth)

    centry = cache.get(x, y)
    if centry is not None:
        return (centry.product, centry.recompute_work)

    cutoff_bits = cache.cutoff_bits
    bx, by = x.bit_length(), y.bit_length()
    if (
        bx <= cutoff_bits
        or by <= cutoff_bits
        or bx <= number_base_bit_shift
        or by <= number_base_bit_shift
    ):
        stats.base_multiplications += 1
        lx = (bx + number_base_bit_shift - 1) // number_base_bit_shift
        ly = (by + number_base_bit_shift - 1) // number_base_bit_shift
        cw = lx * ly
        stats.base_limb_products += cw
        prod = x * y
        cache.insert(x, y, prod, cw)
        return (prod, cw)

    d1 = (bx + number_base_bit_shift - 1) // number_base_bit_shift
    d2 = (by + number_base_bit_shift - 1) // number_base_bit_shift
    m2 = min(d1, d2) >> 1
    if m2 == 0:
        stats.base_multiplications += 1
        lx = (bx + number_base_bit_shift - 1) // number_base_bit_shift
        ly = (by + number_base_bit_shift - 1) // number_base_bit_shift
        cw = lx * ly
        stats.base_limb_products += cw
        prod = x * y
        cache.insert(x, y, prod, cw)
        return (prod, cw)

    stats.splits += 1
    m2_shift = m2 * number_base_bit_shift
    m_shift = m2_shift << 1
    mask = (1 << m2_shift) - 1
    high1 = x >> m2_shift
    low1 = x & mask
    high2 = y >> m2_shift
    low2 = y & mask

    z0, w0 = _memo_karatsuba_multiply_recursive_stats(
        low1, low2, cache, stats, depth + 1
    )
    z1, w1 = _memo_karatsuba_multiply_recursive_stats(
        low1 + high1, low2 + high2, cache, stats, depth + 1
    )
    z2, w2 = _memo_karatsuba_multiply_recursive_stats(
        high1, high2, cache, stats, depth + 1
    )

    prod = (z2 << m_shift) + ((z1 - z2 - z0) << m2_shift) + z0
    cw = w0 + w1 + w2
    cache.insert(x, y, prod, cw)
    return (prod, cw)


def memo_karatsuba_multiply_iterative(
    multiplicand: int,
    multiplier: int,
    cache: MemoCache,
    stats: KaratsubaStats | None = None,
) -> int:
    if multiplicand == 0 or multiplier == 0:
        return 0

    is_negative = (multiplicand < 0) ^ (multiplier < 0)
    x = abs(multiplicand)
    y = abs(multiplier)

    if stats is None:
        prod, _cw = _memo_karatsuba_multiply_iterative_fast(x, y, cache)
    else:
        prod, _cw = _memo_karatsuba_multiply_iterative_stats(x, y, cache, stats)

    return -prod if is_negative else prod


def memo_karatsuba_multiply_recursive(
    multiplicand: int,
    multiplier: int,
    cache: MemoCache,
    stats: KaratsubaStats | None = None,
) -> int:
    if multiplicand == 0 or multiplier == 0:
        return 0

    is_negative = (multiplicand < 0) ^ (multiplier < 0)
    x = abs(multiplicand)
    y = abs(multiplier)

    if stats is None:
        prod, _cw = _memo_karatsuba_multiply_recursive_fast(x, y, cache)
    else:
        prod, _cw = _memo_karatsuba_multiply_recursive_stats(x, y, cache, stats)

    return -prod if is_negative else prod
