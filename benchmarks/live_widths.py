"""Benchmark a live width bitset with per-frame filtering outside production."""

import json
import random
import sys
from collections import Counter
from contextlib import nullcontext
from statistics import median
from time import perf_counter_ns
from typing import TYPE_CHECKING
from unittest.mock import patch

import karatsuba.adaptive_multiply as engine
from benchmarks.cache_pressure import SEEDS, number
from karatsuba import MemoCache, MemoEntry, PlannerCacheSynopsis, adaptive_multiply_iterative
from karatsuba.splits import choose_split

if TYPE_CHECKING:
    from karatsuba import KaratsubaStats


class Indexed(MemoCache):
    """Maintain one bit per occupied limb width on insert and explicit removal."""

    def __init__(self) -> None:
        """Use the same 128-bit cutoff as the control."""
        super().__init__(128)
        self.live = 0
        self.counts: Counter[int] = Counter()

    def insert(self, x: int, y: int, product: int, recompute_work: int) -> MemoEntry:
        """Update the index only for a new key."""
        before = len(self)
        entry = super().insert(x, y, product, recompute_work)
        if len(self) > before:
            for operand in (x, y):
                width = (operand.bit_length() + 15) // 16
                self.counts[width] += 1
                self.live |= 1 << width
        return entry

    def discard(self, x: int, y: int) -> None:
        """Drop a bit when its final operand disappears."""
        before = len(self)
        super().discard(x, y)
        if len(self) < before:
            for operand in (x, y):
                width = (operand.bit_length() + 15) // 16
                self.counts[width] -= 1
                if not self.counts[width]:
                    self.live &= ~(1 << width)

    def clear_entries(self) -> None:
        """Reset the index with the cache."""
        super().clear_entries()
        self.live = 0
        self.counts.clear()


def filtered(  # noqa: PLR0913
    x: int,
    y: int,
    cache: Indexed,
    hints: PlannerCacheSynopsis | None,
    minimum: int,
    *,
    stats: KaratsubaStats | None = None,
) -> tuple[int, int]:
    """Filter the caller's stale shortlist by current live widths before slicing."""
    if hints:
        limit = (min(x.bit_length(), y.bit_length()) + 15) // 16
        eligible = cache.live & ((1 << limit) - 1)
        hints = PlannerCacheSynopsis(
            tuple(w for w in hints.valuable_widths if (eligible >> (w // 16)) & 1)
        )
    return choose_split(x, y, cache, hints, minimum, stats=stats)


def measure(bits: int, seed: int, label: str) -> dict[str, object]:
    """Time index maintenance separately from the benefit of reducing probes."""
    rng = random.Random(seed)
    x, y = number(rng, bits), number(rng, bits)
    mask = (1 << (bits // 2)) - 1
    a, b = (
        (x & mask, y & mask) if label == "hit" else (number(rng, bits // 2), number(rng, bits // 2))
    )
    hints = PlannerCacheSynopsis((bits // 8, bits // 4, bits * 3 // 8, bits // 2))
    modes = ["default", "stale", "maintain", "filter"]
    samples: dict[str, list[int]] = {k: [] for k in modes}
    metrics = {}
    for trial in range(13):
        pos = trial % len(modes)
        for mode in modes[pos:] + modes[:pos]:
            cache = Indexed() if mode in {"maintain", "filter"} else MemoCache(128)
            cache.insert(a, b, a * b, (bits // 32) ** 2)
            selected = None if mode == "default" else hints
            with (
                patch.object(engine, "choose_split", filtered)
                if mode == "filter"
                else nullcontext()
            ):
                start = perf_counter_ns()
                value = adaptive_multiply_iterative(-x, y, cache, synopsis=selected)
                elapsed = perf_counter_ns() - start
            assert value == -x * y
            if trial:
                samples[mode].append(elapsed)
            metrics[mode] = [cache.plan_probes, cache.exec_hits, len(cache)]
    return {
        "bits": bits,
        "seed": seed,
        "case": label,
        "samples_ns": samples,
        "median_ns": {m: median(v) for m, v in samples.items()},
        "plan_probes_hits_entries": metrics,
    }


if __name__ == "__main__":
    sys.stdout.write(
        json.dumps(
            [
                measure(bits, s, label)
                for s in SEEDS
                for bits in (2048, 4096, 8192)
                for label in ("hit", "miss")
            ]
        )
    )
