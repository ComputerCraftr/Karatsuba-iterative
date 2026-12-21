"""Separate split selection, cache traffic and computation on matched operands."""

import json
import random
import sys
from contextlib import nullcontext
from statistics import median
from time import perf_counter_ns
from typing import TYPE_CHECKING
from unittest.mock import patch

import karatsuba.adaptive_multiply as engine
from benchmarks.ablations import AdmissionCache
from benchmarks.cache_pressure import SEEDS, number
from benchmarks.compare import SIZES, calculate
from karatsuba import (
    HybridMultiplicationStats,
    MemoCache,
    adaptive_multiply_iterative,
    karatsuba_multiply_iterative,
)
from karatsuba.splits import choose_split

if TYPE_CHECKING:
    from karatsuba import KaratsubaStats, MemoEntry, PlannerCacheSynopsis

_CUTOFF = 128
_CASES = {"midpoint": (2, 768), "off-center": (2, 512), "toom-hit": (3, 512), "toom-miss": (3, 512)}


class Floor(AdmissionCache):
    """Also skip lookups below the same write threshold."""

    def get(self, x: int, y: int, *, is_plan_probe: bool = False) -> MemoEntry | None:
        """Reject small probes before hashing either operand."""
        if min(x.bit_length(), y.bit_length()) < 2 * self.cutoff_bits:
            return None
        return super().get(x, y, is_plan_probe=is_plan_probe)


def cold_cache(mode: str) -> MemoCache:
    if mode == "no-write":
        return AdmissionCache(_CUTOFF, None)
    if mode == "floor":
        return Floor(_CUTOFF, 2 * _CUTOFF)
    return MemoCache(_CUTOFF, min_cache_bits=0, enabled=mode not in {"disabled", "minimal"})


