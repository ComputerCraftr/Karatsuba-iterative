"""Measure prepared and materialized roots with independently primed sessions."""

import argparse
import csv
import random
import sys
from time import perf_counter_ns
from typing import Any

from karatsuba.native import Session

COUNTERS = ("probes", "writes", "root_hits", "prior_hits", "evictions", "plan_probes")
MODES: dict[str, dict[str, Any]] = {
    "default": {},
    "no-cache": {"capacity": 0},
    "legacy-min4": {"min_admit_limbs": 4},
    "work64": {"min_work": 64},
    "work1024": {"min_work": 1024},
    "limbs4": {"min_admit_limbs": 4, "gate_root_limbs": True},
    "direct": {"direct_limb": True, "capacity": 0},
    "direct-gate": {"direct_limb": True, "min_admit_limbs": 4, "gate_root_limbs": True},
    "view": {},
}


def operands(a: int, b: int, trial: int, count: int) -> list[tuple[int, int]]:
    """Generate exact limb widths, with no repeated products."""
    rng = random.Random(131071 * trial + a * 4096 + b)

    def number(limbs: int) -> int:
        return rng.getrandbits(limbs * 64) | (1 << (limbs * 64 - 1))

    return [(-number(a), number(b)) for _ in range(count)]


def measure(
    pairs: list[tuple[int, int]], case: str, mode: str
) -> list[int]:
    """Use separate contexts, keeping priming, packing and checks outside timing."""
    options = {"capacity": 16, **MODES[mode]}
    session = Session(**options)
    x, y = pairs[0]
    expected = x * y
    if case.startswith("warm"):
        assert session.multiply(y, -x) == -expected
        pairs = [(x, y)] * len(pairs)
    elif case == "saturated":
        for i in range(16):
            session.multiply(x + 2 * i + 17, y + 2 * i + 29)
    prepared = [(session.pack(a), session.pack(b)) for a, b in pairs]
    call = session.product_view if mode == "view" else session.product
    before = session.stats()
    if case == "warm-int":
        start = perf_counter_ns()
        values = [session.multiply(a, b) for a, b in pairs]
        end = perf_counter_ns()
        copied = end
    else:
        start = perf_counter_ns()
        results = [call(a, b) for a, b in prepared]
        end = perf_counter_ns()
        values = [int(v) for v in results]
        copied = perf_counter_ns()
    assert values == [a * b for a, b in pairs]
    after = session.stats()
    diff = {key: after[key] - before[key] for key in COUNTERS}
    if case.startswith("warm") and before["entries"]:
        assert diff["root_hits"] == len(pairs)
    if not case.startswith("warm"):
        assert diff["root_hits"] == 0
    if mode == "legacy-min4" and case.startswith("warm"):
        assert diff["root_hits"] == len(pairs)
    if not before["entries"] and case.startswith("warm"):
        assert diff["probes"] == diff["writes"] == 0
    return [
        len(pairs),
        end - start,
        copied - end,
        before["entries"],
        after["entries"],
        after["retained_bytes"],
        *diff.values(),
    ]


def main() -> None:
    """Rotate modes, reversing their order on alternate trials."""
    parser = argparse.ArgumentParser()
    parser.add_argument("--baseline", action="store_true")
    args = parser.parse_args()
    assert Session().stats()["limb_bits"] == 64
    writer = csv.writer(sys.stdout, lineterminator="\n")
    writer.writerow(
        [
            "short",
            "long",
            "trial",
            "case",
            "mode",
            "count",
            "ns",
            "output_ns",
            "initial",
            "entries",
            "bytes",
            *COUNTERS,
        ]
    )
    for a in (1, 2, 4, 8, 16, 32):
        for b in (a, 512, 2048):
            for trial in range(9):
                pairs = operands(a, b, trial, 64 if b < 2048 else 24)
                for case in ("warm", "warm-int", "cold", "no-share", "saturated"):
                    modes = list(MODES)[:3] if args.baseline else list(MODES)
                    if case == "warm-int" and "view" in modes:
                        modes.remove("view")
                    if trial % 2:
                        modes.reverse()
                    index = trial % len(modes)
                    for mode in modes[index:] + modes[:index]:
                        result = measure(pairs[:1] if case == "cold" else pairs, case, mode)
                        writer.writerow([a, b, trial, case, mode, *result])


if __name__ == "__main__":
    main()
