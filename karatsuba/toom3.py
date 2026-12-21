"""Copyright (c) 2021-2026 John "ComputerCraftr" Studnicka.

Standalone Toom-3 multiplication with whole-subtree Karatsuba fallback.
Provides explicit recursive and stack-driven iterative engines.
"""

from karatsuba.baseline import (
    DEFAULT_CUTOFF_BITS,
    KaratsubaStats,
    _karatsuba_multiply_iterative_fast,
    _karatsuba_multiply_iterative_stats,
    _karatsuba_multiply_recursive_fast,
    _karatsuba_multiply_recursive_stats,
    number_base_bit_shift,
)


def is_toom3_eligible(d_max: int, d_min: int) -> bool:
    """Check whether the three-chunk geometry interval is legal."""
    m_min = (d_max + 2) // 3
    m_max = (d_min - 1) // 2
    return m_min <= m_max and m_min >= 1


def _toom3_multiply_recursive_fast(x: int, y: int, cutoff_bits: int) -> int:
    bx, by = x.bit_length(), y.bit_length()
    if (
        bx <= cutoff_bits
        or by <= cutoff_bits
        or bx <= number_base_bit_shift
        or by <= number_base_bit_shift
    ):
        return x * y

    d1 = (bx + number_base_bit_shift - 1) // number_base_bit_shift
    d2 = (by + number_base_bit_shift - 1) // number_base_bit_shift
    d_max, d_min = max(d1, d2), min(d1, d2)

    if not is_toom3_eligible(d_max, d_min):
        return _karatsuba_multiply_recursive_fast(x, y, cutoff_bits)

    m_limbs = (d_max + 2) // 3
    m_shift = m_limbs * number_base_bit_shift
    mask = (1 << m_shift) - 1

    x0 = x & mask
    x1 = (x >> m_shift) & mask
    x2 = x >> (2 * m_shift)

    y0 = y & mask
    y1 = (y >> m_shift) & mask
    y2 = y >> (2 * m_shift)

    v0_x, v0_y = x0, y0
    v1_x, v1_y = x0 + x1 + x2, y0 + y1 + y2
    vneg1_x, vneg1_y = x0 - x1 + x2, y0 - y1 + y2
    v2_x, v2_y = x0 + 2 * x1 + 4 * x2, y0 + 2 * y1 + 4 * y2
    vinf_x, vinf_y = x2, y2

    p0 = _toom3_multiply_recursive_fast(v0_x, v0_y, cutoff_bits)
    p1 = _toom3_multiply_recursive_fast(v1_x, v1_y, cutoff_bits)
    pneg1 = _toom3_multiply_recursive_fast(vneg1_x, vneg1_y, cutoff_bits)
    p2 = _toom3_multiply_recursive_fast(v2_x, v2_y, cutoff_bits)
    pinf = _toom3_multiply_recursive_fast(vinf_x, vinf_y, cutoff_bits)

    c0 = p0
    c4 = pinf

    num_c2 = p1 + pneg1
    c2_half, r_c2 = divmod(num_c2, 2)
    assert r_c2 == 0, f"Toom-3 interpolation c2 div2 remainder non-zero: {r_c2}"  # noqa: S101
    c2 = c2_half - c0 - c4

    num_s = p1 - pneg1
    s, r_s = divmod(num_s, 2)
    assert r_s == 0, f"Toom-3 interpolation s div2 remainder non-zero: {r_s}"  # noqa: S101

    num_t = p2 - c0 - 4 * c2 - 16 * c4
    t, r_t = divmod(num_t, 2)
    assert r_t == 0, f"Toom-3 interpolation t div2 remainder non-zero: {r_t}"  # noqa: S101

    num_c3 = t - s
    c3, r_c3 = divmod(num_c3, 3)
    assert r_c3 == 0, f"Toom-3 interpolation c3 div3 remainder non-zero: {r_c3}"  # noqa: S101

    c1 = s - c3

    return (
        c0 + (c1 << m_shift) + (c2 << (2 * m_shift)) + (c3 << (3 * m_shift)) + (c4 << (4 * m_shift))
    )


