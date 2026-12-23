"""Measure baseline and experimental lookahead in paired serial trials."""

from __future__ import annotations

import argparse
import csv
import random
from contextlib import nullcontext
from importlib import import_module
from pathlib import Path
from time import perf_counter_ns
from unittest.mock import patch

from benchmarks.lookahead import Lookahead
from karatsuba import MemoCache, adaptive_multiply_recursive
from karatsuba.runtime_cost_model import RuntimeCostProfile


def main() -> None:
    """Write raw paired timings and planner diagnostics as CSV."""
    parser = argparse.ArgumentParser()
    parser.add_argument("--profile", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--rounds", type=int, default=8)
    parser.add_argument("--seed", type=int, default=8912)
    args = parser.parse_args()
    if args.rounds < 1:
        parser.error("rounds must be positive")
    profile = RuntimeCostProfile.load(args.profile)
    if profile.engine != "recursive":
        parser.error("recursive profile required")
    rng = random.Random(args.seed)
    with args.output.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.writer(stream, lineterminator="\n")
        writer.writerow(
            (
                "bits",
                "workload",
                "round",
                "variant",
                "elapsed_ns",
                "nodes",
                "refreshes",
                "replan_ns",
            )
        )
        for bits in (1024, 1536, 2048, 4096):
            x, y = (rng.getrandbits(bits) | (1 << (bits - 1)) for _ in range(2))
            mask = (1 << (((bits + 47) // 48) * 16)) - 1
            block = (x & mask, y & mask)
            for workload in ("cold", "warm-low"):
                for iteration in range(args.rounds):
                    order = (
                        ("baseline", "lookahead")
                        if iteration % 2 == 0
                        else ("lookahead", "baseline")
                    )
                    for variant in order:
                        cache = MemoCache(cutoff_bits=profile.cutoff, min_cache_bits=profile.floor)
                        if workload == "warm-low":
                            a, b = block
                            cache.insert(a, b, a * b, 10000)
                        selector = Lookahead(savings_ns=profile.price)
                        context = (
                            patch.object(
                                import_module("karatsuba.adaptive_recursive"),
                                "choose_split",
                                selector,
                            )
                            if variant == "lookahead"
                            else nullcontext()
                        )
                        with context:
                            start = perf_counter_ns()
                            if variant == "lookahead":
                                selector.begin(cache)
                            product = adaptive_multiply_recursive(x, y, cache)
                            elapsed = perf_counter_ns() - start
                        if product != x * y:
                            raise ArithmeticError(bits)
                        writer.writerow(
                            (
                                bits,
                                workload,
                                iteration,
                                variant,
                                elapsed,
                                selector.nodes,
                                selector.refreshes,
                                selector.replan_ns,
                            )
                        )


if __name__ == "__main__":
    main()
