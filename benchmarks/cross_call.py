"""Cross-call fixtures and measurements for multiplication cache reuse."""

from __future__ import annotations

import inspect
import random
import sys
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from types import FrameType

from karatsuba import MemoCache, MemoEntry, adaptive_multiply_iterative, canonical_pair

type Pair = tuple[int, int]


@dataclass(frozen=True, slots=True)
class Case:
    """Two distinct signed, swapped roots with a controlled common region."""

    label: str
    first: Pair
    second: Pair
    target: Pair | None


def make_case(bits: int, label: str, seed: int) -> Case:
    """Create two pairs whose low, high, middle or no blocks match."""
    rng = random.Random(seed)
    if label not in {"low", "off-center", "high", "no-share", "midpoint"}:
        raise ValueError(label)
    a, b, c, d = (rng.getrandbits(bits) | (1 << (bits - 1)) for _ in range(4))
    limb_count = (bits + 15) // 16
    third = ((limb_count + 2) // 3) * 16
    ranges = {
        "low": (0, third),
        "high": (2 * third, bits - 2 * third),
        "off-center": (bits // 4, bits // 4),
        "midpoint": (0, (limb_count // 2) * 16),
    }
    target = None
    if label in ranges:
        offset, width = ranges[label]
        mask = ((1 << width) - 1) << offset
        target = canonical_pair((a & mask) >> offset, (b & mask) >> offset)
        c = (c & ~mask) | (a & mask)
        d = (d & ~mask) | (b & mask)
    return Case(label, (-a, b), (d, -c), target)


class ProofCache(MemoCache):
    """Track which successful hits refer to entries written by the first call."""

    def __init__(self, cutoff: int) -> None:
        """Start empty and record exact keys, independently of timing."""
        super().__init__(cutoff_bits=cutoff)
        self.first_keys: set[Pair] = set()
        self.credited: set[Pair] = set()
        self.plan_credited: set[Pair] = set()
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
        if self.phase == 2 and entry is not None and key in self.first_keys:
            (self.plan_credited if is_plan_probe else self.credited).add(key)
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


def computed_keys(case: Case, cutoff: int) -> set[Pair]:
    """Observe completed values on call one, including entries below the cache floor."""
    source, start = inspect.getsourcelines(adaptive_multiply_iterative)
    lines = {start + i for i, line in enumerate(source) if line.strip() == "if admit:"}
    observed: set[Pair] = set()

    def trace(frame: FrameType, event: str, _arg: object) -> Any:  # noqa: ANN401
        if (
            event == "line"
            and frame.f_code is adaptive_multiply_iterative.__code__
            and frame.f_lineno in lines
        ):
            values = frame.f_locals
            observed.add(canonical_pair(values["x"], values["y"]))
        return trace

    sys.settrace(trace)
    try:
        x, y = case.first
        assert adaptive_multiply_iterative(x, y, MemoCache(cutoff_bits=cutoff)) == x * y
    finally:
        sys.settrace(None)
    return observed
