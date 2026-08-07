"""
Copyright (c) 2021-2026 John "ComputerCraftr" Studnicka

Adaptive Heterogeneous Hybrid Multiplier (Iterative and Recursive).
Executes MultiplicationPlan decisions dynamically (Karatsuba vs Toom-3 vs Memo hits).
"""

import time

from karatsuba.baseline import KaratsubaStats, number_base_bit_shift
from karatsuba.hybrid_planner import (
    TOOM3_STRUCTURAL_MIN_BITS,
    HybridPlanner,
    plausible_toom3_splits,
)
from karatsuba.hybrid_stats import HybridMultiplicationStats
from karatsuba.memo_cache import MemoCache
from karatsuba.multiplication_plan import MultiplicationPlan, PlanKind
from karatsuba.planner import (
    PLANNER_MIN_BITS,
    PlannerCacheSynopsis,
    PlanningMode,
    plausible_splits,
)
from karatsuba.toom3 import is_toom3_eligible


def adaptive_multiply_recursive(
    multiplicand: int,
    multiplier: int,
    cache: MemoCache,
    stats: KaratsubaStats | None = None,
    planner: HybridPlanner | None = None,
    synopsis: PlannerCacheSynopsis | None = None,
    mode: PlanningMode = PlanningMode.SPARSE,
    toom3_min_bits: int = TOOM3_STRUCTURAL_MIN_BITS,
) -> int:
    if multiplicand == 0 or multiplier == 0:
        return 0

    is_negative = (multiplicand < 0) ^ (multiplier < 0)
    x = abs(multiplicand)
    y = abs(multiplier)

    p = planner if planner is not None else HybridPlanner()
    cutoff_bits = cache.cutoff_bits

    def _rec(cx: int, cy: int, depth: int = 1) -> tuple[int, int]:
        if stats is not None:
            stats.eval_nodes += 1
            stats.max_tree_depth = max(stats.max_tree_depth, depth)

        centry = cache.get(cx, cy)
        if centry is not None:
            return (centry.product, centry.recompute_work)

        cbx, cby = cx.bit_length(), cy.bit_length()
        clx = (cbx + number_base_bit_shift - 1) // number_base_bit_shift
        cly = (cby + number_base_bit_shift - 1) // number_base_bit_shift

        if (
            cbx <= cutoff_bits
            or cby <= cutoff_bits
            or cbx <= number_base_bit_shift
            or cby <= number_base_bit_shift
        ):
            if stats is not None:
                stats.base_multiplications += 1
                stats.base_limb_products += clx * cly
            cprod = cx * cy
            ccw = clx * cly
            cache.insert(cx, cy, cprod, ccw)
            return (cprod, ccw)

        cd1, cd2 = clx, cly
        d_max, d_min = max(cd1, cd2), min(cd1, cd2)
        m2_mid = d_min >> 1
        if m2_mid == 0:
            if stats is not None:
                stats.base_multiplications += 1
                stats.base_limb_products += clx * cly
            cprod = cx * cy
            ccw = clx * cly
            cache.insert(cx, cy, cprod, ccw)
            return (cprod, ccw)

        if stats is not None:
            stats.nodes_encountered += 1

        min_b = min(cbx, cby)
        is_toom_legal = is_toom3_eligible(d_max, d_min) and min_b >= toom3_min_bits

        if is_toom_legal:
            m_limbs_conv = (d_max + 2) // 3
            conv_plan = MultiplicationPlan(
                kind=PlanKind.TOOM3,
                split_bits=m_limbs_conv * number_base_bit_shift,
                estimated_residual_cost=0.0,
                predicted_hit_count=0,
                predicted_avoided_work=0.0,
                is_adaptive=False,
            )
        else:
            conv_plan = MultiplicationPlan(
                kind=PlanKind.KARATSUBA,
                split_bits=m2_mid * number_base_bit_shift,
                estimated_residual_cost=0.0,
                predicted_hit_count=0,
                predicted_avoided_work=0.0,
                is_adaptive=False,
            )

        is_eligible = (
            min_b >= PLANNER_MIN_BITS
            and synopsis is not None
            and len(synopsis.valuable_widths) > 0
        )
        if stats is not None and is_eligible:
            stats.nodes_eligible += 1

        should_plan = False
        if mode == PlanningMode.FULL:
            should_plan = True
        elif mode == PlanningMode.SPARSE and is_eligible and synopsis is not None:
            k2_hits = plausible_splits(cx, cy, cache, synopsis)
            t3_hits = (
                plausible_toom3_splits(cx, cy, cache, synopsis) if is_toom_legal else []
            )
            should_plan = len(k2_hits) > 0 or len(t3_hits) > 0

        if should_plan:
            if stats is not None:
                stats.planner_invocations += 1
                t0 = time.perf_counter_ns()
                chosen_plan = p.plan(
                    cx, cy, cache, synopsis, toom3_min_bits=toom3_min_bits
                )
                t1 = time.perf_counter_ns()
                stats.planner_time_ns += float(t1 - t0)

                if chosen_plan.is_adaptive:
                    stats.adaptive_plans_selected += 1
                else:
                    stats.adaptive_plans_rejected += 1
            else:
                chosen_plan = p.plan(
                    cx, cy, cache, synopsis, toom3_min_bits=toom3_min_bits
                )
        else:
            if stats is not None:
                stats.planner_bypasses += 1
            chosen_plan = conv_plan

        if stats is not None:
            stats.splits += 1
            if isinstance(stats, HybridMultiplicationStats):
                if chosen_plan.kind == PlanKind.KARATSUBA:
                    stats.karatsuba_nodes += 1
                else:
                    stats.toom3_nodes += 1

        if chosen_plan.kind == PlanKind.KARATSUBA:
            m2_shift = chosen_plan.split_bits
            m_shift = m2_shift << 1
            mask = (1 << m2_shift) - 1
            high1 = cx >> m2_shift
            low1 = cx & mask
            high2 = cy >> m2_shift
            low2 = cy & mask

            z0, w0 = _rec(low1, low2, depth + 1)
            z1, w1 = _rec(low1 + high1, low2 + high2, depth + 1)
            z2, w2 = _rec(high1, high2, depth + 1)

            cprod = (z2 << m_shift) + ((z1 - z2 - z0) << m2_shift) + z0
            ccw = w0 + w1 + w2
            cache.insert(cx, cy, cprod, ccw)
            return (cprod, ccw)

        else:
            m_shift = chosen_plan.split_bits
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

            p0, w0 = _rec(v0_x, v0_y, depth + 1)
            p1, w1 = _rec(v1_x, v1_y, depth + 1)
            pneg1, wneg1 = _rec(vneg1_x, vneg1_y, depth + 1)
            p2, w2 = _rec(v2_x, v2_y, depth + 1)
            pinf, winf = _rec(vinf_x, vinf_y, depth + 1)

            c0 = p0
            c4 = pinf

            num_c2 = p1 + pneg1
            c2_half, r_c2 = divmod(num_c2, 2)
            assert r_c2 == 0, f"Toom-3 interpolation c2 div2 remainder non-zero: {r_c2}"
            c2 = c2_half - c0 - c4

            num_s = p1 - pneg1
            s, r_s = divmod(num_s, 2)
            assert r_s == 0, f"Toom-3 interpolation s div2 remainder non-zero: {r_s}"

            num_t = p2 - c0 - 4 * c2 - 16 * c4
            t, r_t = divmod(num_t, 2)
            assert r_t == 0, f"Toom-3 interpolation t div2 remainder non-zero: {r_t}"

            num_c3 = t - s
            c3, r_c3 = divmod(num_c3, 3)
            assert r_c3 == 0, f"Toom-3 interpolation c3 div3 remainder non-zero: {r_c3}"

            c1 = s - c3

            cprod = (
                c0
                + (c1 << m_shift)
                + (c2 << (2 * m_shift))
                + (c3 << (3 * m_shift))
                + (c4 << (4 * m_shift))
            )
            ccw = w0 + w1 + wneg1 + w2 + winf
            cache.insert(cx, cy, cprod, ccw)
            return (cprod, ccw)

    prod, _cw = _rec(x, y)
    return -prod if is_negative else prod


