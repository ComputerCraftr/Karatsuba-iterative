"""Audit public multiplication engines across independent checkouts.

Run with PYTHONPATH pointing to the checkout and pass its exact --revision.
For example, PYTHONPATH=. python benchmarks/release_audit.py --help.
"""

from __future__ import annotations

import argparse
import json
import random
import statistics
import time
from pathlib import Path
from typing import Any

import karatsuba as k


class FifoCache(k.MemoCache):
    """Bound the number of entries and observe execution child operands."""

    def __init__(self, cutoff: int, capacity: int) -> None:
        """Set the capacity and clear observed activity."""
        if capacity < 1:
            message = "capacity must be positive"
            raise ValueError(message)
        super().__init__(cutoff_bits=cutoff)
        self.capacity = capacity
        self.evictions = 0
        self.visits: list[tuple[int, int]] = []
        self.trace = False
        self.peak = 0

    def get(self, x: int, y: int, is_plan_probe: bool = False) -> k.MemoEntry | None:  # noqa: FBT001, FBT002
        """Record real execution probes, preserving the cache contract."""
        if self.trace and not is_plan_probe:
            self.visits.append((abs(x), abs(y)))
        return super().get(x, y, is_plan_probe=is_plan_probe)

    def insert(self, x: int, y: int, product: int, recompute_work: int) -> k.MemoEntry:
        """Evict oldest insertion before admitting a new entry."""
        key = k.canonical_pair(abs(x), abs(y))
        if key not in self._entries and len(self) >= self.capacity:
            old = next(iter(self._entries))
            entry = self._entries.pop(old)
            self.total_retained_bytes -= entry.estimated_retained_bytes
            self.evictions += 1
        result = super().insert(x, y, product, recompute_work)
        self.peak = max(self.peak, len(self))
        return result


