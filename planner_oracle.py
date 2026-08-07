"""
Copyright (c) 2021-2026 John "ComputerCraftr" Studnicka

StaticCacheExhaustiveOracle for exact optimal split search on frozen cache snapshots.
"""

from karatsuba import number_base_bit_shift
from memo_cache import MemoCache, canonical_pair
from multiply_cost import estimate_cold_work_from_bits

MAX_ORACLE_LIMBS = (
    8  # Restrict exhaustive oracle to small inputs (<= 128 bits) to prevent OOM
)


class StaticCacheExhaustiveOracle:
    def __init__(self, cache: MemoCache, max_limbs: int = MAX_ORACLE_LIMBS) -> None:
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

        # Check pre-existing static cache hit
        if self.cache.peek(key[0], key[1]) is not None:
            self._memo[key] = 0.0
            return 0.0

        bx, by = key[0].bit_length(), key[1].bit_length()
        d1 = (bx + number_base_bit_shift - 1) // number_base_bit_shift
        d2 = (by + number_base_bit_shift - 1) // number_base_bit_shift
        d_min = min(d1, d2)

        if d1 > self.max_limbs or d2 > self.max_limbs:
            raise ValueError(
                f"StaticCacheExhaustiveOracle input size ({d1}x{d2} limbs) exceeds max_limbs={self.max_limbs}"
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

        # Enumerate all legal 16-bit splits
        for limb_k in range(1, d_min):
            m_shift = limb_k * number_base_bit_shift
            mask = (1 << m_shift) - 1
            high1, low1 = key[0] >> m_shift, key[0] & mask
            high2, low2 = key[1] >> m_shift, key[1] & mask

            sub0 = canonical_pair(low1, low2)
            sub1 = canonical_pair(low1 + high1, low2 + high2)
            sub2 = canonical_pair(high1, high2)

            subproblems = [sub0, sub1, sub2]
            counts: dict[tuple[int, int], int] = {}
            for sub in subproblems:
                counts[sub] = counts.get(sub, 0) + 1

            split_cost = 0.0
            for sub in counts:
                split_cost += self.compute_optimal_cost(sub[0], sub[1])

            best_cost = min(best_cost, split_cost)

        self._memo[key] = best_cost
        return best_cost

    def score_split_cost(self, x: int, y: int, m_shift: int) -> float:
        """Scores a specific split_bits choice under the static oracle's recursive cost model."""
        ax, ay = abs(x), abs(y)
        if ax == 0 or ay == 0:
            return 0.0

        key = canonical_pair(ax, ay)
        if self.cache.peek(key[0], key[1]) is not None:
            return 0.0

        if m_shift == 0:
            return self.compute_optimal_cost(key[0], key[1])

        mask = (1 << m_shift) - 1
        high1, low1 = key[0] >> m_shift, key[0] & mask
        high2, low2 = key[1] >> m_shift, key[1] & mask

        sub0 = canonical_pair(low1, low2)
        sub1 = canonical_pair(low1 + high1, low2 + high2)
        sub2 = canonical_pair(high1, high2)

        subproblems = [sub0, sub1, sub2]
        counts: dict[tuple[int, int], int] = {}
        for sub in subproblems:
            counts[sub] = counts.get(sub, 0) + 1

        cost = 0.0
        for sub in counts:
            cost += self.compute_optimal_cost(sub[0], sub[1])
        return cost

    def evaluate_quality(self, split_bits: int, x: int, y: int) -> float:
        chosen_cost = self.score_split_cost(x, y, split_bits)
        optimal_cost = self.compute_optimal_cost(x, y)
        if optimal_cost == 0.0:
            return 1.0 if chosen_cost == 0.0 else float("inf")
        return chosen_cost / optimal_cost
