# Copyright (c) 2021-2026 John "ComputerCraftr" Studnicka
"""Find cached interior operands by masking at limb boundaries."""

from dataclasses import dataclass
from typing import TYPE_CHECKING

from karatsuba.baseline import integer_digits_base_n, number_base_bit_shift

if TYPE_CHECKING:
    from collections.abc import Callable

    from karatsuba.memo_cache import MemoCache

_BYTE_SEARCH_MIN = 128
_MAX_NEEDLES = 8
_BYTES_PER_LIMB = number_base_bit_shift // 8


@dataclass(frozen=True, slots=True)
class SubrangeMatch:
    """An exact match for an interior operand range."""

    start_limb: int
    limb_count: int
    value: int


class SubrangeIndex:
    """Group cached magnitudes by width for bounded interior searches."""

    def __init__(
        self, cache: MemoCache, max_widths: int = 16, *, expired: Callable[[], bool] | None = None
    ) -> None:
        """Rank widths by total recomputation work."""
        groups: dict[int, set[int]] = {}
        work: dict[int, int] = {}
        for i, (pair, entry) in enumerate(cache.entries_snapshot()):
            if expired and i % 16 == 0 and expired():
                break
            for value in pair:
                if value:
                    size = integer_digits_base_n(value)
                    groups.setdefault(size, set()).add(value)
                    work[size] = work.get(size, 0) + entry.recompute_work
        widths = sorted(work, key=work.__getitem__, reverse=True)[:max_widths]
        self._values = {width: groups[width] for width in widths}

    def discover_matches(
        self,
        operand: int,
        max_matches_per_len: int = 8,
        max_matches: int = 64,
        *,
        expired: Callable[[], bool] | None = None,
    ) -> list[SubrangeMatch]:
        """Find exact limb-aligned matches in width rank and offset order."""
        magnitude = abs(operand)
        length = integer_digits_base_n(magnitude)
        matches: list[SubrangeMatch] = []
        raw = None
        for width, values in self._values.items():
            if len(matches) >= max_matches or (expired and expired()):
                break
            if width > length:
                continue
            limit = min(max_matches, len(matches) + max_matches_per_len)
            if length >= _BYTE_SEARCH_MIN and len(values) <= _MAX_NEEDLES:
                # C-level byte search avoids slicing and hashing hundreds of large
                # Python integers. Preserve limb alignment and ascending offsets.
                if raw is None:
                    raw = magnitude.to_bytes(length * _BYTES_PER_LIMB, "little")
                matches.extend(_aligned(raw, values, width, limit - len(matches), expired))
                continue
            mask = (1 << (width * number_base_bit_shift)) - 1
            for start in range(length - width + 1):
                if len(matches) >= limit or (expired and start % 64 == 0 and expired()):
                    break
                block = (magnitude >> (start * number_base_bit_shift)) & mask
                if block in values:
                    matches.append(SubrangeMatch(start, width, block))
        return matches


def _aligned(
    raw: bytes, values: set[int], width: int, limit: int, expired: Callable[[], bool] | None
) -> list[SubrangeMatch]:
    found = []
    for value in values:
        needle = value.to_bytes(width * _BYTES_PER_LIMB, "little")
        offset = count = 0
        while count < limit:
            if expired and expired():
                return []
            pos = raw.find(needle, offset)
            if pos < 0:
                break
            if pos % _BYTES_PER_LIMB == 0:
                found.append(SubrangeMatch(pos // _BYTES_PER_LIMB, width, value))
                count += 1
            offset = pos + 1
    found.sort(key=lambda match: match.start_limb)
    return found[: max(0, limit)]
