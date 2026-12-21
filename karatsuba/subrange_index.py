# Copyright (c) 2021-2026 John "ComputerCraftr" Studnicka
"""Find cached interior operands by masking at limb boundaries."""

from dataclasses import dataclass
from typing import TYPE_CHECKING

from karatsuba.baseline import integer_digits_base_n, number_base_bit_shift

if TYPE_CHECKING:
    from karatsuba.memo_cache import MemoCache


@dataclass(frozen=True, slots=True)
class SubrangeMatch:
    """An exact match for an interior operand range."""

    start_limb: int
    limb_count: int
    value: int


class SubrangeIndex:
    """Group cached magnitudes by width for bounded interior searches."""

    def __init__(self, cache: MemoCache, max_widths: int = 16) -> None:
        """Rank widths by total recomputation work."""
        groups: dict[int, set[int]] = {}
        work: dict[int, int] = {}
        for pair, entry in cache.entries_snapshot():
            for value in pair:
                if value:
                    size = integer_digits_base_n(value)
                    groups.setdefault(size, set()).add(value)
                    work[size] = work.get(size, 0) + entry.recompute_work
        widths = sorted(work, key=work.__getitem__, reverse=True)[:max_widths]
        self._values = {width: groups[width] for width in widths}

    def discover_matches(
        self, operand: int, max_matches_per_len: int = 8, max_matches: int = 64
    ) -> list[SubrangeMatch]:
        """Extract candidate blocks using a mask and check exact set membership."""
        magnitude = abs(operand)
        length = integer_digits_base_n(magnitude)
        matches: list[SubrangeMatch] = []
        for width, values in self._values.items():
            if width > length:
                continue
            limit = min(max_matches, len(matches) + max_matches_per_len)
            mask = (1 << (width * number_base_bit_shift)) - 1
            for start in range(length - width + 1):
                if len(matches) >= limit:
                    break
                block = (magnitude >> (start * number_base_bit_shift)) & mask
                if block in values:
                    matches.append(SubrangeMatch(start, width, block))
        return matches
