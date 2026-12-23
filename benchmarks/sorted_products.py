"""Measure sparse outputs separately and compare matched Karatsuba node samples."""

import csv
import random
import sys
from time import perf_counter_ns

from karatsuba.sorted_words import SortedWord


def node_keys(a: int, b: int, base: int, width: int, depth: int) -> list[tuple[int, int]]:
    """Sample a complete tree, retaining descendants even after an exact match."""
    keys = [(min(a, b), max(a, b))]
    if depth:
        high_a, low_a = divmod(a, base**width)
        high_b, low_b = divmod(b, base**width)
        for x, y in ((low_a, low_b), (high_a, high_b), (low_a + high_a, low_b + high_b)):
            keys.extend(node_keys(x, y, base, width // 2, depth - 1))
    return keys


def main() -> None:  # noqa: C901
    """Rotate equal-work controls on independent nondecreasing decimal words."""
    writer = csv.writer(sys.stdout, lineterminator="\n")
    writer.writerow(["digits", "seed", "mode", "ns", "prior_matches", "nodes"])
    for length in (288, 2304, 18432):
        prior: dict[int, set[tuple[int, int]]] = {2: set(), 10: set(), 10**9: set()}
        for seed in range(16):
            rng = random.Random(seed)

            def sample(n: int = length, rand: random.Random = rng) -> SortedWord:
                cuts = [0, *sorted(rand.sample(range(1, n), 8)), n]
                return SortedWord.from_counts(10, {i: cuts[i] - cuts[i - 1] for i in range(1, 10)})

            left, right = sample(), sample()
            a, b = int(left), int(right)
            expected = a * b
            modes = ["sparse", "materialized", "python", "modular", "convert-python"]
            for mode in modes[seed % 5 :] + modes[: seed % 5]:
                start = perf_counter_ns()
                if mode == "sparse":
                    sparse = left.product(right)
                elif mode == "materialized":
                    value = int(left.product(right))
                elif mode == "modular":
                    value = left.product(right).modulo(65537)
                elif mode == "convert-python":
                    value = int(left) * int(right)
                else:
                    value = a * b
                elapsed = perf_counter_ns() - start
                if mode == "sparse":
                    value = int(sparse)
                assert value == (expected % 65537 if mode == "modular" else expected)
                writer.writerow([length, seed, mode, elapsed, "", ""])
            for base, seen in prior.items():
                width = {2: max(a.bit_length(), b.bit_length()), 10: length, 10**9: length // 9}[
                    base
                ]
                keys = node_keys(a, b, base, width // 2, 5)
                assert len(keys) == 364
                writer.writerow(
                    [length, seed, f"base-{base}", "", sum(k in seen for k in keys), len(keys)]
                )
                seen.update(keys)


if __name__ == "__main__":
    main()
