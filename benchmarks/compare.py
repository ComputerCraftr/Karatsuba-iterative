"""Measure multiplication serially using the checkout on PYTHONPATH."""

from __future__ import annotations

import argparse
import json
import platform
import random
import statistics
import subprocess
import sys
import time
from pathlib import Path
from typing import TYPE_CHECKING, cast

if TYPE_CHECKING:
    from collections.abc import Callable

import karatsuba as k
from benchmarks import workload_generators as workloads

SIZES = (128, 256, 512, 1024, 1536, 2048, 4096, 8192)


def cases(bits: int, seed: int) -> list[tuple[str, int, int, list[tuple[int, int]]]]:
    """Build deterministic cold and warm operands."""
    rng = random.Random(seed)
    result: list[tuple[str, int, int, list[tuple[int, int]]]] = []
    for ratio in (1, 2, 4):
        result.append(  # noqa: PERF401
            (
                f"cold-{ratio}to1",
                rng.getrandbits(bits) | (1 << (bits - 1)),
                rng.getrandbits(bits // ratio) | (1 << (bits // ratio - 1)),
                [],
            )
        )
    repeated = workloads.generate_workload_b_exact_repeated_pair(1, bits, seed)[0]
    result.append(("warm-exact", *repeated, [repeated]))
    pairs = workloads.generate_workload_c_repeated_a_random_b(2, bits, seed)
    result.append(("warm-one-operand", *pairs[1], [pairs[0]]))
    pairs = workloads.generate_workload_d_aligned_low_subtree(2, bits, bits // 2, seed)
    mask = (1 << (bits // 2)) - 1
    block = (pairs[1][0] & mask, pairs[1][1] & mask)
    result.append(("warm-aligned-low", *pairs[1], [block]))
    for label, generator in (
        ("low", workloads.generate_workload_off_midpoint_lsb),
        ("high", workloads.generate_workload_off_midpoint_msb),
    ):
        block, pairs = generator(1, bits, bits // 3, seed)
        result.append((f"warm-off-{label}", *pairs[0], [block]))
    unrelated = workloads.generate_workload_a_independent_random(2, bits, seed + 99)
    result.append(("warm-no-match", *unrelated[0], [unrelated[1]]))
    # Seed two independent interior blocks using both halves of the operands.
    pairs = workloads.generate_workload_d_aligned_low_subtree(1, bits, bits // 2, seed + 17)
    x, y = pairs[0]
    q = bits // 4
    mask = (1 << q) - 1
    result.append(
        (
            "warm-multiple-interior",
            x,
            y,
            [
                ((x >> q) & mask, (y >> q) & mask),
                ((x >> (2 * q)) & mask, (y >> (2 * q)) & mask),
            ],
        )
    )
    return result


def calculate(name: str, x: int, y: int, cache: k.MemoCache, cutoff: int) -> int:
    """Execute a selected multiplication engine."""
    if name == "native":
        return x * y
    if name == "fixed":
        return k.karatsuba_multiply_iterative(x, y, cutoff_bits=cutoff)
    if name == "toom":
        return k.toom3_multiply_iterative(x, y, cutoff_bits=cutoff)
    if name == "adaptive":
        synopsis = (
            k.PlannerCacheSynopsis.build_from_cache(cache) if cache.peek(x, y) is None else None
        )
        return k.adaptive_multiply_iterative(x, y, cache, synopsis=synopsis)
    legacy = {"memo": "memo_karatsuba_multiply_iterative", "phase4": "phase4_multiply_iterative"}
    if name in legacy:
        engine = cast("Callable[[int, int, k.MemoCache], int]", getattr(k, legacy[name]))
        return engine(x, y, cache)
    raise ValueError(name)


def portable_command(argv: list[str]) -> list[str]:
    """Retain measurement flags without publishing caller or checkout paths."""
    command = ["benchmarks/compare.py", *argv[1:]]
    for index, arg in enumerate(command):
        if arg == "--output":
            command[index + 1] = Path(command[index + 1]).name
        elif arg.startswith("--output="):
            command[index] = "--output=" + Path(arg.split("=", 1)[1]).name
    return command


def main() -> None:
    """Run the matrix and write raw samples."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True)
    parser.add_argument("--sizes", type=int, nargs="+", default=list(SIZES))
    parser.add_argument("--seeds", type=int, nargs="+", default=[42, 84, 123, 1001, 1002])
    parser.add_argument("--runs", type=int, default=5)
    parser.add_argument("--cutoff", type=int, default=128)
    parser.add_argument("--revision", default=None)
    parser.add_argument(
        "--engines",
        nargs="+",
        default=["native", "fixed", "toom", "adaptive", "phase4"],
    )
    args = parser.parse_args()
    try:
        revision = (
            args.revision
            or subprocess.check_output(
                ["git", "rev-parse", "HEAD"],  # noqa: S607
                cwd=Path(k.__file__).parent,
                text=True,
            ).strip()
        )
    except subprocess.SubprocessError, OSError:
        revision = "unknown"
    rows = []
    for bits in args.sizes:
        for seed in args.seeds:
            for label, x, y, preloads in cases(bits, seed):
                for engine in args.engines:
                    samples = []
                    setup_samples = []
                    for _ in range(args.runs):
                        setup_start = time.perf_counter_ns()
                        cache = k.MemoCache(cutoff_bits=args.cutoff)
                        for a, b in preloads:
                            calculate(engine, a, b, cache, args.cutoff)
                            # Non-caching engines intentionally do not gain cache reuse.
                        setup_samples.append(time.perf_counter_ns() - setup_start)
                        start = time.perf_counter_ns()
                        value = calculate(engine, x, y, cache, args.cutoff)
                        samples.append(time.perf_counter_ns() - start)
                        if value != x * y:
                            raise AssertionError((bits, seed, label, engine))
                    rows.append(
                        {
                            "bits": bits,
                            "seed": seed,
                            "workload": label,
                            "engine": engine,
                            "samples_ns": samples,
                            "setup_ns": setup_samples,
                            "median_ns": statistics.median(samples),
                        }
                    )
                print(bits, seed, label, flush=True)  # noqa: T201
    output = {
        "revision": revision,
        "python": sys.version,
        "platform": platform.platform(),
        "processor": platform.processor(),
        "command": portable_command(sys.argv),
        "cutoff_bits": args.cutoff,
        "rows": rows,
    }
    Path(args.output).write_text(json.dumps(output, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