def _midpoint(
    x: int,
    y: int,
    _cache: MemoCache,
    _hints: PlannerCacheSynopsis | None,
    _minimum: int,
    *,
    stats: KaratsubaStats | None = None,  # noqa: ARG001 -- match the planner callback
) -> tuple[int, int]:
    return 2, ((min(x.bit_length(), y.bit_length()) + 15) // 32) * 16


def cold(seed: int, bits: int, *, mixed: bool) -> dict[str, object]:
    """Compare cold policies, including an explicitly matched Karatsuba-only tree."""
    rng = random.Random(seed)
    x, y = number(rng, bits), number(rng, bits)
    toom = 512 if mixed else bits + 1
    modes = ["fixed", "disabled", "no-write", "normal", "floor"]
    if mixed:
        modes.extend(["replay", "reference"])
    else:
        modes.append("minimal")
    samples: dict[str, list[int]] = {m: [] for m in modes}
    counts = {}
    for trial in range(22):
        shift = trial % len(modes)
        for mode in modes[shift:] + modes[:shift]:
            cache = cold_cache(mode)
            stats = HybridMultiplicationStats() if not trial else None
            with (
                patch.object(engine, "choose_split", _midpoint)
                if mode == "minimal"
                else nullcontext()
            ):
                start = perf_counter_ns()
                if mode in {"replay", "reference"}:
                    product = calculate(
                        "adaptive" if mode == "replay" else "fixed", x, y, cache, _CUTOFF
                    )
                elif mode == "fixed":
                    product = karatsuba_multiply_iterative(x, y, cutoff_bits=_CUTOFF, stats=stats)
                else:
                    product = adaptive_multiply_iterative(x, y, cache, stats, toom3_min_bits=toom)
                elapsed = perf_counter_ns() - start
            assert product == x * y
            if stats is None:
                samples[mode].append(elapsed)
            elif mode not in {"replay", "reference"}:
                assert cache.plan_probes == cache.exec_hits == stats.planner_invocations == 0
                counts[mode] = {
                    "frames": stats.eval_nodes,
                    "splits": stats.splits,
                    "base": stats.base_multiplications,
                    "planner_ns": stats.planner_time_ns,
                    "plan_probes": cache.plan_probes,
                    "reads": cache.exec_probes,
                    "hits": cache.exec_hits,
                    "writes": len(cache),
                }
    if not mixed:
        assert len({d["frames"] for d in counts.values()}) == 1
    return {
        "seed": seed,
        "bits": bits,
        "mixed": mixed,
        "counts": counts,
        "samples_ns": samples,
        "median_ns": {m: median(v) for m, v in samples.items()},
    }


def worked(seed: int, cutoff: int) -> dict[str, object]:
    """Force only the first split, leaving all descendant choices intact."""
    rng = random.Random(seed)
    x, y = number(rng, 1536), number(rng, 1536)
    low_x, low_y = x & ((1 << 512) - 1), y & ((1 << 512) - 1)
    modes = [*_CASES, "auto-hit", "auto-miss"]
    samples: dict[str, list[int]] = {m: [] for m in modes}
    counts = {}
    for trial in range(19):
        start_at = trial % len(modes)
        for mode in modes[start_at:] + modes[:start_at]:
            cache = MemoCache(cutoff)
            if not mode.endswith("miss"):
                cache.insert(low_x, low_y, low_x * low_y, 1024)
            forced = _CASES.get(mode)

            def select(  # noqa: PLR0913 -- match the planner and bind one root decision
                a: int,
                b: int,
                memo: MemoCache,
                hints: PlannerCacheSynopsis | None,
                minimum: int,
                *,
                stats: KaratsubaStats | None = None,
                root: tuple[int, int] | None = forced,
            ) -> tuple[int, int]:
                if a == x and b == y and root is not None:
                    return root
                return choose_split(a, b, memo, hints, minimum, stats=stats)

            stats = HybridMultiplicationStats() if not trial else None
            # The patch is local to this single-process benchmark and restored before validation.
            with (
                patch.object(engine, "choose_split", select)
                if forced is not None
                else nullcontext()
            ):
                start = perf_counter_ns()
                product = adaptive_multiply_iterative(-x, y, cache, stats)
                elapsed = perf_counter_ns() - start
            assert product == -x * y
            if stats is None:
                samples[mode].append(elapsed)
            else:
                split = next(iter(stats.split_counts))
                assert split == (forced or (3, 512))
                counts[mode] = {
                    "split": split,
                    "hits": cache.exec_hits,
                    "plan_hits": cache.plan_hits,
                    "base": stats.base_multiplications,
                }
    return {
        "seed": seed,
        "cutoff": cutoff,
        "counts": counts,
        "samples_ns": samples,
        "median_ns": {m: median(v) for m, v in samples.items()},
    }


def hit_cost(seed: int, bits: int) -> dict[str, object]:
    """Compare one child hit with equal-width noise and a truly empty root."""
    rng = random.Random(seed)
    x, y = number(rng, bits), number(rng, bits)
    shift = (bits + 47) // 48 * 16 if bits >= 512 else (bits + 15) // 32 * 16
    mask = (1 << shift) - 1
    pairs = {
        "empty": None,
        "unrelated": (number(rng, shift), number(rng, shift)),
        "child": (x & mask, y & mask),
    }
    results: dict[str, list[int]] = {name: [] for name in pairs}
    hits = {}
    for i in range(31):
        names = list(pairs)
        pos = i % len(names)
        for name in names[pos:] + names[:pos]:
            cache = MemoCache(128)
            pair = pairs[name]
            if pair:
                cache.insert(*pair, pair[0] * pair[1], (shift // 16) ** 2)
            start = perf_counter_ns()
            product = adaptive_multiply_iterative(x, y, cache)
            elapsed = perf_counter_ns() - start
            assert product == x * y
            if i:
                results[name].append(elapsed)
            hits[name] = cache.exec_hits
    return {
        "bits": bits,
        "seed": seed,
        "shift": shift,
        "hits": hits,
        "samples_ns": results,
        "median_ns": {k: median(v) for k, v in results.items()},
    }


def native(seed: int) -> dict[int, list[float]]:
    """Measure batches of distinct equal-length products around the proposed cutoff."""
    rng = random.Random(seed)
    sizes = [128, 256, 512, 768, 1024, 1536, 1980, 2070, 2099, 2100, 2101, 2130, 2220, 3072, 4096]
    samples: dict[int, list[float]] = {size: [] for size in sizes}
    inputs = {size: [(number(rng, size), number(rng, size)) for _ in range(128)] for size in sizes}
    for trial in range(16):
        rng.shuffle(sizes)
        for size in sizes:
            pairs = inputs[size]
            start = perf_counter_ns()
            for x, y in pairs:
                _ = x * y
            elapsed = perf_counter_ns() - start
            if trial:
                samples[size].append(elapsed / len(pairs))
    return samples


if __name__ == "__main__":
    sys.stdout.write(
        json.dumps(
            {
                "worked": [worked(seed, c) for seed in SEEDS for c in (128, 512, 1024)],
                "cold": [
                    cold(seed, bits, mixed=mixed)
                    for seed in (42, 84, 123, 1001, 1002)
                    for bits in SIZES
                    for mixed in (True, False)
                ],
                "reuse": [
                    hit_cost(seed, bits)
                    for seed in SEEDS
                    for bits in (128, 256, 384, 512, 768, 1024, 1536)
                ],
                "native": [native(seed) for seed in SEEDS],
            }
        )
    )
