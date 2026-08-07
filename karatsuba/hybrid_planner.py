"""
Copyright (c) 2021-2026 John "ComputerCraftr" Studnicka

HybridPlanner for joint Karatsuba and Toom-3 candidate evaluation in 16-bit limb units.
Supports asymmetric cached width-pair exposure probes.
"""

from karatsuba.baseline import number_base_bit_shift
from karatsuba.memo_cache import MemoCache, canonical_pair
from karatsuba.multiplication_plan import MultiplicationPlan, PlanKind
from karatsuba.multiply_cost import estimate_cold_work_from_bits
from karatsuba.planner import OneLevelPlanner, PlannerCacheSynopsis

TOOM3_STRUCTURAL_MIN_BITS = 512
TOOM3_RUNTIME_MIN_BITS = 1024


def plausible_toom3_splits(
    x: int, y: int, cache: MemoCache, synopsis: PlannerCacheSynopsis
) -> list[int]:
    """Probes LSB and MSB Toom-3 exposure candidates using cache.peek() and returns limb positions yielding hits."""
    bx, by = x.bit_length(), y.bit_length()
    d1 = (bx + number_base_bit_shift - 1) // number_base_bit_shift
    d2 = (by + number_base_bit_shift - 1) // number_base_bit_shift
    d_max, d_min = max(d1, d2), min(d1, d2)

    m_min = (d_max + 2) // 3
    m_max = (d_min - 1) // 2
    if m_min > m_max or m_min < 1:
        return []

    plausible: set[int] = set()

    # Individual widths
    for w in synopsis.valuable_widths:
        w_limbs = (w + number_base_bit_shift - 1) // number_base_bit_shift
        if m_min <= w_limbs <= m_max:
            shift = w_limbs * number_base_bit_shift
            mask = (1 << shift) - 1
            low1 = x & mask
            low2 = y & mask
            if cache.peek(low1, low2) is not None:
                plausible.add(w_limbs)

    # Asymmetric width pairs
    for wx, wy in synopsis.valuable_width_pairs:
        lx = (wx + number_base_bit_shift - 1) // number_base_bit_shift
        ly = (wy + number_base_bit_shift - 1) // number_base_bit_shift

        # Asymmetric LSB exposure: m_lsb = max(lx, ly)
        m_lsb = max(lx, ly)
        if m_min <= m_lsb <= m_max:
            shift = m_lsb * number_base_bit_shift
            mask = (1 << shift) - 1
            low1 = x & mask
            low2 = y & mask
            if cache.peek(low1, low2) is not None:
                plausible.add(m_lsb)

        # Asymmetric MSB exposure: m_x = (d1 - lx) / 2, m_y = (d2 - ly) / 2
        for l_x, l_y in [(lx, ly), (ly, lx)]:
            rem_x, rem_y = d1 - l_x, d2 - l_y
            if rem_x > 0 and rem_x % 2 == 0 and rem_y > 0 and rem_y % 2 == 0:
                mx, my = rem_x // 2, rem_y // 2
                if mx == my and m_min <= mx <= m_max:
                    shift_msb = mx * number_base_bit_shift
                    high1 = x >> (2 * shift_msb)
                    high2 = y >> (2 * shift_msb)
                    if cache.peek(high1, high2) is not None:
                        plausible.add(mx)

    return sorted(plausible)


