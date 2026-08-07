"""
Copyright (c) 2021-2026 John "ComputerCraftr" Studnicka

OneLevelPlanner, PlannerCacheSynopsis, and PlanningMode for cache-guided Karatsuba planning.
"""

from dataclasses import dataclass
from enum import Enum

from karatsuba.baseline import number_base_bit_shift
from karatsuba.karatsuba_plan import KaratsubaPlan
from karatsuba.memo_cache import MemoCache, canonical_pair
from karatsuba.multiply_cost import estimate_cold_work_from_bits

PLANNER_MIN_BITS = 256


class PlanningMode(Enum):
    FULL = "full"
    SPARSE = "sparse"


@dataclass(frozen=True, slots=True)
class PlannerCacheSynopsis:
    valuable_widths: tuple[int, ...]
    valuable_width_pairs: tuple[tuple[int, int], ...] = ()

    @classmethod
    def build_from_cache(
        cls, cache: MemoCache, max_widths: int = 8
    ) -> "PlannerCacheSynopsis":
        width_work: dict[int, int] = {}
        pair_work: dict[tuple[int, int], int] = {}
        for _key, entry in cache.entries_snapshot():
            w_x = (
                (entry.operand_bits_x + number_base_bit_shift - 1)
                // number_base_bit_shift
            ) * number_base_bit_shift
            w_y = (
                (entry.operand_bits_y + number_base_bit_shift - 1)
                // number_base_bit_shift
            ) * number_base_bit_shift
            width_work[w_x] = width_work.get(w_x, 0) + entry.recompute_work
            width_work[w_y] = width_work.get(w_y, 0) + entry.recompute_work

            cpair = (w_y, w_x) if w_x > w_y else (w_x, w_y)
            pair_work[cpair] = pair_work.get(cpair, 0) + entry.recompute_work

        sorted_widths = sorted(
            width_work.keys(), key=lambda w: width_work[w], reverse=True
        )
        sorted_pairs = sorted(
            pair_work.keys(), key=lambda p: pair_work[p], reverse=True
        )
        return cls(
            valuable_widths=tuple(sorted_widths[:max_widths]),
            valuable_width_pairs=tuple(sorted_pairs[:max_widths]),
        )


def plausible_splits(
    x: int, y: int, cache: MemoCache, synopsis: PlannerCacheSynopsis
) -> list[int]:
    """Probes direct LSB and MSB exposure candidates using cache.peek() and returns positions yielding hits."""
    bx, by = x.bit_length(), y.bit_length()
    d1 = (bx + number_base_bit_shift - 1) // number_base_bit_shift
    d2 = (by + number_base_bit_shift - 1) // number_base_bit_shift
    d_min = min(d1, d2)
    span_bits = d_min * number_base_bit_shift

    plausible: set[int] = set()
    for w in synopsis.valuable_widths:
        # LSB candidate m = w
        if number_base_bit_shift <= w <= span_bits - number_base_bit_shift:
            mask_lsb = (1 << w) - 1
            low1 = x & mask_lsb
            low2 = y & mask_lsb
            if cache.peek(low1, low2) is not None:
                plausible.add(w)

        # MSB candidate m = span_bits - w
        m_msb = span_bits - w
        if number_base_bit_shift <= m_msb <= span_bits - number_base_bit_shift:
            high1 = x >> m_msb
            high2 = y >> m_msb
            if cache.peek(high1, high2) is not None:
                plausible.add(m_msb)

    return sorted(plausible)


