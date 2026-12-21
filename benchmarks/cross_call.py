"""Cross-call fixtures and measurements for multiplication cache reuse."""

from __future__ import annotations

import random
from dataclasses import dataclass

from karatsuba import MemoCache, MemoEntry, adaptive_multiply_iterative, canonical_pair

type Pair = tuple[int, int]


@dataclass(frozen=True, slots=True)
class Case:
    """Two distinct signed, swapped roots with a controlled common region."""

    label: str
    first: Pair
    second: Pair


def make_case(bits: int, label: str, seed: int) -> Case:
    """Create two pairs whose low, high, middle or no blocks match."""
    rng = random.Random(seed)
    width = bits // 4
    blocks = [[rng.getrandbits(width) for _ in range(4)] for _ in range(4)]
    for item in blocks:
        item[-1] |= 1 << (width - 1)
    shared = {"low": 0, "off-center": 1, "high": 3}.get(label)
    if label not in {"low", "off-center", "high", "no-share"}:
        raise ValueError(label)
    if shared is not None:
        blocks[2][shared] = blocks[0][shared]
        blocks[3][shared] = blocks[1][shared]

    def join(values: list[int]) -> int:
        return sum(value << (index * width) for index, value in enumerate(values))

    a, b, c, d = map(join, blocks)
    return Case(label, (-a, b), (d, -c))


class ProofCache(MemoCache):
    """Track which successful hits refer to entries written by the first call."""

    def __init__(self, cutoff: int) -> None:
        """Start empty and record exact keys, independently of timing."""
        super().__init__(cutoff_bits=cutoff)
        self.first_keys: set[Pair] = set()
        self.credited: set[Pair] = set()
        self.phase = 1

    def insert(self, x: int, y: int, product: int, recompute_work: int) -> MemoEntry:
        """Record admitted first-call keys after insertion succeeds."""
        entry = super().insert(x, y, product, recompute_work)
        if self.phase == 1 and self.enabled:
            self.first_keys.add(canonical_pair(abs(x), abs(y)))
        return entry

    def get(self, x: int, y: int, *, is_plan_probe: bool = False) -> MemoEntry | None:
        """Credit verified execution hits only when call one wrote the key."""
        entry = super().get(x, y, is_plan_probe=is_plan_probe)
        key = canonical_pair(abs(x), abs(y))
        if self.phase == 2 and not is_plan_probe and entry is not None and key in self.first_keys:
            self.credited.add(key)
        return entry


def prove(case: Case, cutoff: int) -> ProofCache:
    """Execute both calls from an empty cache and return independently observed proof."""
    cache = ProofCache(cutoff)
    assert not cache.entries_snapshot()
    x, y = case.first
    assert adaptive_multiply_iterative(x, y, cache) == x * y
    cache.phase = 2
    x, y = case.second
    assert canonical_pair(abs(x), abs(y)) not in cache.first_keys
    assert adaptive_multiply_iterative(x, y, cache) == x * y
    assert cache.credited <= cache.first_keys
    return cache