class HybridPlanner:
    def __init__(self, k2_planner: OneLevelPlanner | None = None) -> None:
        self.k2_planner: OneLevelPlanner = (
            k2_planner if k2_planner is not None else OneLevelPlanner()
        )

    def plan(
        self,
        x: int,
        y: int,
        cache: MemoCache,
        synopsis: PlannerCacheSynopsis | None = None,
        toom3_min_bits: int = TOOM3_STRUCTURAL_MIN_BITS,
    ) -> MultiplicationPlan:
        cutoff = cache.cutoff_bits
        bx, by = x.bit_length(), y.bit_length()
        d1 = (bx + number_base_bit_shift - 1) // number_base_bit_shift
        d2 = (by + number_base_bit_shift - 1) // number_base_bit_shift
        d_max, d_min = max(d1, d2), min(d1, d2)
        min_b = min(bx, by)

        # Baseline Karatsuba Plan as incumbent baseline
        k2_plan = self.k2_planner.plan(x, y, cache, synopsis)
        best_plan = MultiplicationPlan(
            kind=PlanKind.KARATSUBA,
            split_bits=k2_plan.split_bits,
            estimated_residual_cost=k2_plan.estimated_cost,
            predicted_hit_count=k2_plan.predicted_hit_count,
            predicted_avoided_work=k2_plan.predicted_avoided_work,
            is_adaptive=k2_plan.is_adaptive,
        )

        # Check Toom-3 eligibility
        m_min = (d_max + 2) // 3
        m_max = (d_min - 1) // 2
        if min_b < toom3_min_bits or m_min > m_max or m_min < 1:
            return best_plan

        # Generate legal Toom-3 candidates in m_limbs
        toom_candidates: set[int] = {m_min}  # Balanced Toom-3 candidate

        if synopsis is not None:
            for w in synopsis.valuable_widths:
                w_limbs = (w + number_base_bit_shift - 1) // number_base_bit_shift
                if m_min <= w_limbs <= m_max:
                    shift = w_limbs * number_base_bit_shift
                    mask = (1 << shift) - 1
                    if cache.peek(x & mask, y & mask) is not None:
                        toom_candidates.add(w_limbs)

            for wx, wy in synopsis.valuable_width_pairs:
                lx = (wx + number_base_bit_shift - 1) // number_base_bit_shift
                ly = (wy + number_base_bit_shift - 1) // number_base_bit_shift

                m_lsb = max(lx, ly)
                if m_min <= m_lsb <= m_max:
                    shift = m_lsb * number_base_bit_shift
                    mask = (1 << shift) - 1
                    if cache.peek(x & mask, y & mask) is not None:
                        toom_candidates.add(m_lsb)

                for l_x, l_y in [(lx, ly), (ly, lx)]:
                    rem_x, rem_y = d1 - l_x, d2 - l_y
                    if rem_x > 0 and rem_x % 2 == 0 and rem_y > 0 and rem_y % 2 == 0:
                        mx, my = rem_x // 2, rem_y // 2
                        if mx == my and m_min <= mx <= m_max:
                            shift_msb = mx * number_base_bit_shift
                            if (
                                cache.peek(x >> (2 * shift_msb), y >> (2 * shift_msb))
                                is not None
                            ):
                                toom_candidates.add(mx)

        # Score Toom-3 candidates
        for m_limbs in sorted(toom_candidates):
            m_shift = m_limbs * number_base_bit_shift
            mask = (1 << m_shift) - 1

            x0 = x & mask
            x1 = (x >> m_shift) & mask
            x2 = x >> (2 * m_shift)

            y0 = y & mask
            y1 = (y >> m_shift) & mask
            y2 = y >> (2 * m_shift)

            v0_x, v0_y = abs(x0), abs(y0)
            v1_x, v1_y = abs(x0 + x1 + x2), abs(y0 + y1 + y2)
            vneg1_x, vneg1_y = abs(x0 - x1 + x2), abs(y0 - y1 + y2)
            v2_x, v2_y = abs(x0 + 2 * x1 + 4 * x2), abs(y0 + 2 * y1 + 4 * y2)
            vinf_x, vinf_y = abs(x2), abs(y2)

            subproblems = [
                canonical_pair(v0_x, v0_y),
                canonical_pair(v1_x, v1_y),
                canonical_pair(vneg1_x, vneg1_y),
                canonical_pair(v2_x, v2_y),
                canonical_pair(vinf_x, vinf_y),
            ]

            counts: dict[tuple[int, int], int] = {}
            for sub in subproblems:
                counts[sub] = counts.get(sub, 0) + 1

            res_cost = 0.0
            hits = 0
            avoided = 0.0

            for sub, cnt in counts.items():
                if cache.peek(sub[0], sub[1]) is not None:
                    hits += cnt
                    avoided += (
                        estimate_cold_work_from_bits(
                            sub[0].bit_length(), sub[1].bit_length(), cutoff
                        )
                        * cnt
                    )
                else:
                    res_cost += estimate_cold_work_from_bits(
                        sub[0].bit_length(), sub[1].bit_length(), cutoff
                    )

            t3_plan = MultiplicationPlan(
                kind=PlanKind.TOOM3,
                split_bits=m_shift,
                estimated_residual_cost=res_cost,
                predicted_hit_count=hits,
                predicted_avoided_work=avoided,
                is_adaptive=True,
            )

            if res_cost < best_plan.estimated_residual_cost:
                best_plan = t3_plan

        return best_plan
