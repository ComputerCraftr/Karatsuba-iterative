# Copyright (c) 2021-2026 John "ComputerCraftr" Studnicka
"""Explicit bounded reuse of small factor multisets across related batches."""

from collections import Counter, OrderedDict
from typing import TYPE_CHECKING

from karatsuba.factors import product

if TYPE_CHECKING:
    from collections.abc import Iterable

type Key = tuple[tuple[int, int], ...]


class FactorBuckets:
    """Cache exact sorted factor counts in fixed magnitude ranges per instance."""

    def __init__(
        self,
        capacity: int = 256,
        max_bits: int = 16,
        bucket_bits: int = 8,
        *,
        min_work: int = 0,
    ) -> None:
        """Set entry capacity, factor ranges, and a floor measured in input bits.

        The floor applies to reads and writes, and defaults to zero.
        """
        if min(capacity, max_bits, bucket_bits, min_work) < 0:
            msg = "negative bucket parameter"
            raise ValueError(msg)
        self._min_work = min_work
        self._capacity = capacity
        self._max_bits = max_bits
        self._bucket_bits = bucket_bits
        self._cache: OrderedDict[Key, int] = OrderedDict()
        self.hits = 0
        self.misses = 0
        self.bypasses = 0
        self.evictions = 0

    @property
    def entries(self) -> int:
        """Return the number of resident factor products."""
        return len(self._cache)

    def product(self, factors: Iterable[int]) -> int:  # noqa: C901
        """Multiply signed factors with exact multiplicity and permutation reuse."""
        groups: dict[int, Counter[int]] = {}
        remaining = []
        negative = False
        for term in factors:
            if not isinstance(term, int):
                msg = "integer factor required"
                raise TypeError(msg)
            negative ^= term < 0
            x = abs(term)
            if x.bit_length() > self._max_bits:
                remaining.append(x)
            elif x != 1:
                bucket = x >> self._bucket_bits
                if bucket not in groups:
                    groups[bucket] = Counter()
                groups[bucket][x] += 1
        for group in groups.values():
            key = tuple(sorted(group.items()))
            work = sum(x.bit_length() * count for x, count in key)
            eligible = self._capacity > 0 and work >= self._min_work
            if eligible and key in self._cache:
                self.hits += 1
                part = self._cache[key]
                self._cache.move_to_end(key)
            else:
                if eligible:
                    self.misses += 1
                else:
                    self.bypasses += 1
                part = product(pow(x, count) for x, count in key)
                if eligible:
                    self._cache[key] = part
                    if len(self._cache) > self._capacity:
                        self._cache.popitem(last=False)
                        self.evictions += 1
            remaining.append(part)
        result = product(remaining)
        return -result if negative else result
