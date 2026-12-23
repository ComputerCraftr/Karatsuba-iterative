# Copyright (c) 2021-2026 John "ComputerCraftr" Studnicka
"""Experimental bounded two-level split lookahead for recursive multiplication."""

from __future__ import annotations

from time import perf_counter_ns
from typing import TYPE_CHECKING

from karatsuba.planner import PlannerCacheSynopsis
from karatsuba.splits import _candidates, choose_split

if TYPE_CHECKING:
    from collections.abc import Callable

    from karatsuba.baseline import KaratsubaStats
    from karatsuba.memo_cache import MemoCache

_MIN_BITS = 1024
_LIMB = 16
_TOOM = 3


def _children(x: int, y: int, kind: int, shift: int) -> tuple[tuple[int, int], ...]:
    mask = (1 << shift) - 1
    a0, b0 = x & mask, y & mask
    a1, b1 = x >> shift, y >> shift
    if kind == 2:
        return ((a0, b0), (a0 + a1, b0 + b1), (a1, b1))
    a2, b2 = a1 >> shift, b1 >> shift
    a1, b1 = a1 & mask, b1 & mask
    return (
        (a0, b0),
        (a0 + a1 + a2, b0 + b1 + b2),
        (abs(a0 - a1 + a2), abs(b0 - b1 + b2)),
        (a0 + 2 * a1 + 4 * a2, b0 + 2 * b1 + 4 * b2),
        (a2, b2),
    )


def _eligible(x: int, y: int, cache: MemoCache) -> bool:
    return cache.enabled and min(x.bit_length(), y.bit_length()) >= cache.min_cache_bits


def _estimate(x: int, y: int, cache: MemoCache) -> float:
    if not x or not y or (_eligible(x, y, cache) and cache.peek(x, y) is not None):
        return 0.0
    return float((max(x.bit_length(), y.bit_length()) / _LIMB) ** 1.5)


def _options(x: int, y: int, hints: PlannerCacheSynopsis, threshold: int) -> set[tuple[int, int]]:
    bx, by = x.bit_length(), y.bit_length()
    small = (min(bx, by) + 15) // 16
    large = (max(bx, by) + 15) // 16
    legal = min(bx, by) >= threshold and 2 * ((large + 2) // 3) < small
    return _candidates(hints.valuable_widths, small, large, legal_toom=legal)


class Lookahead:
    """Evaluate a bounded second level. Create one instance per multiplication."""

    def __init__(
        self,
        max_nodes: int = 8,
        min_bits: int = _MIN_BITS,
        *,
        savings_ns: Callable[[int, int], int] | None = None,
    ) -> None:
        """Set the maximum number of expanded nodes and minimum operand size."""
        if max_nodes < 0 or min_bits < _LIMB:
            msg = "invalid lookahead budget"
            raise ValueError(msg)
        self.max_nodes = max_nodes
        self.min_bits = min_bits
        self.savings_ns = savings_ns
        self.nodes = 0
        self.refreshes = 0
        self.replan_ns = 0
        self._cache_id: int | None = None
        self._recent: tuple[int, ...] = ()

    def begin(self, cache: MemoCache) -> None:
        """Reset state at the start of each multiplication."""
        self.nodes = self.refreshes = self.replan_ns = 0
        self._cache_id = id(cache)
        self._recent = tuple(id(entry) for entry in cache.recent_entries())

    def __call__(  # noqa: PLR0913, C901
        self,
        x: int,
        y: int,
        cache: MemoCache,
        synopsis: PlannerCacheSynopsis | None,
        toom3_min_bits: int,
        *,
        stats: KaratsubaStats | None = None,
    ) -> tuple[int, int]:
        """Choose a split using at most two levels of bounded cache probes."""
        if self._cache_id != id(cache):
            self.begin(cache)
        baseline = choose_split(x, y, cache, synopsis, toom3_min_bits, stats=stats)
        if self.nodes >= self.max_nodes or min(x.bit_length(), y.bit_length()) < self.min_bits:
            return baseline
        self.nodes += 1
        start = perf_counter_ns()
        recent = tuple(id(entry) for entry in cache.recent_entries())
        changed = recent != self._recent
        new_ids = set(recent) - set(self._recent)
        self._recent = recent
        hints = PlannerCacheSynopsis.recent(cache) if changed else synopsis
        if hints is None or not hints.valuable_widths:
            return baseline
        options = _options(x, y, hints, toom3_min_bits)
        options.add(baseline)
        best, best_score = baseline, float("inf")
        best_hit: tuple[int, int] | None = None
        baseline_pairs = {tuple(sorted(pair)) for pair in _children(x, y, *baseline)}
        for kind, shift in options:
            children = _children(x, y, kind, shift)
            score = 0.0
            hit = None
            for a, b in children:
                child_cost = _estimate(a, b, cache)
                if not child_cost and a and b and _eligible(a, b, cache):
                    entry = cache.peek(a, b)
                    if (
                        entry is not None
                        and id(entry) in new_ids
                        and tuple(sorted((a, b))) not in baseline_pairs
                    ):
                        hit = (a, b)
                if min(a.bit_length(), b.bit_length()) >= self.min_bits:
                    candidate = choose_split(
                        a, b, cache, hints, toom3_min_bits, record_probes=False
                    )
                    child_cost = min(
                        child_cost,
                        sum(_estimate(u, v, cache) for u, v in _children(a, b, *candidate)),
                    )
                score += child_cost
            if score < best_score:
                best, best_score, best_hit = (kind, shift), score, hit
        elapsed = perf_counter_ns() - start
        if changed and best != baseline:
            if best_hit is None or self.savings_ns is None:
                self.replan_ns += elapsed
                return baseline
            saved = self.savings_ns(*best_hit)
            elapsed = perf_counter_ns() - start
            if saved <= elapsed:
                self.replan_ns += elapsed
                return baseline
            self.refreshes += 1
        self.replan_ns += elapsed
        return best