def _toom3_multiply_recursive_stats(
    x: int, y: int, cutoff_bits: int, stats: KaratsubaStats, depth: int = 1
) -> int:
    stats.eval_nodes += 1
    stats.max_tree_depth = max(stats.max_tree_depth, depth)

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
        stats.base_limb_products += lx * ly
        return x * y

    d1 = (bx + number_base_bit_shift - 1) // number_base_bit_shift
    d2 = (by + number_base_bit_shift - 1) // number_base_bit_shift
    d_max, d_min = max(d1, d2), min(d1, d2)

    if not is_toom3_eligible(d_max, d_min):
        return _karatsuba_multiply_recursive_stats(x, y, cutoff_bits, stats, depth)

    stats.splits += 1
    m_limbs = (d_max + 2) // 3
    m_shift = m_limbs * number_base_bit_shift
    mask = (1 << m_shift) - 1

    x0 = x & mask
    x1 = (x >> m_shift) & mask
    x2 = x >> (2 * m_shift)

    y0 = y & mask
    y1 = (y >> m_shift) & mask
    y2 = y >> (2 * m_shift)

    v0_x, v0_y = x0, y0
    v1_x, v1_y = x0 + x1 + x2, y0 + y1 + y2
    vneg1_x, vneg1_y = x0 - x1 + x2, y0 - y1 + y2
    v2_x, v2_y = x0 + 2 * x1 + 4 * x2, y0 + 2 * y1 + 4 * y2
    vinf_x, vinf_y = x2, y2

    p0 = _toom3_multiply_recursive_stats(v0_x, v0_y, cutoff_bits, stats, depth + 1)
    p1 = _toom3_multiply_recursive_stats(v1_x, v1_y, cutoff_bits, stats, depth + 1)
    pneg1 = _toom3_multiply_recursive_stats(vneg1_x, vneg1_y, cutoff_bits, stats, depth + 1)
    p2 = _toom3_multiply_recursive_stats(v2_x, v2_y, cutoff_bits, stats, depth + 1)
    pinf = _toom3_multiply_recursive_stats(vinf_x, vinf_y, cutoff_bits, stats, depth + 1)

    c0 = p0
    c4 = pinf

    num_c2 = p1 + pneg1
    c2_half, r_c2 = divmod(num_c2, 2)
    assert r_c2 == 0, f"Toom-3 interpolation c2 div2 remainder non-zero: {r_c2}"  # noqa: S101
    c2 = c2_half - c0 - c4

    num_s = p1 - pneg1
    s, r_s = divmod(num_s, 2)
    assert r_s == 0, f"Toom-3 interpolation s div2 remainder non-zero: {r_s}"  # noqa: S101

    num_t = p2 - c0 - 4 * c2 - 16 * c4
    t, r_t = divmod(num_t, 2)
    assert r_t == 0, f"Toom-3 interpolation t div2 remainder non-zero: {r_t}"  # noqa: S101

    num_c3 = t - s
    c3, r_c3 = divmod(num_c3, 3)
    assert r_c3 == 0, f"Toom-3 interpolation c3 div3 remainder non-zero: {r_c3}"  # noqa: S101

    c1 = s - c3

    return (
        c0 + (c1 << m_shift) + (c2 << (2 * m_shift)) + (c3 << (3 * m_shift)) + (c4 << (4 * m_shift))
    )


def toom3_multiply_recursive(
    multiplicand: int,
    multiplier: int,
    cutoff_bits: int = DEFAULT_CUTOFF_BITS,
    stats: KaratsubaStats | None = None,
) -> int:
    """Multiply signed integers using Toom-3 splitting."""
    if multiplicand == 0 or multiplier == 0:
        return 0

    is_negative = (multiplicand < 0) ^ (multiplier < 0)
    x = abs(multiplicand)
    y = abs(multiplier)

    if stats is None:
        result = _toom3_multiply_recursive_fast(x, y, cutoff_bits)
    else:
        result = _toom3_multiply_recursive_stats(x, y, cutoff_bits, stats)

    return -result if is_negative else result


