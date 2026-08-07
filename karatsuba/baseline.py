"""
Copyright (c) 2021-2026 John "ComputerCraftr" Studnicka

Conventional baseline Karatsuba multiplication algorithms and statistics tracking.
"""

from dataclasses import dataclass

number_base_bit_shift = 16
number_base = 1 << number_base_bit_shift
DEFAULT_CUTOFF_BITS = 1024


@dataclass(slots=True)
class KaratsubaStats:
    eval_nodes: int = 0
    splits: int = 0
    base_multiplications: int = 0
    base_limb_products: int = 0
    max_frame_stack_size: int = 0
    max_val_stack_size: int = 0
    max_tree_depth: int = 0
    # Phase 2.5 Planner Metrics
    nodes_encountered: int = 0
    nodes_eligible: int = 0
    planner_invocations: int = 0
    planner_bypasses: int = 0
    candidate_plans_evaluated: int = 0
    adaptive_plans_selected: int = 0
    adaptive_plans_rejected: int = 0
    planner_time_ns: float = 0.0

    def pruned_work_fraction(self, cold_work: int) -> float:
        if cold_work <= 0:
            return 0.0
        work_saved = cold_work - self.base_limb_products
        return max(0.0, work_saved / cold_work)

    def planner_efficiency(self, net_work_saved: float) -> float:
        if self.planner_invocations <= 0:
            return 0.0
        return net_work_saved / self.planner_invocations


def integer_digits_base_n(number: int) -> int:
    bits = number.bit_length()
    return (
        (bits + number_base_bit_shift - 1) // number_base_bit_shift if bits > 0 else 0
    )


def schoolbook_multiply(multiplicand: int, multiplier: int) -> int:
    if multiplicand == 0 or multiplier == 0:
        return 0

    is_negative = (multiplicand < 0) ^ (multiplier < 0)
    x = abs(multiplicand)
    y = abs(multiplier)

    d1 = integer_digits_base_n(x)
    d2 = integer_digits_base_n(y)

    limbs_x = [
        (x >> (i * number_base_bit_shift)) & (number_base - 1) for i in range(d1)
    ]
    limbs_y = [
        (y >> (j * number_base_bit_shift)) & (number_base - 1) for j in range(d2)
    ]

    result_limbs = [0] * (d1 + d2)
    for i in range(d1):
        for j in range(d2):
            result_limbs[i + j] += limbs_x[i] * limbs_y[j]

    carry = 0
    for k in range(len(result_limbs)):
        total = result_limbs[k] + carry
        result_limbs[k] = total & (number_base - 1)
        carry = total >> number_base_bit_shift

    result = 0
    for k in reversed(range(len(result_limbs))):
        result = (result << number_base_bit_shift) | result_limbs[k]

    return -result if is_negative else result


def karatsuba_split_inputs(
    number1: int, number2: int, shift_amount: int
) -> tuple[int, int, int, int]:
    mask = (1 << shift_amount) - 1
    high1 = number1 >> shift_amount
    low1 = number1 & mask
    high2 = number2 >> shift_amount
    low2 = number2 & mask
    return high1, low1, high2, low2


def karatsuba_split_inputs_shift_subtract(
    number1: int, number2: int, shift_amount: int
) -> tuple[int, int, int, int]:
    high1 = number1 >> shift_amount
    low1 = number1 - (high1 << shift_amount)
    high2 = number2 >> shift_amount
    low2 = number2 - (high2 << shift_amount)
    return high1, low1, high2, low2


def _karatsuba_multiply_iterative_fast(x: int, y: int, cutoff_bits: int) -> int:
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
    if min(d1, d2) >> 1 == 0:
        return x * y

    stack: list[tuple[int, int, int] | tuple[int, int, int, int]] = [(1, x, y)]
    val_stack: list[int] = []

    while stack:
        item = stack.pop()
        if item[0] == 1:
            cx, cy = item[1], item[2]
            cbx, cby = cx.bit_length(), cy.bit_length()
            if (
                cbx <= cutoff_bits
                or cby <= cutoff_bits
                or cbx <= number_base_bit_shift
                or cby <= number_base_bit_shift
            ):
                val_stack.append(cx * cy)
            else:
                cd1 = (cbx + number_base_bit_shift - 1) // number_base_bit_shift
                cd2 = (cby + number_base_bit_shift - 1) // number_base_bit_shift
                m2 = min(cd1, cd2) >> 1
                if m2 == 0:
                    val_stack.append(cx * cy)
                else:
                    m2_shift = m2 * number_base_bit_shift
                    m_shift = m2_shift << 1
                    mask = (1 << m2_shift) - 1
                    high1 = cx >> m2_shift
                    low1 = cx & mask
                    high2 = cy >> m2_shift
                    low2 = cy & mask

                    stack.append((0, m_shift, m2_shift, 0))
                    stack.append((1, high1, high2))
                    stack.append((1, low1 + high1, low2 + high2))
                    stack.append((1, low1, low2))
        else:
            m_shift, m2_shift = item[1], item[2]
            z2 = val_stack.pop()
            z1 = val_stack.pop()
            z0 = val_stack.pop()
            val_stack.append((z2 << m_shift) + ((z1 - z2 - z0) << m2_shift) + z0)

    return val_stack[0]


