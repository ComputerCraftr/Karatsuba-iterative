# Copyright (c) 2021-2026 John "ComputerCraftr" Studnicka
"""Opt-in bounded memoization with probationary and protected entries."""

from __future__ import annotations

import math
import sys
from collections import OrderedDict
from itertools import islice
from typing import TYPE_CHECKING

from karatsuba.memo_cache import MemoCache, MemoEntry, canonical_pair

if TYPE_CHECKING:
    from collections.abc import Callable


type Key = tuple[int, int]

# Fixed allowance covers mapping slots, policy records and per-entry metadata.
_INDEX_AND_POLICY_BYTES = 2048
_INT_BASE_BYTES = sys.getsizeof(0)
_INT_DIGIT_BITS = sys.int_info.bits_per_digit
_INT_DIGIT_BYTES = sys.int_info.sizeof_digit
_ENTRY_OBJECT_BYTES = sys.getsizeof(MemoEntry(0, 0, 0, 0))
_KEY_OBJECT_BYTES = sys.getsizeof((0, 0))


def _int_bytes(value: int) -> int:
    return (
        _INT_BASE_BYTES
        + ((value.bit_length() + _INT_DIGIT_BITS - 1) // _INT_DIGIT_BITS) * _INT_DIGIT_BYTES
    )


def conservative_entry_bytes(x: int, y: int, product: int, work: int) -> int:
    """Estimate integer, entry, key, index and policy allocations in O(1)."""
    return (
        _INDEX_AND_POLICY_BYTES
        + _ENTRY_OBJECT_BYTES
        + _KEY_OBJECT_BYTES
        + _int_bytes(x)
        + _int_bytes(y)
        + _int_bytes(product)
        + _int_bytes(work)
    )


class BoundedMemoCache(MemoCache):
    """Bound estimated retained entry bytes using a caller-calibrated runtime model.

    The byte cap sums a conservative per-entry charge for Python integer, entry,
    key, index and policy storage. It differs from the inherited payload-only
    ``total_retained_bytes`` and excludes allocator fragmentation. The estimator receives
    operand bit lengths and returns estimated saved nanoseconds. It is a
    caller-supplied model, independent of ``recompute_work``.
    """

    def __init__(  # noqa: PLR0913
        self,
        *,
        max_bytes: int,
        estimator: Callable[[int, int], float],
        cutoff_bits: int = 16,
        min_cache_bits: int | None = None,
        min_work: int = 0,
        max_operand_bits: int = 1_000_000,
        protected_fraction: float = 0.8,
        enabled: bool = True,
    ) -> None:
        """Configure bounded admission and a protected byte share."""
        if any(type(n) is not int or n < 0 for n in (max_bytes, min_work, max_operand_bits)):
            message = "limits must be nonnegative"
            raise ValueError(message)
        if not 0.0 <= protected_fraction <= 1.0:
            message = "protected_fraction must be between zero and one"
            raise ValueError(message)
        super().__init__(cutoff_bits=cutoff_bits, enabled=enabled, min_cache_bits=min_cache_bits)
        self._max_bytes = max_bytes
        self.min_work = min_work
        self.max_operand_bits = max_operand_bits
        self.estimator = estimator
        self.protected_bytes_limit = int(max_bytes * protected_fraction)
        self._probation: OrderedDict[Key, None] = OrderedDict()
        self._protected: OrderedDict[Key, None] = OrderedDict()
        self._estimates: dict[Key, float] = {}
        self._charges: dict[Key, int] = {}
        self._charged_bytes = 0
        self._frequency: dict[Key, tuple[float, int]] = {}
        self._policy_epoch = 0
        self._protected_total = 0
        self.evictions = 0

    @property
    def max_bytes(self) -> int:
        """Return the fixed conservative cache-owned allocation budget."""
        return self._max_bytes

    @property
    def charged_bytes(self) -> int:
        """Return the conservative charge for entries currently owned by the cache."""
        return self._charged_bytes

    def _demote_excess(self) -> None:
        while self._protected and self._protected_total > self.protected_bytes_limit:
            key, _ = self._protected.popitem(last=False)
            self._protected_total -= self._charges[key]
            self._probation[key] = None

    def _frequency_now(self, key: Key) -> float:
        frequency, epoch = self._frequency[key]
        # Give new entries a full turnover to show reuse. Previously hot
        # entries age on each admission so a new working set can displace them.
        period = 1 if key in self._protected else max(1, len(self))
        return frequency * math.pow(0.8, (self._policy_epoch - epoch) / period)

    def _score(self, key: Key) -> float:
        return self._estimates[key] * self._frequency_now(key) / self._charges[key]

    def _evict_to_budget(self) -> None:
        # Sample at most eight candidates per tier for each eviction.
        while self.charged_bytes > self.max_bytes:
            if not self._probation:
                key, _ = self._protected.popitem(last=False)
                self._protected_total -= self._charges[key]
                self._probation[key] = None
            # Include newcomers in the sample, so cheap children can be
            # rejected instead of displacing a more expensive retained root.
            candidates = (*islice(self._probation, 4), *islice(reversed(self._probation), 4))
            key = min(candidates, key=self._score)
            if self._protected:
                weak = min(islice(self._protected, 8), key=self._score)
                if self._score(weak) < self._score(key):
                    key = weak
            self.discard(*key)
            self.evictions += 1

    def get(self, x: int, y: int, *, is_plan_probe: bool = False) -> MemoEntry | None:
        """Promote execution hits only, leaving planner probes policy-neutral."""
        entry = super().get(x, y, is_plan_probe=is_plan_probe)
        if entry is not None and not is_plan_probe:
            key = canonical_pair(abs(x), abs(y))
            self._frequency[key] = (self._frequency_now(key) + 1.0, self._policy_epoch)
            self._probation.pop(key, None)
            if key not in self._protected:
                self._protected_total += self._charges[key]
            self._protected[key] = None
            self._protected.move_to_end(key)
            self._demote_excess()
        return entry

    def insert(self, x: int, y: int, product: int, recompute_work: int) -> MemoEntry:
        """Admit eligible entries and evict low-value entries from a bounded sample."""
        ax, ay = abs(x), abs(y)
        key = canonical_pair(ax, ay)
        if self.peek(ax, ay) is not None or not self.enabled:
            return super().insert(ax, ay, product, recompute_work)
        bx, by = ax.bit_length(), ay.bit_length()
        size = (bx + 7) // 8 + (by + 7) // 8 + (abs(product).bit_length() + 7) // 8 + 64
        charge = conservative_entry_bytes(ax, ay, product, recompute_work)
        if (
            min(bx, by) < self.min_cache_bits
            or max(bx, by) > self.max_operand_bits
            or recompute_work < self.min_work
            or charge > self.max_bytes
        ):
            return MemoEntry(abs(product), bx, by, recompute_work, estimated_retained_bytes=size)
        estimate = self.estimator(bx, by)
        if not math.isfinite(estimate) or estimate < 0:
            message = "estimator must return finite nonnegative nanoseconds"
            raise ValueError(message)
        self._policy_epoch += 1
        entry = super().insert(ax, ay, product, recompute_work)
        self._probation[key] = None
        self._charges[key] = charge
        self._charged_bytes += charge
        self._frequency[key] = (1.0, self._policy_epoch)
        self._estimates[key] = estimate
        self._evict_to_budget()
        return entry

    def discard(self, x: int, y: int) -> None:
        """Remove an entry and all associated bounded policy metadata."""
        key = canonical_pair(abs(x), abs(y))
        if key in self._protected:
            self._protected_total -= self._charges[key]
        self._charged_bytes -= self._charges.pop(key, 0)
        super().discard(x, y)
        self._probation.pop(key, None)
        self._protected.pop(key, None)
        self._estimates.pop(key, None)
        self._frequency.pop(key, None)

    def clear_entries(self) -> None:
        """Discard all entries and policy metadata without resetting metrics."""
        super().clear_entries()
        self._probation.clear()
        self._protected.clear()
        self._charges.clear()
        self._charged_bytes = 0
        self._estimates.clear()
        self._frequency.clear()
        self._policy_epoch = 0
        self._protected_total = 0

    def reset_metrics(self) -> None:
        """Reset aggregate cache and eviction metrics without changing entries."""
        super().reset_metrics()
        self.evictions = 0
