# Copyright (c) 2021-2026 John "ComputerCraftr" Studnicka
"""Measure exact bucket reuse across workload sizes and admission floors."""

import argparse
import json
import math
import random
import statistics
import time
from pathlib import Path
from typing import Any

from karatsuba.buckets import FactorBuckets
from karatsuba.factors import product


def run_case(  # noqa: PLR0913, PLR0917
    values: list[int],
    preload_values: list[int],
    scenario: str,
    floor: int,
    capacity: int,
    rounds: int,
) -> dict[str, Any]:
    """Record paired samples and counters with per-sample cache setup."""
    expected = math.prod(math.prod(values[i : i + 256]) for i in range(0, len(values), 256))
    bucket_times: list[int] = []
    baseline_times: list[int] = []
    counters = []
    initial = []
    for trial in range(rounds):
        cache = FactorBuckets(capacity=capacity, max_bits=16, bucket_bits=8, min_work=floor)
        if scenario in {"warm", "permuted", "small_large", "unrelated", "saturated"}:
            preload = [v + 1 for v in values] if scenario == "unrelated" else preload_values
            if scenario == "small_large":
                preload = [v for v in values if v.bit_length() <= 16]
            cache.product(preload)
            if scenario == "saturated":
                for j in range(capacity + 1):
                    factor = 512 * (j + 1) + 3
                    cache.product([factor] * max(len(values), -(-floor // factor.bit_length())))
                assert cache.entries == capacity
        initial.append(cache.entries)
        before = (cache.hits, cache.misses, cache.bypasses, cache.evictions)
        observed = baseline = 0
        for arm in (trial % 2, 1 - trial % 2):
            start = time.perf_counter_ns()
            if arm:
                observed = cache.product(values)
                bucket_times.append(time.perf_counter_ns() - start)
            else:
                baseline = product(values, strategy="balanced")
                baseline_times.append(time.perf_counter_ns() - start)
        if observed != expected or baseline != expected:
            msg = "incorrect result"
            raise ArithmeticError(msg)
        counters.append(
            [
                a - b
                for a, b in zip(
                    (cache.hits, cache.misses, cache.bypasses, cache.evictions), before, strict=True
                )
            ]
        )
    return {
        "scenario": scenario,
        "floor": floor,
        "capacity": capacity,
        "initial": initial,
        "count": len(values),
        "work": sum(
            abs(v).bit_length() for v in values if abs(v) != 1 and abs(v).bit_length() <= 16
        ),
        "bucket_ns": bucket_times,
        "baseline_ns": baseline_times,
        "counters": counters,
        "median_ratio": statistics.median(bucket_times) / statistics.median(baseline_times),
    }


def main() -> None:
    """Run the matrix and write raw samples as JSON."""
    parser = argparse.ArgumentParser()
    parser.add_argument("--runs", type=int, default=7)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.runs < 1:
        parser.error("--runs must be positive")
    rng = random.Random(241)
    results: list[dict[str, Any]] = []
    for count in (16, 128, 1024, 8192, 32768, 49152, 65536):
        original = [rng.randrange(2, 256) for _ in range(count)]
        for scenario in ("cold", "warm", "permuted", "small_large", "unrelated", "saturated"):
            values = list(original)
            if scenario == "permuted":
                rng.shuffle(values)
            if scenario == "small_large":
                values.append((1 << 4096) + 1)
            results.extend(
                run_case(values, original, scenario, floor, 2, args.runs)
                for floor in ((0, 1024, 8192) if count < 32768 else (0, 400000))
            )
    args.output.write_text(
        json.dumps({"seed": 241, "rounds": args.runs, "results": results}, indent=2)
    )


if __name__ == "__main__":
    main()