def _toom3_multiply_iterative_fast(x: int, y: int, cutoff_bits: int) -> int:  # noqa: PLR0915
    """Multiply using a stack and whole-subtree Karatsuba fallback."""
    bx, by = x.bit_length(), y.bit_length()
    if (
        bx <= cutoff_bits
        or by <= cutoff_bits
        or bx <= number_base_bit_shift
        or by <= number_base_bit_shift
    ):
        return x * y

    d1 = (bx + number_base_bit_shift - 1) // number_base_bit_shift
    d2 = (by + number_base_bit_shift - 1) // number_base_bit_shift
    d_max, d_min = max(d1, d2), min(d1, d2)

    if not is_toom3_eligible(d_max, d_min):
        return _karatsuba_multiply_iterative_fast(x, y, cutoff_bits)

    call_stack: list[tuple[str, int, int]] = [("task", x, y)]
    val_stack: list[int] = []

    while call_stack:
        frame = call_stack.pop()
        op_type = frame[0]

        if op_type == "task":
            cx, cy = frame[1], frame[2]
            cbx, cby = cx.bit_length(), cy.bit_length()

            if (
                cbx <= cutoff_bits
                or cby <= cutoff_bits
                or cbx <= number_base_bit_shift
                or cby <= number_base_bit_shift
            ):
                val_stack.append(cx * cy)
                continue

            cd1 = (cbx + number_base_bit_shift - 1) // number_base_bit_shift
            cd2 = (cby + number_base_bit_shift - 1) // number_base_bit_shift
            cd_max, cd_min = max(cd1, cd2), min(cd1, cd2)

            if not is_toom3_eligible(cd_max, cd_min):
                val_stack.append(_karatsuba_multiply_iterative_fast(cx, cy, cutoff_bits))
                continue

            m_limbs = (cd_max + 2) // 3
            m_shift = m_limbs * number_base_bit_shift
            mask = (1 << m_shift) - 1

            x0 = cx & mask
            x1 = (cx >> m_shift) & mask
            x2 = cx >> (2 * m_shift)

            y0 = cy & mask
            y1 = (cy >> m_shift) & mask
            y2 = cy >> (2 * m_shift)

            v0_x, v0_y = x0, y0
            v1_x, v1_y = x0 + x1 + x2, y0 + y1 + y2
            vneg1_x, vneg1_y = x0 - x1 + x2, y0 - y1 + y2
            v2_x, v2_y = x0 + 2 * x1 + 4 * x2, y0 + 2 * y1 + 4 * y2
            vinf_x, vinf_y = x2, y2

            call_stack.append(("combine", m_shift, 0))
            call_stack.append(("task", vinf_x, vinf_y))
            call_stack.append(("task", v2_x, v2_y))
            call_stack.append(("task", vneg1_x, vneg1_y))
            call_stack.append(("task", v1_x, v1_y))
            call_stack.append(("task", v0_x, v0_y))

        else:
            m_shift = frame[1]
            pinf = val_stack.pop()
            p2 = val_stack.pop()
            pneg1 = val_stack.pop()
            p1 = val_stack.pop()
            p0 = val_stack.pop()

            c0 = p0
            c4 = pinf

            num_c2 = p1 + pneg1
            c2_half, r_c2 = divmod(num_c2, 2)
            assert r_c2 == 0, f"Toom-3 interpolation c2 div2 remainder non-zero: {r_c2}"  # noqa: S101
            c2 = c2_half - c0 - c4

            num_s = p1 - pneg1
            s, r_s = divmod(num_s, 2)
            assert r_s == 0, f"Toom-3 interpolation s div2 remainder non-zero: {r_s}"  # noqa: S101

            num_t = p2 - c0 - 4 * c2 - 16 * c4
            t, r_t = divmod(num_t, 2)
            assert r_t == 0, f"Toom-3 interpolation t div2 remainder non-zero: {r_t}"  # noqa: S101

            num_c3 = t - s
            c3, r_c3 = divmod(num_c3, 3)
            assert r_c3 == 0, f"Toom-3 interpolation c3 div3 remainder non-zero: {r_c3}"  # noqa: S101

            c1 = s - c3

            res = (
                c0
                + (c1 << m_shift)
                + (c2 << (2 * m_shift))
                + (c3 << (3 * m_shift))
                + (c4 << (4 * m_shift))
            )
            val_stack.append(res)

    return val_stack[0]


