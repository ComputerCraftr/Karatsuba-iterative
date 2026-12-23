# Copyright (c) 2021-2026 John "ComputerCraftr" Studnicka
"""Bound repeated failed block searches in one caller-defined workload epoch."""

from typing import TYPE_CHECKING
from weakref import ref

from karatsuba.phase4_planner import BlockConvolutionPlan, Phase4Planner

if TYPE_CHECKING:
    from karatsuba.memo_cache import MemoCache
    from karatsuba.planner import PlannerCacheSynopsis
    from karatsuba.runtime_cost_model import RuntimeCostProfile


class Phase4Circuit(Phase4Planner):
    """Skip repeated misses for similarly sized roots, periodically retrying."""

    def __init__(
        self, profile: RuntimeCostProfile, *, misses: int = 2, retry: int = 16, capacity: int = 64
    ) -> None:
        """Use a finite number of buckets and the calibrated planner's strict budget."""
        if min(misses, retry, capacity) < 1:
            msg = "positive limits required"
            raise ValueError(msg)
        super().__init__(profile=profile)
        self._limits = misses, retry, capacity
        self._cache: ref[MemoCache] | None = None
        self._epoch = 0
        self._failures: dict[tuple[int, int], int] = {}
        self.attempts = self.accepted = self.bypasses = 0

    def reset(self) -> None:
        """Start a new workload epoch, preserving cumulative diagnostics."""
        self._failures.clear()

    def plan(
        self,
        x: int,
        y: int,
        cache: MemoCache,
        *,
        synopsis: PlannerCacheSynopsis | None = None,
        toom3_min_bits: int = 512,
    ) -> BlockConvolutionPlan | None:
        """Observe decisions without running an extra multiplication to measure savings."""
        if self._cache is None or self._cache() is not cache or cache.generation != self._epoch:
            self.reset()
            self._cache = ref(cache)
            self._epoch = cache.generation
        a, b = x.bit_length().bit_length(), y.bit_length().bit_length()
        key = (min(a, b), max(a, b))
        misses, retry, capacity = self._limits
        count = self._failures.get(key, 0)
        if misses <= count < misses + retry:
            self._failures[key] = count + 1
            self.bypasses += 1
            return None
        self.attempts += 1
        plan = super().plan(x, y, cache, synopsis=synopsis, toom3_min_bits=toom3_min_bits)
        if plan is not None:
            self.accepted += 1
            self._failures.pop(key, None)
        else:
            if key not in self._failures and len(self._failures) >= capacity:
                self._failures.pop(next(iter(self._failures)))
            self._failures[key] = min(count + 1, misses)
        return plan
