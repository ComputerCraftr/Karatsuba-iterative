# Copyright (c) 2021-2026 John "ComputerCraftr" Studnicka
"""Compare factor product strategies and factorization verification paths as CSV."""

from __future__ import annotations

import argparse
import csv
import math
import random
import sys
import time
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Callable

from karatsuba.buckets import FactorBuckets
from karatsuba.factors import product, verify_factorization

COUNTS = (16, 128, 512, 4096, 16384)


def factors(count: int, distribution: str) -> list[int]:
    """Build deterministic C++-matching, skewed or repeated small factors."""
    if distribution == "uniform":
        return [0x80000001 | ((i * 2654435761 + 12345) & 0xFFFFFFFF) for i in range(count)]
    if distribution == "skewed":
        return [
            ((1 << 127) | (2 * i + 1)) if i % 16 == 0 else (3 + 2 * (i % 7)) for i in range(count)
        ]
    if distribution == "repeated":
        return [3 + 2 * (i % 8) for i in range(count)]
    raise ValueError(distribution)


def elapsed(call: Callable[[], int | bool]) -> tuple[int | bool, int]:
    """Measure one operation and return its result and raw elapsed time."""
    start = time.perf_counter_ns()
    result = call()
    return result, time.perf_counter_ns() - start


def verify_cases(values: list[int]) -> dict[str, tuple[int, list[tuple[int, int]], bool]]:
    """Construct positive and signed inputs for distinct verification stages."""
    values = list(values)
    n = math.prod(values)
    if n.bit_length() <= 65:
        extra = (1 << 64) + 1
        values.append(extra)
        n *= extra
    terms = [(value, 1) for value in values]
    upper = sum(value.bit_length() for value in values)
    low_mismatch = n + 2 if (n + 2).bit_length() == n.bit_length() else n - 2
    full_mismatch = (
        n + (1 << 64) if (n + (1 << 64)).bit_length() == n.bit_length() else n - (1 << 64)
    )
    signed = [(-values[0], 1), *terms[1:]]
    assert (full_mismatch & ((1 << 64) - 1)) == (n & ((1 << 64) - 1))
    assert full_mismatch.bit_length() == n.bit_length()
    return {
        "valid-full-tree": (n, terms, True),
        "bit-envelope-reject": ((1 << (upper + 1)) | 1, terms, False),
        "low64-reject": (low_mismatch, terms, False),
        "same-low64-full-tree-reject": (full_mismatch, terms, False),
        "signed-valid": (-n, signed, True),
        "signed-invalid": (n, signed, False),
    }


def main() -> None:  # noqa: C901, PLR0912
    """Print balanced, weighted, packed and verification samples in rotated order."""
    parser = argparse.ArgumentParser()
    parser.add_argument("--counts", type=int, nargs="+", default=list(COUNTS))
    parser.add_argument("--trials", type=int, default=7)
    parser.add_argument("--reverse", action="store_true")
    args = parser.parse_args()
    writer = csv.writer(sys.stdout, lineterminator="\n")
    writer.writerow(("kind", "distribution", "count", "trial", "arm", "ns", "hits"))
    for count in args.counts:
        if count < 1:
            raise ValueError(count)
        for distribution in ("uniform", "skewed", "repeated"):
            values = factors(count, distribution)
            expected = math.prod(values)
            shuffled = values.copy()
            random.Random(17001).shuffle(shuffled)
            for trial in range(args.trials):
                buckets = FactorBuckets()
                assert buckets.product(values) == expected
                before = buckets.hits
                order = ["math", "balanced", "weighted", "packed32", "packed64", "bucket-warm"]
                if args.reverse:
                    order.reverse()
                shift = trial % len(order)
                for arm in order[shift:] + order[:shift]:
                    if arm == "math":
                        result, duration = elapsed(lambda: math.prod(shuffled))  # noqa: B023
                    elif arm == "bucket-warm":
                        result, duration = elapsed(lambda: buckets.product(shuffled))  # noqa: B023
                    elif arm.startswith("packed"):
                        width = int(arm.removeprefix("packed"))
                        result, duration = elapsed(
                            lambda: product(shuffled, strategy="packed", pack_bits=width)  # noqa: B023
                        )
                    else:
                        result, duration = elapsed(lambda: product(shuffled, strategy=arm))  # noqa: B023
                    assert result == expected
                    hits = buckets.hits - before if arm == "bucket-warm" else 0
                    writer.writerow(("product", distribution, count, trial, arm, duration, hits))
            scenarios = verify_cases(values)
            for trial in range(args.trials):
                order = list(scenarios)
                if args.reverse:
                    order.reverse()
                shift = trial % len(order)
                for arm in order[shift:] + order[:shift]:
                    n, terms, expected_valid = scenarios[arm]
                    result, duration = elapsed(lambda: verify_factorization(n, terms))  # noqa: B023
                    assert result is expected_valid
                    writer.writerow(("verify", distribution, count, trial, arm, duration, 0))


if __name__ == "__main__":
    main()
