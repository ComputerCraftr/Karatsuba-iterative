"""Separate prepared, materialized and fully converted rule products."""

import csv
import random
import sys
from importlib import import_module
from time import perf_counter_ns

from karatsuba.morphism import Morphism
from karatsuba.packed_dag import prepare


def main() -> None:  # noqa: C901
    """Time equal-width and short multipliers on binary and decimal words."""
    import_module("karatsuba._dag")
    writer = csv.writer(sys.stdout, lineterminator="\n")
    writer.writerow(["base", "depth", "bits", "scalar_bits", "trial", "mode", "ns"])
    rng = random.Random(17001)
    for base, depth in ((2, 12), (10, 12), (2, 16), (10, 15), (2, 19)):
        system = Morphism(base, {0: (0, 1), 1: (1, 0)}, coding={0: 0, 1: base - 1})
        seed = (1,)
        operand = system.evaluate(seed, depth).value
        bits = operand.bit_length()
        control = rng.getrandbits(bits) | (1 << (bits - 1))
        for size in (128, bits):
            scalar = -(rng.getrandbits(size) | (1 << (size - 1)))
            plan = prepare(system, seed, scalar)
            expected = operand * scalar
            assert int(plan.run(depth, native=False)) == expected
            modes = ["prepared", "materialized", "inclusive", "modular", "structured", "random"]
            for trial in range(7):
                for mode in modes[trial % 6 :] + modes[: trial % 6]:
                    start = perf_counter_ns()
                    if mode == "prepared":
                        result = plan.run(depth)
                    elif mode == "materialized":
                        value = int(plan.run(depth))
                    elif mode == "inclusive":
                        value = int(prepare(system, seed, scalar).run(depth))
                    elif mode == "modular":
                        value = system.multiply_scalar(seed, depth, scalar, modulus=65537).value
                    elif mode == "structured":
                        value = scalar * operand
                    else:
                        value = scalar * control
                    elapsed = perf_counter_ns() - start
                    if mode == "prepared":
                        value = int(result)
                    target = scalar * control if mode == "random" else expected
                    assert value == (expected % 65537 if mode == "modular" else target)
                    writer.writerow([base, depth, bits, size, trial, mode, elapsed])


if __name__ == "__main__":
    main()
