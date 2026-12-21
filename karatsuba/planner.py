# Copyright (c) 2021-2026 John "ComputerCraftr" Studnicka
"""Width hints for the adaptive planner."""

from dataclasses import dataclass
from typing import TYPE_CHECKING

from karatsuba.baseline import number_base_bit_shift

if TYPE_CHECKING:
    from karatsuba.memo_cache import MemoCache


@dataclass(frozen=True, slots=True)
class PlannerCacheSynopsis:
    """Rank limb-aligned operand widths by saved work."""

    valuable_widths: tuple[int, ...]

    @classmethod
    def recent(cls, cache: MemoCache) -> PlannerCacheSynopsis:
        """Sample recent entries without walking a large cache on each call."""
        return cls(
            tuple(
                dict.fromkeys(
                    (bits + number_base_bit_shift - 1)
                    // number_base_bit_shift
                    * number_base_bit_shift
                    for entry in cache.recent_entries()
                    for bits in (entry.operand_bits_x, entry.operand_bits_y)
                )
            )
        )

    @classmethod
    def build_from_cache(cls, cache: MemoCache, max_widths: int = 8) -> PlannerCacheSynopsis:
        """Build a reusable summary of the full cache for a batch of products."""
        scores: dict[int, int] = {}
        for _, entry in cache.entries_snapshot():
            for bits in (entry.operand_bits_x, entry.operand_bits_y):
                width = (
                    (bits + number_base_bit_shift - 1)
                    // number_base_bit_shift
                    * number_base_bit_shift
                )
                scores[width] = scores.get(width, 0) + entry.recompute_work
        return cls(tuple(sorted(scores, key=scores.__getitem__, reverse=True)[:max_widths]))
