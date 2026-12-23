# Copyright (c) 2021-2026 John "ComputerCraftr" Studnicka
"""Compare substitution DAGs, integer multiplication and cached radix blocks."""

from __future__ import annotations

import argparse
import json
import platform
import random
import sys
import time
from pathlib import Path
from typing import TYPE_CHECKING, Any, cast

from karatsuba.morphism import BlockMultiplier, Morphism
from karatsuba.native import Session

if TYPE_CHECKING:
    from karatsuba.morphism import PackedProduct


def main() -> None:  # noqa: PLR0915
    """Write raw timings for structured, random, modular and block operations."""
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", required=True)
    parser.add_argument("--depth", type=int, default=12)
    parser.add_argument("--trials", type=int, default=10)
    parser.add_argument("--seed", type=int, default=17001)
    args = parser.parse_args()
    path = Path(args.output)
    if path.exists():
        raise FileExistsError(path)
    morphism = Morphism(3, {0: (0, 1), 1: (1, 2), 2: (2, 0)})
    word = (0, 1, 2)
    structured = morphism.evaluate(word, args.depth).value
    rng = random.Random(args.seed)
    random_value = rng.getrandbits(structured.bit_length())
    scalars = {
        "fixed-short": rng.getrandbits(128),
        "equal-width": rng.getrandbits(structured.bit_length()),
    }
    modulus = 1_000_000_007
    rows: list[dict[str, Any]] = []
    for label, scalar in scalars.items():
        session = cast("PackedProduct", Session())
        blocks = BlockMultiplier(scalar, 3, 16, session)
        packed = session.pack(structured)
        timings: dict[str, list[int]] = {
            name: []
            for name in (
                "python-structured",
                "python-random",
                "conversion-and-multiply",
                "dag-exact",
                "dag-modular",
                "block-limbs",
                "block-converted",
            )
        }
        for _ in range(args.trials):
            start = time.perf_counter_ns()
            actual = scalar * structured
            end = time.perf_counter_ns()
            timings["python-structured"].append(end - start)
            start = time.perf_counter_ns()
            other = scalar * random_value
            end = time.perf_counter_ns()
            timings["python-random"].append(end - start)
            start = time.perf_counter_ns()
            converted = scalar * morphism.evaluate(word, args.depth).value
            end = time.perf_counter_ns()
            timings["conversion-and-multiply"].append(end - start)
            start = time.perf_counter_ns()
            dag = morphism.multiply_scalar(word, args.depth, scalar, limb_digits=16).value
            end = time.perf_counter_ns()
            timings["dag-exact"].append(end - start)
            start = time.perf_counter_ns()
            modular = morphism.multiply_scalar(
                word, args.depth, scalar, modulus=modulus, limb_digits=16
            ).value
            end = time.perf_counter_ns()
            timings["dag-modular"].append(end - start)
            start = time.perf_counter_ns()
            sign, limbs = blocks.multiply_limbs(cast("Any", packed))
            end = time.perf_counter_ns()
            timings["block-limbs"].append(end - start)
            start = time.perf_counter_ns()
            converted_block = blocks.multiply(cast("Any", packed))
            end = time.perf_counter_ns()
            timings["block-converted"].append(end - start)
            assert actual == converted == dag == converted_block
            assert modular == actual % modulus
            assert other == scalar * random_value
            assert sign * sum(value * blocks.radix**i for i, value in enumerate(limbs)) == actual
        rows.append(
            {"scalar": label, "operand_bits": structured.bit_length(), "samples_ns": timings}
        )
    command = ["python", "morphism_bench.py", *sys.argv[1:]]
    for i, arg in enumerate(command):
        if arg == "--output":
            command[i + 1] = path.name
        elif arg.startswith("--output="):
            command[i] = "--output=" + path.name
    path.write_text(
        json.dumps(
            {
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
