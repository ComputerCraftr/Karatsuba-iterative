"""Batch distinct fresh sessions to resolve sub-microsecond cold and warm calls."""

import csv
import random
import sys
from time import perf_counter_ns

from karatsuba.native import Session


def sample(a: int, b: int, trial: int, *, warm: bool) -> tuple[int, int, int]:
    """Keep setup, outputs and provenance checks outside the timed interval."""
    rng = random.Random(131071 * trial + a * 4096 + b)
    pairs = [
        (
            -(rng.getrandbits(64 * a) | 1 << (64 * a - 1)),
            rng.getrandbits(64 * b) | 1 << (64 * b - 1),
        )
        for _ in range(128 if b < 512 else 32)
    ]
    contexts = [Session(capacity=16) for _ in pairs]
    batch = []
    for session, (x, y) in zip(contexts, pairs, strict=True):
        if warm:
            assert session.multiply(y, -x) == -x * y
        batch.append((session, session.pack(x), session.pack(y)))
    start = perf_counter_ns()
    products = [s.product(left, right) for s, left, right in batch]
    elapsed = perf_counter_ns() - start
    assert [int(value) for value in products] == [x * y for x, y in pairs]
    hits = sum(s.stats()["root_hits"] for s in contexts)
    assert hits == len(pairs) * warm
    return len(pairs), elapsed, hits


def main() -> None:
    """Emit one pass for the installed wheel, paired by trial and operand width."""
    label, number = sys.argv[1:]
    trial = int(number)
    assert Session().stats()["limb_bits"] == 64
    writer = csv.writer(sys.stdout, lineterminator="\n")
    shapes = [(a, b) for a in (1, 2, 4, 8, 16, 32) for b in (a, 512, 2048)]
    random.Random(trial).shuffle(shapes)
    for a, b in shapes:
        for warm in (False, True):
            writer.writerow((label, trial, a, b, int(warm), *sample(a, b, trial, warm=warm)))


if __name__ == "__main__":
    main()