def _toom3_multiply_iterative_stats(x: int, y: int, cutoff_bits: int, stats: KaratsubaStats) -> int:  # noqa: PLR0915
    """Multiply using a stack, statistics, and Karatsuba fallback."""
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
        stats.base_limb_products += lx * ly
        return x * y

    d1 = (bx + number_base_bit_shift - 1) // number_base_bit_shift
    d2 = (by + number_base_bit_shift - 1) // number_base_bit_shift
    d_max, d_min = max(d1, d2), min(d1, d2)

    if not is_toom3_eligible(d_max, d_min):
        return _karatsuba_multiply_iterative_stats(x, y, cutoff_bits, stats)

    call_stack: list[tuple[str, int, int, int]] = [("task", x, y, 1)]
    val_stack: list[int] = []

    while call_stack:
        frame = call_stack.pop()
        op_type = frame[0]

        if op_type == "task":
            cx, cy, depth = frame[1], frame[2], frame[3]
            stats.eval_nodes += 1
            stats.max_tree_depth = max(stats.max_tree_depth, depth)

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
                stats.base_limb_products += clx * cly
                val_stack.append(cx * cy)
                continue

            cd1 = (cbx + number_base_bit_shift - 1) // number_base_bit_shift
            cd2 = (cby + number_base_bit_shift - 1) // number_base_bit_shift
            cd_max, cd_min = max(cd1, cd2), min(cd1, cd2)

            if not is_toom3_eligible(cd_max, cd_min):
                val_stack.append(_karatsuba_multiply_iterative_stats(cx, cy, cutoff_bits, stats))
                continue

            stats.splits += 1
            m_limbs = (cd_max + 2) // 3
            m_shift = m_limbs * number_base_bit_shift
            mask = (1 << m_shift) - 1

            x0 = cx & mask
            x1 = (cx >> m_shift) & mask
            x2 = cx >> (2 * m_shift)

            y0 = cy & mask
            y1 = (cy >> m_shift) & mask
            y2 = cy >> (2 * m_shift)

            v0_x, v0_y = x0, y0
            v1_x, v1_y = x0 + x1 + x2, y0 + y1 + y2
            vneg1_x, vneg1_y = x0 - x1 + x2, y0 - y1 + y2
            v2_x, v2_y = x0 + 2 * x1 + 4 * x2, y0 + 2 * y1 + 4 * y2
            vinf_x, vinf_y = x2, y2

            call_stack.append(("combine", m_shift, 0, depth))
            call_stack.append(("task", vinf_x, vinf_y, depth + 1))
            call_stack.append(("task", v2_x, v2_y, depth + 1))
            call_stack.append(("task", vneg1_x, vneg1_y, depth + 1))
            call_stack.append(("task", v1_x, v1_y, depth + 1))
            call_stack.append(("task", v0_x, v0_y, depth + 1))

        else:
            m_shift = frame[1]
            pinf = val_stack.pop()
            p2 = val_stack.pop()
            pneg1 = val_stack.pop()
            p1 = val_stack.pop()
            p0 = val_stack.pop()

            c0 = p0
            c4 = pinf

            num_c2 = p1 + pneg1
            c2_half, r_c2 = divmod(num_c2, 2)
            assert r_c2 == 0, f"Toom-3 interpolation c2 div2 remainder non-zero: {r_c2}"  # noqa: S101
            c2 = c2_half - c0 - c4

            num_s = p1 - pneg1
            s, r_s = divmod(num_s, 2)
            assert r_s == 0, f"Toom-3 interpolation s div2 remainder non-zero: {r_s}"  # noqa: S101

            num_t = p2 - c0 - 4 * c2 - 16 * c4
            t, r_t = divmod(num_t, 2)
            assert r_t == 0, f"Toom-3 interpolation t div2 remainder non-zero: {r_t}"  # noqa: S101

            num_c3 = t - s
            c3, r_c3 = divmod(num_c3, 3)
            assert r_c3 == 0, f"Toom-3 interpolation c3 div3 remainder non-zero: {r_c3}"  # noqa: S101

            c1 = s - c3

            res = (
                c0
                + (c1 << m_shift)
                + (c2 << (2 * m_shift))
                + (c3 << (3 * m_shift))
                + (c4 << (4 * m_shift))
            )
            val_stack.append(res)

    return val_stack[0]


def toom3_multiply_iterative(
    multiplicand: int,
    multiplier: int,
    cutoff_bits: int = DEFAULT_CUTOFF_BITS,
    stats: KaratsubaStats | None = None,
) -> int:
    """Multiply signed integers using Toom-3 splitting."""
    if multiplicand == 0 or multiplier == 0:
        return 0

    is_negative = (multiplicand < 0) ^ (multiplier < 0)
    x = abs(multiplicand)
    y = abs(multiplier)

    if stats is None:
        result = _toom3_multiply_iterative_fast(x, y, cutoff_bits)
    else:
        result = _toom3_multiply_iterative_stats(x, y, cutoff_bits, stats)

    return -result if is_negative else result
