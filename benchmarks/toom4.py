"""Experimental Toom-4 and reproducible benchmark against existing algorithms."""

from __future__ import annotations

import argparse
import json
import math
import platform
import random
import statistics
import time
from fractions import Fraction
from pathlib import Path
from typing import TYPE_CHECKING

from karatsuba import karatsuba_multiply_iterative, toom3_multiply_iterative

if TYPE_CHECKING:
    from collections.abc import Callable

_POINTS = (1, -1, 2, -2, 3)


def _inverse() -> tuple[tuple[Fraction, ...], ...]:
    rows = [
        [Fraction(point**power) for power in range(1, 6)]
        + [Fraction(int(i == j)) for j in range(5)]
        for i, point in enumerate(_POINTS)
    ]
    for col in range(5):
        pivot = next(row for row in range(col, 5) if rows[row][col])
        rows[col], rows[pivot] = rows[pivot], rows[col]
        divisor = rows[col][col]
        rows[col] = [value / divisor for value in rows[col]]
        for row in range(5):
            if row != col:
                factor = rows[row][col]
                rows[row] = [a - factor * b for a, b in zip(rows[row], rows[col], strict=True)]
    return tuple(tuple(row[5:]) for row in rows)


def _integer_rows() -> tuple[tuple[tuple[int, ...], int], ...]:
    result = []
    for row in _inverse():
        denominator = math.lcm(*(value.denominator for value in row))
        result.append(
            (
                tuple(value.numerator * (denominator // value.denominator) for value in row),
                denominator,
            )
        )
    return tuple(result)


_INTEGER_ROWS = _integer_rows()


def interpolate(values: tuple[int, ...]) -> tuple[int, ...]:
    """Recover polynomial coefficients from products at 0, ±1, ±2, 3 and infinity."""
    if len(values) != 7:
        message = "expected seven products"
        raise ValueError(message)
    low, *middle, high = values
    adjusted = [v - low - high * point**6 for point, v in zip(_POINTS, middle, strict=True)]
    coefficients = []
    for row, denominator in _INTEGER_ROWS:
        value, remainder = divmod(
            sum(factor * term for factor, term in zip(row, adjusted, strict=True)), denominator
        )
        if remainder:
            message = "interpolation is not integral"
            raise ValueError(message)
        coefficients.append(value)
    return (low, *coefficients, high)


def toom4(
    x: int,
    y: int,
    cutoff: int = 1024,
    cache: dict[tuple[int, int], int] | None = None,
    timings: dict[str, int] | None = None,
) -> int:
    """Multiply signed integers with a seven-product Toom-4 recursion."""
    if x < 0 or y < 0:
        return (-1 if (x < 0) != (y < 0) else 1) * toom4(abs(x), abs(y), cutoff, cache, timings)
    key = (x, y) if x <= y else (y, x)
    if cache is not None and key in cache:
        if timings is not None:
            timings["hits"] += 1
        return cache[key]
    if min(x.bit_length(), y.bit_length()) <= max(cutoff, 8):
        return x * y
    shift = (max(x.bit_length(), y.bit_length()) + 3) // 4
    mask = (1 << shift) - 1
    started = time.perf_counter_ns() if timings is not None else 0
    a = tuple((x >> (shift * i)) & mask for i in range(4))
    b = tuple((y >> (shift * i)) & mask for i in range(4))

    def evaluate(parts: tuple[int, ...], point: int) -> int:
        return ((parts[3] * point + parts[2]) * point + parts[1]) * point + parts[0]

    pairs = [
        (a[0], b[0]),
        *((evaluate(a, point), evaluate(b, point)) for point in _POINTS),
        (a[3], b[3]),
    ]
    if timings is not None:
        timings["evaluation_ns"] += time.perf_counter_ns() - started
        timings["nodes"] += 1
        timings["max_child_bits"] = max(
            timings["max_child_bits"],
            *(max(abs(u).bit_length(), abs(v).bit_length()) for u, v in pairs),
        )
    products = tuple(toom4(u, v, cutoff, cache, timings) for u, v in pairs)
    started = time.perf_counter_ns() if timings is not None else 0
    coefficients = interpolate(products)
    result = sum(value << (shift * i) for i, value in enumerate(coefficients))
    if timings is not None:
        timings["interpolation_ns"] += time.perf_counter_ns() - started
    if cache is not None:
        cache[key] = result
    return result


def main() -> None:
    """Run paired samples and emit raw measurements and diagnostic counts."""
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--sizes", type=int, nargs="+", default=[4096, 8192, 16384, 32768, 65536, 131072]
    )
    parser.add_argument("--repeats", type=int, default=5)
    parser.add_argument("--seed", type=int, default=6941)
    parser.add_argument("--cutoff", type=int, default=1024)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    rng = random.Random(args.seed)
    results = []
    for bits in args.sizes:
        x, y = (rng.getrandbits(bits) | (1 << (bits - 1)) for _ in range(2))
        shift = (bits + 3) // 4
        mask = (1 << shift) - 1
        pair = (x & mask, y & mask)
        key = tuple(sorted(pair))
        warm_seed = {key: pair[0] * pair[1]}
        warm_caches = [warm_seed.copy() for _ in range(args.repeats)]
        algorithms: dict[str, Callable[[], int]] = {
            "native": lambda: x * y,  # noqa: B023
            "karatsuba": lambda: karatsuba_multiply_iterative(x, y, cutoff_bits=args.cutoff),  # noqa: B023
            "toom3": lambda: toom3_multiply_iterative(x, y, cutoff_bits=args.cutoff),  # noqa: B023
            "toom4-fixed": lambda: toom4(x, y, args.cutoff),  # noqa: B023
            "toom4-cold": lambda: toom4(x, y, args.cutoff, {}),  # noqa: B023
            "toom4-warm": lambda: toom4(x, y, args.cutoff, warm_caches[repeat]),  # noqa: B023
        }
        samples: dict[str, list[int]] = {name: [] for name in algorithms}
        for repeat in range(args.repeats):
            names = list(algorithms)
            names = names[repeat % len(names) :] + names[: repeat % len(names)]
            for name in names:
                start = time.perf_counter_ns()
                result = algorithms[name]()
                samples[name].append(time.perf_counter_ns() - start)
                if result != x * y:
                    raise ArithmeticError(name)

        def make_metrics() -> dict[str, int]:
            return {
                "evaluation_ns": 0,
                "interpolation_ns": 0,
                "nodes": 0,
                "max_child_bits": 0,
                "hits": 0,
            }

        cold_metrics, warm_metrics = make_metrics(), make_metrics()
        toom4(x, y, args.cutoff, {}, cold_metrics)
        toom4(x, y, args.cutoff, warm_seed.copy(), warm_metrics)
        ax = tuple((x >> (shift * i)) & mask for i in range(4))
        ay = tuple((y >> (shift * i)) & mask for i in range(4))

        def evaluate(parts: tuple[int, ...], point: int) -> int:
            return ((parts[3] * point + parts[2]) * point + parts[1]) * point + parts[0]

        top_pairs = [
            (ax[0], ay[0]),
            *((evaluate(ax, p), evaluate(ay, p)) for p in _POINTS),
            (ax[3], ay[3]),
        ]
        child_bits = [(abs(u).bit_length(), abs(v).bit_length()) for u, v in top_pairs]
        results.append(
            {
                "bits": bits,
                "samples_ns": samples,
                "medians_ns": {name: statistics.median(values) for name, values in samples.items()},
                "diagnostics": {"cold": cold_metrics, "warm": warm_metrics},
                "top_child_operand_bits": child_bits,
                "warm_seed": "low 1/4 child product",
            }
        )
    args.output.write_text(
        json.dumps(
            {
                "python": platform.python_version(),
                "platform": platform.platform(),
                "seed": args.seed,
                "cutoff": args.cutoff,
                "repeats": args.repeats,
                "results": results,
            },
            indent=2,
        )
        + "\n"
    )


if __name__ == "__main__":
    main()
