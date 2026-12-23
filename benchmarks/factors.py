# Copyright (c) 2021-2026 John "ComputerCraftr" Studnicka
"""Compare exact product strategies using reproducible inputs."""

import math
import random
import time

from karatsuba.factors import product


def main() -> None:
    """Print elapsed times after verifying each result."""
    rng = random.Random(42)
    values = [rng.getrandbits(32) for _ in range(500)]
    expected = math.prod(values)
    for strategy in ("weighted", "balanced", "packed"):
        start = time.perf_counter()
        result = product(values, strategy=strategy)
        elapsed = time.perf_counter() - start
        if result != expected:
            msg = "incorrect product"
            raise ArithmeticError(msg)
        print(strategy, elapsed)  # noqa: T201


if __name__ == "__main__":
    main()