class OneLevelPlanner:
    def plan(
        self,
        x: int,
        y: int,
        cache: MemoCache,
        synopsis: PlannerCacheSynopsis | None = None,
    ) -> KaratsubaPlan:
        cutoff = cache.cutoff_bits
        bx, by = x.bit_length(), y.bit_length()
        d1 = (bx + number_base_bit_shift - 1) // number_base_bit_shift
        d2 = (by + number_base_bit_shift - 1) // number_base_bit_shift
        d_min = min(d1, d2)
        m2_mid = d_min >> 1
        m_baseline = m2_mid * number_base_bit_shift

        if (
            bx <= cutoff
            or by <= cutoff
            or bx <= number_base_bit_shift
            or by <= number_base_bit_shift
            or m2_mid == 0
        ):
            return KaratsubaPlan(
                split_bits=m_baseline,
                estimated_cost=estimate_cold_work_from_bits(bx, by, cutoff),
                predicted_hit_count=0,
                predicted_avoided_work=0.0,
                is_adaptive=False,
            )

        candidates: set[int] = {m_baseline}
        span_bits = d_min * number_base_bit_shift

        for frac in (1 / 3, 3 / 8, 2 / 5, 5 / 12):
            limb_k = max(1, min(d_min - 1, int(d_min * frac)))
            candidates.add(limb_k * number_base_bit_shift)

        if synopsis is not None:
            for w in synopsis.valuable_widths:
                for candidate in (w, span_bits - w):
                    if (
                        number_base_bit_shift
                        <= candidate
                        <= span_bits - number_base_bit_shift
                    ):
                        candidates.add(candidate)

        scored_plans: list[tuple[float, float, float, int, int, KaratsubaPlan]] = []

        mask_mid = (1 << m_baseline) - 1
        high1_mid, low1_mid = x >> m_baseline, x & mask_mid
        high2_mid, low2_mid = y >> m_baseline, y & mask_mid
        subproblems_mid = [
            canonical_pair(low1_mid, low2_mid),
            canonical_pair(low1_mid + high1_mid, low2_mid + high2_mid),
            canonical_pair(high1_mid, high2_mid),
        ]
        counts_mid: dict[tuple[int, int], int] = {}
        for sub in subproblems_mid:
            counts_mid[sub] = counts_mid.get(sub, 0) + 1

        mid_cost = 0.0
        mid_hits = 0
        mid_avoided = 0.0
        for sub, cnt in counts_mid.items():
            entry = cache.peek(sub[0], sub[1])
            if entry is not None:
                mid_hits += cnt
                mid_avoided += float(entry.recompute_work * cnt)
            else:
                mid_cost += estimate_cold_work_from_bits(
                    sub[0].bit_length(), sub[1].bit_length(), cutoff
                )

        midpoint_plan = KaratsubaPlan(
            split_bits=m_baseline,
            estimated_cost=mid_cost,
            predicted_hit_count=mid_hits,
            predicted_avoided_work=mid_avoided,
            is_adaptive=False,
        )

        for m_shift in sorted(candidates):
            if m_shift == m_baseline:
                scored_plans.append(
                    (mid_cost, -mid_avoided, 0.0, 0, m_baseline, midpoint_plan)
                )
                continue

            mask = (1 << m_shift) - 1
            high1, low1 = x >> m_shift, x & mask
            high2, low2 = y >> m_shift, y & mask

            sub0 = canonical_pair(low1, low2)
            sub1 = canonical_pair(low1 + high1, low2 + high2)
            sub2 = canonical_pair(high1, high2)

            subproblems = [sub0, sub1, sub2]
            counts: dict[tuple[int, int], int] = {}
            for sub in subproblems:
                counts[sub] = counts.get(sub, 0) + 1

            cost = 0.0
            predicted_hits = 0
            predicted_avoided = 0.0

            for sub, cnt in counts.items():
                entry = cache.peek(sub[0], sub[1])
                if entry is not None:
                    predicted_hits += cnt
                    predicted_avoided += float(entry.recompute_work * cnt)
                else:
                    cost += estimate_cold_work_from_bits(
                        sub[0].bit_length(), sub[1].bit_length(), cutoff
                    )

            if predicted_avoided <= 0.0:
                continue

            geom_penalty = cost + predicted_avoided - (mid_cost + mid_avoided)
            dist_mid = abs(m_shift - m_baseline)

            plan = KaratsubaPlan(
                split_bits=m_shift,
                estimated_cost=cost,
                predicted_hit_count=predicted_hits,
                predicted_avoided_work=predicted_avoided,
                is_adaptive=True,
            )

            scored_plans.append(
                (cost, -predicted_avoided, geom_penalty, dist_mid, m_shift, plan)
            )

        scored_plans.sort(key=lambda t: (t[0], t[1], t[2], t[3], t[4]))
        return scored_plans[0][5]