def adaptive_multiply_iterative(
    multiplicand: int,
    multiplier: int,
    cache: MemoCache,
    stats: KaratsubaStats | None = None,
    planner: HybridPlanner | None = None,
    synopsis: PlannerCacheSynopsis | None = None,
    mode: PlanningMode = PlanningMode.SPARSE,
    toom3_min_bits: int = TOOM3_STRUCTURAL_MIN_BITS,
) -> int:
    """True non-recursive stack-driven iterative engine for heterogeneous adaptive multiplication."""
    if multiplicand == 0 or multiplier == 0:
        return 0

    is_negative = (multiplicand < 0) ^ (multiplier < 0)
    x = abs(multiplicand)
    y = abs(multiplier)

    p = planner if planner is not None else HybridPlanner()
    cutoff_bits = cache.cutoff_bits

    call_stack: list[tuple[str, int, int, int]] = [("task", x, y, 1)]
    val_stack: list[tuple[int, int]] = []

    while call_stack:
        frame = call_stack.pop()
        op_type = frame[0]

        if op_type == "task":
            cx, cy, depth = frame[1], frame[2], frame[3]
            if stats is not None:
                stats.eval_nodes += 1
                stats.max_tree_depth = max(stats.max_tree_depth, depth)

            centry = cache.get(cx, cy)
            if centry is not None:
                val_stack.append((centry.product, centry.recompute_work))
                continue

            cbx, cby = cx.bit_length(), cy.bit_length()
            clx = (cbx + number_base_bit_shift - 1) // number_base_bit_shift
            cly = (cby + number_base_bit_shift - 1) // number_base_bit_shift

            if (
                cbx <= cutoff_bits
                or cby <= cutoff_bits
                or cbx <= number_base_bit_shift
                or cby <= number_base_bit_shift
            ):
                if stats is not None:
                    stats.base_multiplications += 1
                    stats.base_limb_products += clx * cly
                cprod = cx * cy
                ccw = clx * cly
                cache.insert(cx, cy, cprod, ccw)
                val_stack.append((cprod, ccw))
                continue

            cd1, cd2 = clx, cly
            d_max, d_min = max(cd1, cd2), min(cd1, cd2)
            m2_mid = d_min >> 1
            if m2_mid == 0:
                if stats is not None:
                    stats.base_multiplications += 1
                    stats.base_limb_products += clx * cly
                cprod = cx * cy
                ccw = clx * cly
                cache.insert(cx, cy, cprod, ccw)
                val_stack.append((cprod, ccw))
                continue

            if stats is not None:
                stats.nodes_encountered += 1

            min_b = min(cbx, cby)
            is_toom_legal = is_toom3_eligible(d_max, d_min) and min_b >= toom3_min_bits

            if is_toom_legal:
                m_limbs_conv = (d_max + 2) // 3
                conv_plan = MultiplicationPlan(
                    kind=PlanKind.TOOM3,
                    split_bits=m_limbs_conv * number_base_bit_shift,
                    estimated_residual_cost=0.0,
                    predicted_hit_count=0,
                    predicted_avoided_work=0.0,
                    is_adaptive=False,
                )
            else:
                conv_plan = MultiplicationPlan(
                    kind=PlanKind.KARATSUBA,
                    split_bits=m2_mid * number_base_bit_shift,
                    estimated_residual_cost=0.0,
                    predicted_hit_count=0,
                    predicted_avoided_work=0.0,
                    is_adaptive=False,
                )

            is_eligible = (
                min_b >= PLANNER_MIN_BITS
                and synopsis is not None
                and len(synopsis.valuable_widths) > 0
            )
            if stats is not None and is_eligible:
                stats.nodes_eligible += 1

            should_plan = False
            if mode == PlanningMode.FULL:
                should_plan = True
            elif mode == PlanningMode.SPARSE and is_eligible and synopsis is not None:
                k2_hits = plausible_splits(cx, cy, cache, synopsis)
                t3_hits = (
                    plausible_toom3_splits(cx, cy, cache, synopsis)
                    if is_toom_legal
                    else []
                )
                should_plan = len(k2_hits) > 0 or len(t3_hits) > 0

            if should_plan:
                if stats is not None:
                    stats.planner_invocations += 1
                    t0 = time.perf_counter_ns()
                    chosen_plan = p.plan(
                        cx, cy, cache, synopsis, toom3_min_bits=toom3_min_bits
                    )
                    t1 = time.perf_counter_ns()
                    stats.planner_time_ns += float(t1 - t0)

                    if chosen_plan.is_adaptive:
                        stats.adaptive_plans_selected += 1
                    else:
                        stats.adaptive_plans_rejected += 1
                else:
                    chosen_plan = p.plan(
                        cx, cy, cache, synopsis, toom3_min_bits=toom3_min_bits
                    )
            else:
                if stats is not None:
                    stats.planner_bypasses += 1
                chosen_plan = conv_plan

            if stats is not None:
                stats.splits += 1
                if isinstance(stats, HybridMultiplicationStats):
                    if chosen_plan.kind == PlanKind.KARATSUBA:
                        stats.karatsuba_nodes += 1
                    else:
                        stats.toom3_nodes += 1

            if chosen_plan.kind == PlanKind.KARATSUBA:
                m2_shift = chosen_plan.split_bits
                mask = (1 << m2_shift) - 1
                high1 = cx >> m2_shift
                low1 = cx & mask
                high2 = cy >> m2_shift
                low2 = cy & mask

                call_stack.append(("k2_combine", cx, cy, m2_shift))
                call_stack.append(("task", high1, high2, depth + 1))
                call_stack.append(("task", low1 + high1, low2 + high2, depth + 1))
                call_stack.append(("task", low1, low2, depth + 1))

            else:
                m_shift = chosen_plan.split_bits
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

                call_stack.append(("toom3_combine", cx, cy, m_shift))
                call_stack.append(("task", vinf_x, vinf_y, depth + 1))
                call_stack.append(("task", v2_x, v2_y, depth + 1))
                call_stack.append(("task", vneg1_x, vneg1_y, depth + 1))
                call_stack.append(("task", v1_x, v1_y, depth + 1))
                call_stack.append(("task", v0_x, v0_y, depth + 1))

        elif op_type == "k2_combine":
            cx, cy, m2_shift = frame[1], frame[2], frame[3]
            m_shift = m2_shift << 1
            z2, w2 = val_stack.pop()
            z1, w1 = val_stack.pop()
            z0, w0 = val_stack.pop()

            cprod = (z2 << m_shift) + ((z1 - z2 - z0) << m2_shift) + z0
            ccw = w0 + w1 + w2
            cache.insert(cx, cy, cprod, ccw)
            val_stack.append((cprod, ccw))

        elif op_type == "toom3_combine":
            cx, cy, m_shift = frame[1], frame[2], frame[3]
            pinf, winf = val_stack.pop()
            p2, w2 = val_stack.pop()
            pneg1, wneg1 = val_stack.pop()
            p1, w1 = val_stack.pop()
            p0, w0 = val_stack.pop()

            c0 = p0
            c4 = pinf

            num_c2 = p1 + pneg1
            c2_half, r_c2 = divmod(num_c2, 2)
            assert r_c2 == 0, f"Toom-3 interpolation c2 div2 remainder non-zero: {r_c2}"
            c2 = c2_half - c0 - c4

            num_s = p1 - pneg1
            s, r_s = divmod(num_s, 2)
            assert r_s == 0, f"Toom-3 interpolation s div2 remainder non-zero: {r_s}"

            num_t = p2 - c0 - 4 * c2 - 16 * c4
            t, r_t = divmod(num_t, 2)
            assert r_t == 0, f"Toom-3 interpolation t div2 remainder non-zero: {r_t}"

            num_c3 = t - s
            c3, r_c3 = divmod(num_c3, 3)
            assert r_c3 == 0, f"Toom-3 interpolation c3 div3 remainder non-zero: {r_c3}"

            c1 = s - c3

            cprod = (
                c0
                + (c1 << m_shift)
                + (c2 << (2 * m_shift))
                + (c3 << (3 * m_shift))
                + (c4 << (4 * m_shift))
            )
            ccw = w0 + w1 + wneg1 + w2 + winf
            cache.insert(cx, cy, cprod, ccw)
            val_stack.append((cprod, ccw))

    prod, _cw = val_stack[0]
    return -prod if is_negative else prod
