"""
Copyright (c) 2021-2026 John "ComputerCraftr" Studnicka

HybridExhaustiveOracle for exact optimal split search on static cache snapshots over K2 and Toom-3.
"""

from karatsuba.baseline import number_base_bit_shift
from karatsuba.memo_cache import MemoCache, canonical_pair
from karatsuba.multiply_cost import estimate_cold_work_from_bits

MAX_HYBRID_ORACLE_LIMBS = (
    4  # Bounded to <= 4 limbs (<= 64 bits) to prevent state space explosion
)


class HybridExhaustiveOracle:
    def __init__(
        self, cache: MemoCache, max_limbs: int = MAX_HYBRID_ORACLE_LIMBS
    ) -> None:
        self.cache: MemoCache = cache
        self.cutoff_bits: int = cache.cutoff_bits
        self.max_limbs: int = max_limbs
        self._memo: dict[tuple[int, int], float] = {}

    def compute_optimal_cost(self, x: int, y: int) -> float:
        ax, ay = abs(x), abs(y)
        if ax == 0 or ay == 0:
            return 0.0

        key = canonical_pair(ax, ay)
        if key in self._memo:
            return self._memo[key]

        if self.cache.peek(key[0], key[1]) is not None:
            self._memo[key] = 0.0
            return 0.0

        bx, by = key[0].bit_length(), key[1].bit_length()
        d1 = (bx + number_base_bit_shift - 1) // number_base_bit_shift
        d2 = (by + number_base_bit_shift - 1) // number_base_bit_shift
        d_max, d_min = max(d1, d2), min(d1, d2)

        if d1 > self.max_limbs or d2 > self.max_limbs:
            raise ValueError(
                f"HybridExhaustiveOracle input size ({d1}x{d2} limbs) exceeds max_limbs={self.max_limbs}"
            )

        if (
            bx <= self.cutoff_bits
            or by <= self.cutoff_bits
            or bx <= number_base_bit_shift
            or by <= number_base_bit_shift
            or d_min <= 1
        ):
            cw = estimate_cold_work_from_bits(bx, by, self.cutoff_bits)
            self._memo[key] = cw
            return cw

        best_cost = float("inf")

        # 1. Karatsuba candidates
        for limb_k in range(1, d_min):
            m_shift = limb_k * number_base_bit_shift
            mask = (1 << m_shift) - 1
            high1, low1 = key[0] >> m_shift, key[0] & mask
            high2, low2 = key[1] >> m_shift, key[1] & mask

            subproblems = [
                canonical_pair(low1, low2),
                canonical_pair(low1 + high1, low2 + high2),
                canonical_pair(high1, high2),
            ]
            counts: dict[tuple[int, int], int] = {}
            for sub in subproblems:
                counts[sub] = counts.get(sub, 0) + 1

            split_cost = sum(
                self.compute_optimal_cost(sub[0], sub[1]) for sub in counts
            )
            best_cost = min(best_cost, split_cost)

        # 2. Toom-3 candidates
        m_min = (d_max + 2) // 3
        m_max = (d_min - 1) // 2
        if m_min <= m_max and m_min >= 1:
            for m_limbs in range(m_min, m_max + 1):
                m_shift = m_limbs * number_base_bit_shift
                mask = (1 << m_shift) - 1

                x0 = key[0] & mask
                x1 = (key[0] >> m_shift) & mask
                x2 = key[0] >> (2 * m_shift)

                y0 = key[1] & mask
                y1 = (key[1] >> m_shift) & mask
                y2 = key[1] >> (2 * m_shift)

                v0_x, v0_y = abs(x0), abs(y0)
                v1_x, v1_y = abs(x0 + x1 + x2), abs(y0 + y1 + y2)
                vneg1_x, vneg1_y = abs(x0 - x1 + x2), abs(y0 - y1 + y2)
                v2_x, v2_y = abs(x0 + 2 * x1 + 4 * x2), abs(y0 + 2 * y1 + 4 * y2)
                vinf_x, vinf_y = abs(x2), abs(y2)

                subproblems_t3 = [
                    canonical_pair(v0_x, v0_y),
                    canonical_pair(v1_x, v1_y),
                    canonical_pair(vneg1_x, vneg1_y),
                    canonical_pair(v2_x, v2_y),
                    canonical_pair(vinf_x, vinf_y),
                ]
                counts_t3: dict[tuple[int, int], int] = {}
                for sub in subproblems_t3:
                    counts_t3[sub] = counts_t3.get(sub, 0) + 1

                t3_cost = sum(
                    self.compute_optimal_cost(sub[0], sub[1]) for sub in counts_t3
                )
                best_cost = min(best_cost, t3_cost)

        self._memo[key] = best_cost
        return best_cost

    def evaluate_quality(self, chosen_cost: float, x: int, y: int) -> float:
        optimal_cost = self.compute_optimal_cost(x, y)
        if optimal_cost == 0.0:
            return 1.0 if chosen_cost == 0.0 else float("inf")
        return chosen_cost / optimal_cost
