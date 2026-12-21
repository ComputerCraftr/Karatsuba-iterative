"""Isolated cache and dispatch experiments. Production code never imports this module."""

import argparse
import json
import random
from pathlib import Path
from statistics import median
from time import perf_counter_ns

from karatsuba import (
    MemoCache,
    MemoEntry,
    PlannerCacheSynopsis,
    adaptive_multiply_iterative,
    karatsuba_multiply_iterative,
    toom3_multiply_iterative,
)

# A suppressed insert has no consumer in the iterative engine. Returning a sentinel
# avoids allocating an entry and isolates the cost of the call and probes.
_SKIPPED = MemoEntry(0, 0, 0, 0)
_NATIVE_LIMIT = 8192
_MIN_SPLIT = 2


class AdmissionCache(MemoCache):
    """Change only admission. Keep all reads, including misses, enabled."""

    def __init__(self, cutoff: int, floor: int | None) -> None:
        """Use None for read-only and zero for the unrestricted control."""
        super().__init__(cutoff, min_cache_bits=0)
        self.floor = floor

    def insert(self, x: int, y: int, product: int, recompute_work: int) -> MemoEntry:
        """Admit when both operand magnitudes meet the floor."""
        if self.floor is None or x.bit_length() < self.floor or y.bit_length() < self.floor:
            return _SKIPPED
        return super().insert(x, y, product, recompute_work)


