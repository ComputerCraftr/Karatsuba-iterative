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

    def __init__(self, capacity: int = 256, max_bits: int = 16, bucket_bits: int = 8) -> None:
        """Select an entry limit and a small-factor range in bits."""
        if min(capacity, max_bits, bucket_bits) < 0:
            msg = "negative bucket parameter"
            raise ValueError(msg)
        self._capacity = capacity
        self._max_bits = max_bits
        self._bucket_bits = bucket_bits
        self._cache: OrderedDict[Key, int] = OrderedDict()
        self.hits = 0

    def product(self, factors: Iterable[int]) -> int:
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
            if key in self._cache:
                self.hits += 1
                part = self._cache[key]
                self._cache.move_to_end(key)
            else:
                part = product(pow(x, count) for x, count in key)
                if self._capacity:
                    self._cache[key] = part
                    if len(self._cache) > self._capacity:
                        self._cache.popitem(last=False)
            remaining.append(part)
        result = product(remaining)
        return -result if negative else result
