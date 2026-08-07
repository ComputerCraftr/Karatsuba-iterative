"""
Copyright (c) 2021-2026 John "ComputerCraftr" Studnicka

Adaptive Variable-Split Karatsuba multiplication implementations (Iterative and Recursive).
Supports PlanningMode.FULL and PlanningMode.SPARSE modes.
"""

import time

from karatsuba.baseline import KaratsubaStats, number_base_bit_shift
from karatsuba.memo_cache import MemoCache
from karatsuba.planner import (
    PLANNER_MIN_BITS,
    OneLevelPlanner,
    PlannerCacheSynopsis,
    PlanningMode,
    plausible_splits,
)


def _adaptive_karatsuba_multiply_iterative_fast(
    x: int,
    y: int,
    cache: MemoCache,
    planner: OneLevelPlanner | None,
    synopsis: PlannerCacheSynopsis | None,
    mode: PlanningMode,
) -> tuple[int, int]:
    cutoff_bits = cache.cutoff_bits
    p = planner if planner is not None else OneLevelPlanner()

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
                    m2_mid = min(cd1, cd2) >> 1
                    if m2_mid == 0:
                        clx = (cbx + number_base_bit_shift - 1) // number_base_bit_shift
                        cly = (cby + number_base_bit_shift - 1) // number_base_bit_shift
                        cprod = cx * cy
                        ccw = clx * cly
                        cache.insert(cx, cy, cprod, ccw)
                        val_stack.append((cprod, ccw))
                    else:
                        min_b = min(cbx, cby)
                        should_plan = False
                        if mode == PlanningMode.FULL:
                            should_plan = True
                        elif (
                            mode == PlanningMode.SPARSE
                            and min_b >= PLANNER_MIN_BITS
                            and synopsis is not None
                        ):
                            hits = plausible_splits(cx, cy, cache, synopsis)
                            should_plan = len(hits) > 0

                        if should_plan:
                            plan = p.plan(cx, cy, cache, synopsis)
                            m2_shift = plan.split_bits
                        else:
                            m2_shift = m2_mid * number_base_bit_shift

                        m_shift = m2_shift << 1
                        mask = (1 << m2_shift) - 1
                        high1, low1 = cx >> m2_shift, cx & mask
                        high2, low2 = cy >> m2_shift, cy & mask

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


def _adaptive_karatsuba_multiply_iterative_stats(
    x: int,
    y: int,
    cache: MemoCache,
    stats: KaratsubaStats,
    planner: OneLevelPlanner | None,
    synopsis: PlannerCacheSynopsis | None,
    mode: PlanningMode,
) -> tuple[int, int]:
    cutoff_bits = cache.cutoff_bits
    p = planner if planner is not None else OneLevelPlanner()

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
                    m2_mid = min(cd1, cd2) >> 1
                    if m2_mid == 0:
                        stats.base_multiplications += 1
                        clx = (cbx + number_base_bit_shift - 1) // number_base_bit_shift
                        cly = (cby + number_base_bit_shift - 1) // number_base_bit_shift
                        ccw = clx * cly
                        stats.base_limb_products += ccw
                        cprod = cx * cy
                        cache.insert(cx, cy, cprod, ccw)
                        val_stack.append((cprod, ccw))
                    else:
                        # Non-base exact-cache-miss node
                        stats.nodes_encountered += 1
                        min_b = min(cbx, cby)

                        if mode == PlanningMode.FULL:
                            stats.nodes_eligible += 1
                            should_plan = True
                        else:
                            is_eligible = (
                                min_b >= PLANNER_MIN_BITS
                                and synopsis is not None
                                and len(synopsis.valuable_widths) > 0
                            )
                            if is_eligible:
                                stats.nodes_eligible += 1
                            hits = (
                                plausible_splits(cx, cy, cache, synopsis)
                                if (is_eligible and synopsis is not None)
                                else []
                            )
                            should_plan = len(hits) > 0

                        if should_plan:
                            stats.planner_invocations += 1
                            t0 = time.perf_counter_ns()
                            plan = p.plan(cx, cy, cache, synopsis)
                            t1 = time.perf_counter_ns()
                            stats.planner_time_ns += float(t1 - t0)

                            if plan.is_adaptive:
                                stats.adaptive_plans_selected += 1
                            else:
                                stats.adaptive_plans_rejected += 1
                            m2_shift = plan.split_bits
                        else:
                            stats.planner_bypasses += 1
                            m2_shift = m2_mid * number_base_bit_shift

                        stats.splits += 1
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


