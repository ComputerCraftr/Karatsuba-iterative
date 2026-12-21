"""Run matched-tree two-call controls with independent proof measurements."""

from __future__ import annotations

import argparse
import json
import platform
import random
import sys
import time
from dataclasses import asdict
from pathlib import Path
from typing import TYPE_CHECKING, Any

from benchmarks.compare import portable_command
from benchmarks.cross_call import ProofCache
from benchmarks.matched_cases import cases
from benchmarks.matched_exact import ARMS, Counts, execute
from karatsuba import HybridMultiplicationStats, MemoCache

if TYPE_CHECKING:
    from benchmarks.cross_call import Case


def proof(case: Case, cutoff: int, arm: str) -> dict[str, Any]:
    """Observe actual call-one keys, split work and call-two credited hits."""
    cache = ProofCache(cutoff)
    if arm == "public-disabled":
        cache.enabled = False
    outcomes = []
    for phase, pair in enumerate((case.first, case.second), start=1):
        cache.phase = phase
        cache.reset_metrics()
        counts = Counts()
        public = HybridMultiplicationStats()
        value = execute(arm, *pair, cache, second=phase == 2, counts=counts, public_stats=public)
        assert value == pair[0] * pair[1]
        public_data = asdict(public)
        public_data["split_counts"] = [[*key, value] for key, value in public.split_counts.items()]
        outcomes.append(
            {
                "matched_counts": asdict(counts),
                "public_counts": public_data,
                "exec_probes": cache.exec_probes,
                "exec_hits": cache.exec_hits,
                "plan_probes": cache.plan_probes,
                "plan_hits": cache.plan_hits,
                "retained_bytes": cache.total_retained_bytes,
                "entries": len(cache),
            }
        )
    assert cache.credited <= cache.first_keys
    assert cache.plan_credited <= cache.first_keys
    return {
        "calls": outcomes,
        "first_keys": [list(k) for k in sorted(cache.first_keys)],
        "execution_keys": [list(k) for k in sorted(cache.credited)],
        "plan_keys": [list(k) for k in sorted(cache.plan_credited)],
        "target_execution_hit": case.target in cache.credited,
        "target_plan_hit": case.target in cache.plan_credited,
    }


def run_case(case: Case, cutoff: int, seed: int, trials: int, *, reverse: bool) -> dict[str, Any]:
    """Time each arm with its own empty cache in a rotated paired order."""
    records: dict[str, list[dict[str, float | int]]] = {arm: [] for arm in ARMS}
    order = list(ARMS)
    random.Random(seed).shuffle(order)
    if reverse:
        order.reverse()
    for trial in range(trials):
        rotation = trial % len(order)
        current: dict[str, dict[str, float | int]] = {}
        for arm in order[rotation:] + order[:rotation]:
            cache = MemoCache(cutoff_bits=cutoff, enabled=arm != "public-disabled")
            start = time.perf_counter_ns()
            first = execute(arm, *case.first, cache, second=False)
            middle = time.perf_counter_ns()
            second = execute(arm, *case.second, cache, second=True)
            end = time.perf_counter_ns()
            assert first == case.first[0] * case.first[1]
            assert second == case.second[0] * case.second[1]
            current[arm] = {
                "call1_ns": middle - start,
                "call2_ns": end - middle,
                "total_ns": end - start,
            }
        for arm in ARMS:
            current[arm]["total_vs_public_mixed"] = (
                current[arm]["total_ns"] / current["public-mixed"]["total_ns"]
            )
            records[arm].append(current[arm])
    return {
        "label": case.label,
        "cutoff": cutoff,
        "seed": seed,
        "first_bits": [abs(v).bit_length() for v in case.first],
        "target": list(case.target) if case.target is not None else None,
        "samples": records,
        "proof": {arm: proof(case, cutoff, arm) for arm in ARMS},
    }


def main() -> None:
    """Write a portable JSON receipt without overwriting another run."""
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", required=True)
    parser.add_argument("--revision", required=True)
    parser.add_argument("--seeds", type=int, nargs="+", default=[17001, 17002, 17003])
    parser.add_argument("--trials", type=int, default=16)
    parser.add_argument("--reverse", action="store_true")
    args = parser.parse_args()
    if not __debug__:
        message = "Assertions must be enabled"
        raise RuntimeError(message)
    if args.trials < 1:
        parser.error("Use a positive trial count")
    path = Path(args.output)
    if path.exists():
        raise FileExistsError(path)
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
                "python": sys.version,
                "platform": platform.platform(),
                "command": [
                    "python",
                    "-m",
                    "benchmarks.matched_runner",
                    *portable_command(sys.argv)[1:],
                ],
                "rows": rows,
            },
            indent=2,
        ),
        encoding="utf-8",
    )


if __name__ == "__main__":
    main()