def trap_case(bits: int, ratio: int, seed: int) -> tuple[int, int, tuple[int, int]]:
    """Return operands and an exact cached low block for an uneven pair."""
    rng = random.Random(seed)
    short = bits // ratio
    width = max(64, (short * 3) // 8)
    x = rng.getrandbits(bits) | (1 << (bits - 1))
    y = rng.getrandbits(short) | (1 << (short - 1))
    mask = (1 << width) - 1
    return x, y, (x & mask, y & mask)


def root_widths(x: int, y: int, visits: list[tuple[int, int]]) -> list[int]:
    """Find widths consistent with the observed first child of the root."""
    if len(visits) < 2 or visits[0] != (abs(x), abs(y)):
        return []
    child = visits[1]
    return [
        w
        for w in range(1, max(abs(x).bit_length(), abs(y).bit_length()) + 1)
        if (abs(x) & ((1 << w) - 1), abs(y) & ((1 << w) - 1)) == child
    ]


def populate(cache: k.MemoCache, pairs: list[tuple[int, int]], *, direct: bool = False) -> None:
    """Seed exact products with the engine's own work accounting."""
    for x, y in pairs:
        if direct:
            cache.insert(x, y, x * y, 1)
        else:
            k.adaptive_multiply_iterative(x, y, cache)
    cache.reset_metrics()
    if isinstance(cache, FifoCache):
        cache.visits.clear()
        cache.evictions = 0
        cache.peak = len(cache)


def audit_cases(
    bits: int, seed: int, capacity: int
) -> list[tuple[str, int, int, list[tuple[int, int]]]]:
    """Build exact, nonroot, asymmetric and saturated-cache cases."""
    x, y, _ = trap_case(bits, 1, seed)
    midpoint = (
        (bits + k.number_base_bit_shift - 1) // k.number_base_bit_shift // 2
    ) * k.number_base_bit_shift
    mask = (1 << midpoint) - 1
    block = (x & mask, y & mask)
    cases = [
        ("cold", x, y, []),
        ("warm-exact-signed", -x, y, [(x, y)]),
        ("warm-nonroot-signed", x, -y, [block]),
    ]
    for ratio in (2, 4):
        a, b, part = trap_case(bits, ratio, seed + ratio)
        cases.append((f"warm-{ratio}to1-trap", -a, b, [part]))
    rng = random.Random(seed + 9000)

    # Distinct limb-aligned widths exercise the shortlist even at full capacity.
    def unrelated_pair(index: int) -> tuple[int, int]:
        width = (1 + index % 7) * (bits // 8)
        top = 1 << (width - 1)
        return rng.getrandbits(width) | top, rng.getrandbits(width) | top

    unrelated = [unrelated_pair(i) for i in range(capacity)]
    cases.append(("partial-unrelated", x, y, unrelated[: capacity // 2]))
    cases.append(("saturated-unrelated", x, y, unrelated))
    return cases


def engine_call(name: str, x: int, y: int, cutoff: int, cache: k.MemoCache) -> int:
    """Call a public multiplication API."""
    if name == "native":
        return x * y
    if name == "fixed":
        return k.karatsuba_multiply_iterative(x, y, cutoff_bits=cutoff)
    if name == "toom":
        return k.toom3_multiply_iterative(x, y, cutoff_bits=cutoff)
    if name == "adaptive":
        return k.adaptive_multiply_iterative(x, y, cache)
    raise ValueError(name)


def run_case(  # noqa: PLR0913, PLR0917
    name: str,
    x: int,
    y: int,
    pairs: list[tuple[int, int]],
    cutoff: int,
    capacity: int,
    runs: int,
    *,
    saturated: bool = False,
) -> dict[str, Any]:
    """Time fresh seed states and collect independent instrumentation."""
    samples = []
    setup = []
    for _ in range(runs):
        cache = FifoCache(cutoff, capacity) if saturated else k.MemoCache(cutoff_bits=cutoff)
        start = time.perf_counter_ns()
        populate(cache, pairs, direct=saturated)
        setup.append(time.perf_counter_ns() - start)
        start = time.perf_counter_ns()
        product = engine_call(name, x, y, cutoff, cache)
        samples.append(time.perf_counter_ns() - start)
        if product != x * y:
            raise AssertionError((name, x.bit_length(), y.bit_length()))
    cache = FifoCache(cutoff, capacity if saturated else 1_000_000)
    populate(cache, pairs, direct=saturated)
    before = len(cache)
    widths = sorted(
        {entry.operand_bits_x for _, entry in cache.entries_snapshot()}
        | {entry.operand_bits_y for _, entry in cache.entries_snapshot()}
    )
    cache.trace = True
    stats = k.HybridMultiplicationStats()
    product = (
        k.adaptive_multiply_iterative(x, y, cache, stats)
        if name == "adaptive"
        else engine_call(name, x, y, cutoff, cache)
    )
    assert product == x * y
    split_counts = getattr(stats, "split_counts", {})
    root_split = next(iter(split_counts), None)
    observed = root_widths(x, y, cache.visits)
    if root_split is not None:
        # The first *probe* only captures the low child when that child is admitted.
        mask = (1 << root_split[1]) - 1
        low_bits = min((abs(x) & mask).bit_length(), (abs(y) & mask).bit_length())
        if low_bits >= getattr(cache, "min_cache_bits", 0):
            assert root_split[1] in observed
        else:
            observed = []
    if saturated:
        assert before == len(pairs)
        assert cache.peak <= capacity
        assert not cache.exec_hits
        assert not cache.plan_hits
    return {
        "samples_ns": samples,
        "median_ns": statistics.median(samples),
        "setup_ns": setup,
        "initial_cache_size": before,
        "final_cache_size": len(cache),
        "peak_cache_size": cache.peak,
        "capacity": capacity if saturated else None,
        "live_widths": widths,
        "final_live_widths": sorted(
            {entry.operand_bits_x for _, entry in cache.entries_snapshot()}
            | {entry.operand_bits_y for _, entry in cache.entries_snapshot()}
        ),
        "exec_probes": cache.exec_probes,
        "exec_hits": cache.exec_hits,
        "plan_probes": cache.plan_probes,
        "plan_hits": cache.plan_hits,
        "evictions": cache.evictions,
        "root_widths": observed,
        "root_split": root_split,
    }


def main() -> None:
    """Run the audit and write its raw timing and instrumentation records."""
    parser = argparse.ArgumentParser()
    parser.add_argument("--revision", required=True)
    parser.add_argument("--output", required=True)
    parser.add_argument("--bits", nargs="+", type=int, default=[1024, 2048, 4096])
    parser.add_argument("--cutoffs", nargs="+", type=int, default=[128, 1024])
    parser.add_argument("--seeds", nargs="+", type=int, default=[42, 84, 123, 1001, 1002])
    parser.add_argument("--capacity", type=int, default=64)
    parser.add_argument("--runs", type=int, default=5)
    args = parser.parse_args()
    rows = []
    for cutoff in args.cutoffs:
        for bits in args.bits:
            for seed in args.seeds:
                for label, x, y, pairs in audit_cases(bits, seed, args.capacity):
                    for name in ("native", "fixed", "toom", "adaptive"):
                        row = run_case(
                            name,
                            x,
                            y,
                            pairs,
                            cutoff,
                            args.capacity,
                            args.runs,
                            saturated=label in {"saturated-unrelated", "partial-unrelated"},
                        )
                        row.update(
                            {
                                "cutoff": cutoff,
                                "bits": bits,
                                "seed": seed,
                                "case": label,
                                "engine": name,
                            }
                        )
                        rows.append(row)
    Path(args.output).write_text(
        json.dumps({"revision": args.revision, "rows": rows}, indent=2), encoding="utf-8"
    )


if __name__ == "__main__":
    main()