def gated(x: int, y: int, cache: MemoCache, *, native: bool) -> int:
    """Bypass only for an empty cache. Keep a cheap root for exact repeats."""
    size = max(x.bit_length(), y.bit_length())
    if len(cache) or size <= cache.cutoff_bits:
        return adaptive_multiply_iterative(x, y, cache)
    value = (
        x * y
        if native and size <= _NATIVE_LIMIT
        else karatsuba_multiply_iterative(x, y, cutoff_bits=cache.cutoff_bits)
    )
    cache.insert(x, y, value, ((x.bit_length() + 15) // 16) * ((y.bit_length() + 15) // 16))
    return value


def sliced(x: int, y: int, cache: MemoCache) -> int:
    """Split the longer operand first at the shorter operand's limb width."""
    a, b = sorted((abs(x), abs(y)), reverse=True)
    width = (b.bit_length() + 15) // 16 * 16
    if not width or a.bit_length() < _MIN_SPLIT * width:
        return adaptive_multiply_iterative(x, y, cache)
    hit = cache.get(a, b)
    if hit is not None:
        return -hit.product if (x < 0) != (y < 0) else hit.product
    mask = (1 << width) - 1
    total = work = 0
    for offset in range(0, a.bit_length(), width):
        part = (a >> offset) & mask
        total += adaptive_multiply_iterative(part, b, cache) << offset
        child = cache.peek(part, b)
        if child is not None:
            work += child.recompute_work
    cache.insert(a, b, total, work)
    return -total if (x < 0) != (y < 0) else total


def evaluate(  # noqa: PLR0911 -- one branch per measured policy
    name: str, x: int, y: int, cache: MemoCache, hints: PlannerCacheSynopsis
) -> int:
    """Change one policy at a time."""
    if name == "fixed":
        return karatsuba_multiply_iterative(x, y, cutoff_bits=cache.cutoff_bits)
    if name == "toom3":
        return toom3_multiply_iterative(x, y, cutoff_bits=cache.cutoff_bits)
    if name == "native":
        return x * y
    if name.startswith("gate-"):
        return gated(x, y, cache, native=name == "gate-native")
    if name == "sliced":
        return sliced(x, y, cache)
    if name == "live":
        live = set(
            PlannerCacheSynopsis.build_from_cache(cache, max_widths=2 * len(cache)).valuable_widths
        )
        hints = PlannerCacheSynopsis(tuple(w for w in hints.valuable_widths if w in live))
    if name in {"stale", "live"}:
        return adaptive_multiply_iterative(x, y, cache, synopsis=hints)
    return adaptive_multiply_iterative(x, y, cache)


def prepare(name: str, cutoff: int, blocks: list[tuple[int, int]]) -> MemoCache:
    """Create an independent cache for one call."""
    floors = {"control": 0, "no-write": None, "floor": 2 * cutoff}
    cache = (
        AdmissionCache(cutoff, floors[name])
        if name in floors
        else MemoCache(cutoff, enabled=name != "disabled")
    )
    for u, v in blocks:
        cache.insert(u, v, u * v, ((u.bit_length() + 15) // 16) * ((v.bit_length() + 15) // 16))
    cache.reset_metrics()
    return cache


def workloads(bits: int, seed: int) -> list[tuple[str, int, int, list[tuple[int, int]], list[str]]]:
    """Keep signed and swapped cases reproducible."""
    rng = random.Random(seed)
    a, b = (rng.getrandbits(bits) | (1 << (bits - 1)) for _ in range(2))
    mask = (1 << (bits // 2)) - 1
    block = (a & mask, b & mask)
    modes = [
        "adaptive",
        "control",
        "no-write",
        "disabled",
        "floor",
        "gate-fixed",
        "gate-native",
        "fixed",
        "toom3",
        "native",
    ]
    unrelated = [(rng.getrandbits(bits // 2), rng.getrandbits(bits // 2)) for _ in range(64)]
    cases = [
        ("cold", -a, b, [], modes),
        ("warm-half", -a, b, [block], ["adaptive", "gate-fixed", "gate-native", "stale", "live"]),
        ("unrelated", -a, b, unrelated, ["adaptive", "stale", "live"]),
    ]
    for ratio in (2, 4):
        short = bits // ratio
        small = b >> (bits - short)
        chunk = (a & ((1 << short) - 1), small)
        lure = (1 << (short * 3 // 8)) - 1
        for label, pairs in (
            ("cold", []),
            ("whole", [chunk]),
            ("lure", [(a & lure, small & lure)]),
        ):
            cases.append(
                (f"{label}-{ratio}to1", -small, a, pairs, ["adaptive", "sliced", "fixed", "native"])
            )
    return cases


def measure(bits: int, cutoff: int, seed: int, repeats: int) -> list[dict[str, object]]:
    """Rotate execution order and keep setup and correctness checks outside timing."""
    rows = []
    # Three expired widths precede the live half-width in a stale batch synopsis.
    hints = PlannerCacheSynopsis((bits // 8, bits // 4, 3 * bits // 8, bits // 2))
    for label, x, y, blocks, names in workloads(bits, seed):
        samples: dict[str, list[int]] = {name: [] for name in names}
        counters = {}
        for trial in range(repeats + 1):
            offset = trial % len(names)
            for name in names[offset:] + names[:offset]:
                cache = prepare(name, cutoff, blocks)
                start = perf_counter_ns()
                product = evaluate(name, x, y, cache, hints)
                elapsed = perf_counter_ns() - start
                assert product == x * y
                if trial:
                    samples[name].append(elapsed)
                else:
                    counters[name] = {
                        "entries": len(cache),
                        "probes": cache.exec_probes,
                        "hits": cache.exec_hits,
                        "planning": cache.plan_probes,
                        "plan_hits": cache.plan_hits,
                    }
        rows.append(
            {
                "bits": bits,
                "cutoff": cutoff,
                "seed": seed,
                "case": label,
                "samples_ns": samples,
                "counts": counters,
                "median_ns": {k: median(v) for k, v in samples.items()},
            }
        )
    return rows


def main() -> None:
    """Write paired ablations and their counters."""
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--runs", type=int, default=9)
    args = parser.parse_args()
    rows = [
        row
        for cutoff in (128, 1024)
        for bits in (2048, 4096, 8192, 16384)
        for seed in (71, 83, 101)
        for row in measure(bits, cutoff, seed, args.runs)
    ]
    args.output.write_text(json.dumps(rows) + "\n")


if __name__ == "__main__":
    main()
