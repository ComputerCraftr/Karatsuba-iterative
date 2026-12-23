# Copyright (c) 2021-2026 John "ComputerCraftr" Studnicka
"""Compare bounded and unbounded caches as the hot operand set changes."""

from __future__ import annotations

import argparse
import csv
import random
import sys
import time
from pathlib import Path

from karatsuba import MemoCache, adaptive_multiply_iterative
from karatsuba.bounded_cache import BoundedMemoCache
from karatsuba.runtime_cost_model import RuntimeCostProfile


def main() -> None:
    """Write raw per-call CSV for repeated A then repeated B workloads."""
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--profile", type=Path, required=True, help="Calibrated iterative cost profile"
    )
    parser.add_argument("--max-bytes", type=int, default=65536)
    parser.add_argument("--seed", type=int, default=17001)
    parser.add_argument("--bits", type=int, default=1024)
    parser.add_argument("--pairs", type=int, default=16)
    parser.add_argument("--repetitions", type=int, default=4)
    parser.add_argument("--trials", type=int, default=7)
    parser.add_argument("--reverse", action="store_true")
    args = parser.parse_args()
    profile = RuntimeCostProfile.load(args.profile)
    if profile.engine != "iterative":
        message = "an iterative runtime profile is required"
        raise ValueError(message)
    rng = random.Random(args.seed)
    sets = [
        [(rng.getrandbits(args.bits), rng.getrandbits(args.bits)) for _ in range(args.pairs)]
        for _ in range(2)
    ]
    writer = csv.writer(sys.stdout, lineterminator="\n")
    writer.writerow(
        (
            "trial",
            "policy",
            "phase",
            "repetition",
            "pair",
            "ns",
            "exec_probes",
            "exec_hits",
            "plan_probes",
            "plan_hits",
            "retained_bytes",
            "charged_bytes",
            "evictions",
        )
    )
    for trial in range(args.trials):
        order = ["bounded", "unbounded"]
        if args.reverse != bool(trial % 2):
            order.reverse()
        for policy in order:
            if policy == "bounded":
                cache: MemoCache = BoundedMemoCache(
                    max_bytes=args.max_bytes,
                    cutoff_bits=profile.cutoff,
                    min_cache_bits=profile.floor,
                    estimator=profile.price_bits,
                )
            else:
                cache = MemoCache(cutoff_bits=profile.cutoff, min_cache_bits=profile.floor)
            for phase, pairs in zip(("A", "B"), sets, strict=True):
                for repeat in range(args.repetitions):
                    for pair_index, (x, y) in enumerate(pairs):
                        before_probes, before_hits = cache.exec_probes, cache.exec_hits
                        before_plan, before_plan_hits = cache.plan_probes, cache.plan_hits
                        start = time.perf_counter_ns()
                        result = adaptive_multiply_iterative(x, y, cache)
                        duration = time.perf_counter_ns() - start
                        assert result == x * y
                        writer.writerow(
                            (
                                trial,
                                policy,
                                phase,
                                repeat,
                                pair_index,
                                duration,
                                cache.exec_probes - before_probes,
                                cache.exec_hits - before_hits,
                                cache.plan_probes - before_plan,
                                cache.plan_hits - before_plan_hits,
                                cache.total_retained_bytes,
                                cache.charged_bytes if isinstance(cache, BoundedMemoCache) else "",
                                cache.evictions if isinstance(cache, BoundedMemoCache) else 0,
                            )
                        )


if __name__ == "__main__":
    main()
