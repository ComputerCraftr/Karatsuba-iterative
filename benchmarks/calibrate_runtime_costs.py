"""Measure one backend and the Python block planner on this interpreter."""

import argparse
import random
from pathlib import Path
from statistics import median
from time import perf_counter_ns
from typing import TYPE_CHECKING

from karatsuba import (
    BlockSpec,
    MemoCache,
    SubrangeIndex,
    adaptive_multiply_iterative,
    adaptive_multiply_recursive,
    execute_block_convolution,
)
from karatsuba.native import Session
from karatsuba.runtime_cost_model import WIDTHS, RuntimeCostProfile

if TYPE_CHECKING:
    from collections.abc import Callable


def _time(call: Callable[[], object]) -> int:
    start = perf_counter_ns()
    call()
    return perf_counter_ns() - start


def calibrate(
    cutoff: int, rounds: int = 5, engine: str = "iterative", *, floor: int | None = None
) -> RuntimeCostProfile:
    """Use fresh caches, exact operand widths and independent deterministic inputs."""
    rng = random.Random(42)
    native = engine.startswith("native")
    bits = 32 if engine == "native32" else 64
    if native and floor is not None:
        msg = "custom floors are supported for Python profiles only"
        raise ValueError(msg)
    if native and (Session().stats().get("limb_bits") != bits or cutoff < bits):
        msg = "select a matching installed native wheel and supported cutoff"
        raise ValueError(msg)
    kernel = adaptive_multiply_recursive if engine == "recursive" else adaptive_multiply_iterative

    def operand(bits: int) -> int:
        return (1 << (bits - 1)) | rng.getrandbits(bits - 1)

    def measure(a: int, b: int) -> int:
        samples = []
        for _ in range(rounds):
            x, y = operand(a), operand(b)
            if native:
                session = Session(bits=bits, cutoff=cutoff)
                start = perf_counter_ns()
                result = session.multiply(x, y)
            else:
                fresh = MemoCache(cutoff_bits=cutoff, min_cache_bits=floor)
                start = perf_counter_ns()
                result = kernel(x, y, fresh)
            samples.append(perf_counter_ns() - start)
            assert result == x * y
        return int(median(samples))

    grid = [[0] * len(WIDTHS) for _ in WIDTHS]
    for i, a in enumerate(WIDTHS):
        for j, b in enumerate(WIDTHS[i:], i):
            grid[i][j] = grid[j][i] = measure(a, b)
    cache = MemoCache(cutoff_bits=cutoff, min_cache_bits=floor)
    a, b = operand(512), operand(512)
    cache.insert(a, b, a * b, 1)
    index = SubrangeIndex(cache)
    x = operand(8192)
    scan = int(median(_time(lambda: index.discover_matches(x)) for _ in range(31)) / 512)
    probe = int(median(_time(lambda: cache.peek(a, b)) for _ in range(101)))
    specs = tuple(BlockSpec(i * 32, 32) for i in range(4))
    u, v = (sum(value << (i * 512) for i in range(4)) for value in (a, b))

    def assemble() -> int:
        return execute_block_convolution(u, v, specs, specs, cache)

    assert assemble() == u * v
    cell = int(median(_time(assemble) for _ in range(31)) / 16)
    return RuntimeCostProfile(
        cutoff,
        256 if native else cache.min_cache_bits,
        tuple(map(tuple, grid)),
        probe,
        cell,
        max(1, scan),
        engine,
    )


def main() -> None:
    """Generate one profile per arithmetic cutoff."""
    parser = argparse.ArgumentParser()
    parser.add_argument("output", type=Path)
    parser.add_argument("--cutoff", type=int, choices=WIDTHS[:-1], required=True)
    parser.add_argument(
        "--engine", choices=["iterative", "recursive", "native64", "native32"], default="iterative"
    )
    parser.add_argument("--floor", type=int)
    parser.add_argument("--rounds", type=int, default=5)
    args = parser.parse_args()
    if args.rounds < 1:
        parser.error("positive rounds required")
    calibrate(args.cutoff, args.rounds, args.engine, floor=args.floor).save(args.output)


if __name__ == "__main__":
    main()
