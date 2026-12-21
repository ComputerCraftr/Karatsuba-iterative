"""Compare recursive and iterative public paths on signed two-call workloads."""

from __future__ import annotations

import argparse
import json
import operator
import platform
import random
import sys
import time
from dataclasses import asdict
from pathlib import Path
from typing import TYPE_CHECKING, Any

import karatsuba as k
from benchmarks.compare import portable_command
from benchmarks.cross_call import ProofCache
from benchmarks.matched_cases import cases
from benchmarks.matched_exact import Counts
from benchmarks.matched_exact import multiply as matched
from karatsuba import (
    HybridMultiplicationStats,
    MemoCache,
    adaptive_multiply_iterative,
    adaptive_multiply_recursive,
)

if TYPE_CHECKING:
    from benchmarks.cross_call import Case


ARMS = ("recursive", "iterative", "fixed", "native", "matched")


def proof(case: Case, cutoff: int, arm: str) -> dict[str, Any]:
    """Compare stats and no-stats cache metadata and collect first-call hit provenance."""
    cache = ProofCache(cutoff)
    baseline = ProofCache(cutoff)
    records = []
    for phase, pair in enumerate((case.first, case.second), start=1):
        cache.phase = baseline.phase = phase
        stats = HybridMultiplicationStats()
        counts = Counts()
        if arm == "recursive":
            fn = adaptive_multiply_recursive
            result = fn(*pair, cache, stats)
            without = fn(*pair, baseline)
        elif arm == "iterative":
            fn = adaptive_multiply_iterative
            result = fn(*pair, cache, stats)
            without = fn(*pair, baseline)
        elif arm == "matched":
            result = matched(*pair, cache, tree="mixed", reads=True, writes=True, counts=counts)
            without = matched(*pair, baseline, tree="mixed", reads=True, writes=True)
        elif arm == "fixed":
            result = k.karatsuba_multiply_iterative(*pair, cutoff_bits=cutoff, stats=stats)
            without = k.karatsuba_multiply_iterative(*pair, cutoff_bits=cutoff)
        else:
            result = without = operator.mul(*pair)
        assert result == without == pair[0] * pair[1]
        assert cache.entries_snapshot() == baseline.entries_snapshot()
        assert cache.total_retained_bytes == baseline.total_retained_bytes
        assert (cache.exec_probes, cache.exec_hits, cache.plan_probes, cache.plan_hits) == (
            baseline.exec_probes,
            baseline.exec_hits,
            baseline.plan_probes,
            baseline.plan_hits,
        )
        public = asdict(stats)
        public["split_counts"] = [[*key, value] for key, value in stats.split_counts.items()]
        records.append(
            {
                "public_stats": public,
                "matched_counts": asdict(counts),
                "retained_bytes": cache.total_retained_bytes,
                "entries": len(cache),
                "exec_probes": cache.exec_probes,
                "exec_hits": cache.exec_hits,
                "plan_probes": cache.plan_probes,
                "plan_hits": cache.plan_hits,
            }
        )
    assert baseline.credited <= baseline.first_keys
    assert baseline.plan_credited <= baseline.first_keys
    return {
        "calls": records,
        "metadata_equal": True,
        "first_keys": [list(key) for key in sorted(baseline.first_keys)],
        "execution_keys": [list(key) for key in sorted(baseline.credited)],
        "plan_keys": [list(key) for key in sorted(baseline.plan_credited)],
        "target_execution_hit": case.target in baseline.credited,
        "target_plan_hit": case.target in baseline.plan_credited,
    }


def run_case(case: Case, cutoff: int, seed: int, trials: int, *, reverse: bool) -> dict[str, Any]:
    """Run five direct-call arms in balanced, deterministically rotated order."""
    recursive, iterative = adaptive_multiply_recursive, adaptive_multiply_iterative
    records: dict[str, list[dict[str, int | float]]] = {arm: [] for arm in ARMS}
    order = list(ARMS)
    random.Random(seed).shuffle(order)
    if reverse:
        order.reverse()
    for trial in range(trials):
        rotation = trial % len(order)
        current: dict[str, dict[str, int | float]] = {}
        for arm in order[rotation:] + order[:rotation]:
            cache = MemoCache(cutoff_bits=cutoff)
            if arm == "recursive":
                start = time.perf_counter_ns()
                first = recursive(*case.first, cache)
                middle = time.perf_counter_ns()
                second = recursive(*case.second, cache)
                end = time.perf_counter_ns()
            elif arm == "iterative":
                start = time.perf_counter_ns()
                first = iterative(*case.first, cache)
                middle = time.perf_counter_ns()
                second = iterative(*case.second, cache)
                end = time.perf_counter_ns()
            elif arm == "fixed":
                start = time.perf_counter_ns()
                first = k.karatsuba_multiply_iterative(*case.first, cutoff_bits=cutoff)
                middle = time.perf_counter_ns()
                second = k.karatsuba_multiply_iterative(*case.second, cutoff_bits=cutoff)
                end = time.perf_counter_ns()
            elif arm == "native":
                start = time.perf_counter_ns()
                first = operator.mul(*case.first)
                middle = time.perf_counter_ns()
                second = operator.mul(*case.second)
                end = time.perf_counter_ns()
            else:
                start = time.perf_counter_ns()
                first = matched(*case.first, cache, tree="mixed", reads=True, writes=True)
                middle = time.perf_counter_ns()
                second = matched(*case.second, cache, tree="mixed", reads=True, writes=True)
                end = time.perf_counter_ns()
            assert first == case.first[0] * case.first[1]
            assert second == case.second[0] * case.second[1]
            current[arm] = {
                "call1_ns": middle - start,
                "call2_ns": end - middle,
                "total_ns": end - start,
            }
        for arm in ARMS:
            current[arm]["total_vs_iterative"] = (
                current[arm]["total_ns"] / current["iterative"]["total_ns"]
            )
            records[arm].append(current[arm])
    return {
        "label": case.label,
        "cutoff": cutoff,
        "seed": seed,
        "first_bits": [abs(v).bit_length() for v in case.first],
        "second_bits": [abs(v).bit_length() for v in case.second],
        "target": list(case.target) if case.target is not None else None,
        "samples": records,
        "proof": {arm: proof(case, cutoff, arm) for arm in ARMS},
    }


def main() -> None:
    """Write results as portable JSON without overwriting an existing receipt."""
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", required=True)
    parser.add_argument("--revision", required=True)
    parser.add_argument("--seeds", type=int, nargs="+", required=True)
    parser.add_argument("--trials", type=int, required=True)
    parser.add_argument("--reverse", action="store_true")
    args = parser.parse_args()
    if not __debug__:
        message = "Assertions must be enabled"
        raise RuntimeError(message)
    path = Path(args.output)
    if path.exists():
        raise FileExistsError(path)
    command = ["python", "-m", "benchmarks.lean_adaptive", *portable_command(sys.argv)[1:]]
    rows = [
        run_case(case, cutoff, seed, args.trials, reverse=args.reverse)
        for bits in (2048, 4096, 8192)
        for cutoff in (128, 1024)
        for seed in args.seeds
        for case in cases(bits, seed)
    ]
    path.write_text(
        json.dumps(
            {
                "revision": args.revision,
                "baseline_revision": "851d768",
                "python": sys.version,
                "platform": platform.platform(),
                "command": command,
                "rows": rows,
            },
            indent=2,
        ),
        encoding="utf-8",
    )


if __name__ == "__main__":
    main()
