# Copyright (c) 2021-2026 John "ComputerCraftr" Studnicka
"""Compare explicit factor provenance with direct integer multiplication."""

import argparse
import json
import random
import time
from pathlib import Path

from karatsuba.provenance import Provenance


def main() -> None:
    """Record construction and prepared reuse separately."""
    parser = argparse.ArgumentParser()
    parser.add_argument("--rounds", type=int, default=9)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.rounds < 1:
        parser.error("rounds must be positive")
    rng = random.Random(733)
    rows: list[dict[str, object]] = []
    for bits in (128, 512, 2048, 8192):
        p, q, r = (rng.getrandbits(bits) | 1 for _ in range(3))
        expected = (p * q) * (p * r)
        for _ in range(args.rounds):
            start = time.perf_counter_ns()
            graph = Provenance(max_nodes=32, max_bytes=bits * 16)
            pn, qn, rn = (graph.atom(value) for value in (p, q, r))
            pq, pr = graph.known_product(p * q, (pn, qn)), graph.known_product(p * r, (pn, rn))
            expression = graph.multiply(pq, pr)
            formed = graph.evaluate(expression)
            formation_ns = time.perf_counter_ns() - start
            start = time.perf_counter_ns()
            prepared = graph.evaluate(expression)
            prepared_ns = time.perf_counter_ns() - start
            start = time.perf_counter_ns()
            direct = (p * q) * (p * r)
            direct_ns = time.perf_counter_ns() - start
            start = time.perf_counter_ns()
            recomputed = p * p * q * r
            recomputed_ns = time.perf_counter_ns() - start
            if any(value != expected for value in (formed, prepared, direct, recomputed)):
                msg = "incorrect product"
                raise ArithmeticError(msg)
            rows.append(
                {
                    "bits": bits,
                    "formation_ns": formation_ns,
                    "prepared_ns": prepared_ns,
                    "direct_ns": direct_ns,
                    "recomputed_ns": recomputed_ns,
                    "squares": graph.squares,
                    "cache_hits": graph.cache_hits,
                }
            )
    args.output.write_text(
        json.dumps({"seed": 733, "rounds": args.rounds, "rows": rows}, indent=2), encoding="utf-8"
    )


if __name__ == "__main__":
    main()