def adaptive_karatsuba_multiply_iterative(
    multiplicand: int,
    multiplier: int,
    cache: MemoCache,
    stats: KaratsubaStats | None = None,
    planner: OneLevelPlanner | None = None,
    synopsis: PlannerCacheSynopsis | None = None,
    mode: PlanningMode = PlanningMode.SPARSE,
) -> int:
    if multiplicand == 0 or multiplier == 0:
        return 0

    is_negative = (multiplicand < 0) ^ (multiplier < 0)
    x = abs(multiplicand)
    y = abs(multiplier)

    if stats is None:
        prod, _cw = _adaptive_karatsuba_multiply_iterative_fast(
            x, y, cache, planner, synopsis, mode
        )
    else:
        prod, _cw = _adaptive_karatsuba_multiply_iterative_stats(
            x, y, cache, stats, planner, synopsis, mode
        )

    return -prod if is_negative else prod


def adaptive_karatsuba_multiply_recursive(
    multiplicand: int,
    multiplier: int,
    cache: MemoCache,
    stats: KaratsubaStats | None = None,
    planner: OneLevelPlanner | None = None,
    synopsis: PlannerCacheSynopsis | None = None,
    mode: PlanningMode = PlanningMode.SPARSE,
) -> int:
    if multiplicand == 0 or multiplier == 0:
        return 0

    is_negative = (multiplicand < 0) ^ (multiplier < 0)
    x = abs(multiplicand)
    y = abs(multiplier)

    p = planner if planner is not None else OneLevelPlanner()

    def _rec(cx: int, cy: int, depth: int = 1) -> tuple[int, int]:
        if stats is not None:
            stats.eval_nodes += 1
            stats.max_tree_depth = max(stats.max_tree_depth, depth)

        centry = cache.get(cx, cy)
        if centry is not None:
            return (centry.product, centry.recompute_work)

        cutoff_bits = cache.cutoff_bits
        cbx, cby = cx.bit_length(), cy.bit_length()
        if (
            cbx <= cutoff_bits
            or cby <= cutoff_bits
            or cbx <= number_base_bit_shift
            or cby <= number_base_bit_shift
        ):
            if stats is not None:
                stats.base_multiplications += 1
            clx = (cbx + number_base_bit_shift - 1) // number_base_bit_shift
            cly = (cby + number_base_bit_shift - 1) // number_base_bit_shift
            ccw = clx * cly
            if stats is not None:
                stats.base_limb_products += ccw
            cprod = cx * cy
            cache.insert(cx, cy, cprod, ccw)
            return (cprod, ccw)

        cd1 = (cbx + number_base_bit_shift - 1) // number_base_bit_shift
        cd2 = (cby + number_base_bit_shift - 1) // number_base_bit_shift
        m2_mid = min(cd1, cd2) >> 1
        if m2_mid == 0:
            if stats is not None:
                stats.base_multiplications += 1
            clx = (cbx + number_base_bit_shift - 1) // number_base_bit_shift
            cly = (cby + number_base_bit_shift - 1) // number_base_bit_shift
            ccw = clx * cly
            if stats is not None:
                stats.base_limb_products += ccw
            cprod = cx * cy
            cache.insert(cx, cy, cprod, ccw)
            return (cprod, ccw)

        # Non-base exact-cache-miss node
        if stats is not None:
            stats.nodes_encountered += 1

        min_b = min(cbx, cby)
        if mode == PlanningMode.FULL:
            if stats is not None:
                stats.nodes_eligible += 1
            should_plan = True
        else:
            is_eligible = (
                min_b >= PLANNER_MIN_BITS
                and synopsis is not None
                and len(synopsis.valuable_widths) > 0
            )
            if stats is not None and is_eligible:
                stats.nodes_eligible += 1
            hits = (
                plausible_splits(cx, cy, cache, synopsis)
                if (is_eligible and synopsis is not None)
                else []
            )
            should_plan = len(hits) > 0

        if should_plan:
            if stats is not None:
                stats.planner_invocations += 1
                t0 = time.perf_counter_ns()
                plan = p.plan(cx, cy, cache, synopsis)
                t1 = time.perf_counter_ns()
                stats.planner_time_ns += float(t1 - t0)
                if plan.is_adaptive:
                    stats.adaptive_plans_selected += 1
                else:
                    stats.adaptive_plans_rejected += 1
            else:
                plan = p.plan(cx, cy, cache, synopsis)
            m2_shift = plan.split_bits
        else:
            if stats is not None:
                stats.planner_bypasses += 1
            m2_shift = m2_mid * number_base_bit_shift

        if stats is not None:
            stats.splits += 1

        m_shift = m2_shift << 1
        mask = (1 << m2_shift) - 1
        high1, low1 = cx >> m2_shift, cx & mask
        high2, low2 = cy >> m2_shift, cy & mask

        z0, w0 = _rec(low1, low2, depth + 1)
        z1, w1 = _rec(low1 + high1, low2 + high2, depth + 1)
        z2, w2 = _rec(high1, high2, depth + 1)

        cprod = (z2 << m_shift) + ((z1 - z2 - z0) << m2_shift) + z0
        ccw = w0 + w1 + w2
        cache.insert(cx, cy, cprod, ccw)
        return (cprod, ccw)

    prod, _cw = _rec(x, y)
    return -prod if is_negative else prod