def _karatsuba_multiply_iterative_stats(
    x: int, y: int, cutoff_bits: int, stats: KaratsubaStats
) -> int:
    stack: list[tuple[int, int, int, int]] = [(1, x, y, 1)]
    val_stack: list[int] = []

    while stack:
        stats.max_frame_stack_size = max(stats.max_frame_stack_size, len(stack))
        stats.max_val_stack_size = max(stats.max_val_stack_size, len(val_stack))

        item = stack.pop()
        if item[0] == 1:
            cx, cy, depth = item[1], item[2], item[3]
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
                lx = (cbx + number_base_bit_shift - 1) // number_base_bit_shift
                ly = (cby + number_base_bit_shift - 1) // number_base_bit_shift
                stats.base_limb_products += lx * ly
                val_stack.append(cx * cy)
            else:
                cd1 = (cbx + number_base_bit_shift - 1) // number_base_bit_shift
                cd2 = (cby + number_base_bit_shift - 1) // number_base_bit_shift
                m2 = min(cd1, cd2) >> 1
                if m2 == 0:
                    stats.base_multiplications += 1
                    lx = (cbx + number_base_bit_shift - 1) // number_base_bit_shift
                    ly = (cby + number_base_bit_shift - 1) // number_base_bit_shift
                    stats.base_limb_products += lx * ly
                    val_stack.append(cx * cy)
                else:
                    stats.splits += 1
                    m2_shift = m2 * number_base_bit_shift
                    m_shift = m2_shift << 1
                    mask = (1 << m2_shift) - 1
                    high1 = cx >> m2_shift
                    low1 = cx & mask
                    high2 = cy >> m2_shift
                    low2 = cy & mask

                    stack.append((0, m_shift, m2_shift, depth))
                    stack.append((1, high1, high2, depth + 1))
                    stack.append((1, low1 + high1, low2 + high2, depth + 1))
                    stack.append((1, low1, low2, depth + 1))
        else:
            m_shift, m2_shift = item[1], item[2]
            z2 = val_stack.pop()
            z1 = val_stack.pop()
            z0 = val_stack.pop()
            val_stack.append((z2 << m_shift) + ((z1 - z2 - z0) << m2_shift) + z0)

    return val_stack[0]


def karatsuba_multiply_iterative(
    multiplicand: int,
    multiplier: int,
    cutoff_bits: int = DEFAULT_CUTOFF_BITS,
    stats: KaratsubaStats | None = None,
) -> int:
    if multiplicand == 0 or multiplier == 0:
        return 0

    is_negative = (multiplicand < 0) ^ (multiplier < 0)
    x = abs(multiplicand)
    y = abs(multiplier)

    if stats is None:
        result = _karatsuba_multiply_iterative_fast(x, y, cutoff_bits)
    else:
        result = _karatsuba_multiply_iterative_stats(x, y, cutoff_bits, stats)

    return -result if is_negative else result


def _karatsuba_multiply_recursive_fast(x: int, y: int, cutoff_bits: int) -> int:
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
    m2 = min(d1, d2) >> 1
    if m2 == 0:
        return x * y

    m2_shift = m2 * number_base_bit_shift
    m_shift = m2_shift << 1
    mask = (1 << m2_shift) - 1
    high1 = x >> m2_shift
    low1 = x & mask
    high2 = y >> m2_shift
    low2 = y & mask

    z0 = _karatsuba_multiply_recursive_fast(low1, low2, cutoff_bits)
    z1 = _karatsuba_multiply_recursive_fast(low1 + high1, low2 + high2, cutoff_bits)
    z2 = _karatsuba_multiply_recursive_fast(high1, high2, cutoff_bits)

    return (z2 << m_shift) + ((z1 - z2 - z0) << m2_shift) + z0


def _karatsuba_multiply_recursive_stats(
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
    m2 = min(d1, d2) >> 1
    if m2 == 0:
        stats.base_multiplications += 1
        lx = (bx + number_base_bit_shift - 1) // number_base_bit_shift
        ly = (by + number_base_bit_shift - 1) // number_base_bit_shift
        stats.base_limb_products += lx * ly
        return x * y

    stats.splits += 1
    m2_shift = m2 * number_base_bit_shift
    m_shift = m2_shift << 1
    mask = (1 << m2_shift) - 1
    high1 = x >> m2_shift
    low1 = x & mask
    high2 = y >> m2_shift
    low2 = y & mask

    z0 = _karatsuba_multiply_recursive_stats(low1, low2, cutoff_bits, stats, depth + 1)
    z1 = _karatsuba_multiply_recursive_stats(
        low1 + high1, low2 + high2, cutoff_bits, stats, depth + 1
    )
    z2 = _karatsuba_multiply_recursive_stats(
        high1, high2, cutoff_bits, stats, depth + 1
    )

    return (z2 << m_shift) + ((z1 - z2 - z0) << m2_shift) + z0


def karatsuba_multiply_recursive(
    multiplicand: int,
    multiplier: int,
    cutoff_bits: int = DEFAULT_CUTOFF_BITS,
    stats: KaratsubaStats | None = None,
) -> int:
    if multiplicand == 0 or multiplier == 0:
        return 0

    is_negative = (multiplicand < 0) ^ (multiplier < 0)
    x = abs(multiplicand)
    y = abs(multiplier)

    if stats is None:
        result = _karatsuba_multiply_recursive_fast(x, y, cutoff_bits)
    else:
        result = _karatsuba_multiply_recursive_stats(x, y, cutoff_bits, stats)

    return -result if is_negative else result
