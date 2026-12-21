"""Copyright (c) 2021-2026 John "ComputerCraftr" Studnicka.

Fingerprint-based multi-resolution subrange index for mapping cached entries to operand subranges.
"""

from dataclasses import dataclass
from typing import TYPE_CHECKING

from karatsuba.baseline import number_base_bit_shift

if TYPE_CHECKING:
    from karatsuba.memo_cache import MemoCache

MODULUS = (1 << 61) - 1  # Mersenne prime 2^61 - 1 for fast rolling hash
BASE = 65537  # Base > 2^16


def _to_limbs(n: int) -> list[int]:
    """Convert a non-negative integer into a list of 16-bit unsigned limbs (LSB first)."""
    limbs: list[int] = []
    val = abs(n)
    if val == 0:
        return [0]
    mask = (1 << number_base_bit_shift) - 1
    while val > 0:
        limbs.append(val & mask)
        val >>= number_base_bit_shift
    return limbs


def _limb_slice_to_int(limbs: list[int], start: int, count: int) -> int:
    val = 0
    for i in range(start + count - 1, start - 1, -1):
        val = (val << number_base_bit_shift) | limbs[i]
    return val


def compute_limb_fingerprint(limbs: list[int], start: int, count: int) -> int:
    """Compute polynomial fingerprint for limbs[start .. start+count-1] (MSB to LSB order)."""
    h = 0
    for i in range(start + count - 1, start - 1, -1):
        h = (h * BASE + limbs[i]) % MODULUS
    return h


@dataclass(frozen=True, slots=True)
class CachedOperandRef:
    """A cached operand referenced by a fingerprint."""

    cache_key: tuple[int, int]
    side: int  # 0 for key[0], 1 for key[1]
    value: int
    limb_count: int
    recompute_work: int


@dataclass(frozen=True, slots=True)
class SubrangeMatch:
    """A verified match for an interior operand range."""

    start_limb: int
    limb_count: int
    cached_ref: CachedOperandRef


class SubrangeFingerprintIndex:
    """Index cached operands for interior range discovery."""

    def __init__(self, cache: MemoCache, max_widths: int = 16) -> None:
        """Index a bounded set of valuable cached widths."""
        self.cutoff_bits: int = cache.cutoff_bits
        self._index: dict[tuple[int, int], list[CachedOperandRef]] = {}
        self.valuable_lengths: list[int] = []

        length_work: dict[int, int] = {}

        for key, entry in cache.entries_snapshot():
            ax, ay = key[0], key[1]
            lx = (entry.operand_bits_x + number_base_bit_shift - 1) // number_base_bit_shift
            ly = (entry.operand_bits_y + number_base_bit_shift - 1) // number_base_bit_shift

            length_work[lx] = length_work.get(lx, 0) + entry.recompute_work
            length_work[ly] = length_work.get(ly, 0) + entry.recompute_work

            limbs_x = _to_limbs(ax)
            limbs_y = _to_limbs(ay)

            while len(limbs_x) < lx:
                limbs_x.append(0)
            while len(limbs_y) < ly:
                limbs_y.append(0)

            fx = compute_limb_fingerprint(limbs_x, 0, lx)
            fy = compute_limb_fingerprint(limbs_y, 0, ly)

            ref_x = CachedOperandRef(
                cache_key=key,
                side=0,
                value=ax,
                limb_count=lx,
                recompute_work=entry.recompute_work,
            )
            ref_y = CachedOperandRef(
                cache_key=key,
                side=1,
                value=ay,
                limb_count=ly,
                recompute_work=entry.recompute_work,
            )

            self._index.setdefault((lx, fx), []).append(ref_x)
            self._index.setdefault((ly, fy), []).append(ref_y)

        sorted_lens = sorted(
            length_work.keys(), key=lambda length: length_work[length], reverse=True
        )
        self.valuable_lengths = sorted_lens[:max_widths]

    def discover_matches(
        self,
        operand: int,
        max_matches_per_len: int = 8,
        max_total_verifications: int = 64,
    ) -> list[SubrangeMatch]:
        """Scan the operand and return verified subrange matches."""
        if operand == 0:
            return []

        limbs = _to_limbs(operand)
        n_limbs = len(limbs)
        matches: list[SubrangeMatch] = []
        verifications = 0

        for length in self.valuable_lengths:
            if n_limbs < length:
                continue

            len_matches = 0
            for start in range(n_limbs - length + 1):
                if len_matches >= max_matches_per_len or verifications >= max_total_verifications:
                    break

                h = compute_limb_fingerprint(limbs, start, length)
                candidates = self._index.get((length, h))
                if candidates:
                    actual_val = _limb_slice_to_int(limbs, start, length)
                    for ref in candidates:
                        verifications += 1
                        if actual_val == ref.value:
                            matches.append(
                                SubrangeMatch(start_limb=start, limb_count=length, cached_ref=ref)
                            )
                            len_matches += 1
                            break

        return matches
