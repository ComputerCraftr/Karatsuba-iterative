# Copyright (c) 2021-2026 John "ComputerCraftr" Studnicka
"""Exercise a continuous FIFO through useful blocks, scan pollution and recovery."""

import argparse
import csv
import random
import sys
from pathlib import Path
from time import perf_counter_ns

from benchmarks.bounded_cache import Fifo
from benchmarks.yield_breaker import ReadMeter, Trial
from karatsuba import MemoEntry, adaptive_multiply_iterative
from karatsuba.runtime_cost_model import RuntimeCostProfile

type Pair = tuple[int, int]
LIMIT = 65536


class Live(ReadMeter, Fifo):
    """Record execution hits on a writable FIFO with ordinary eviction."""

    def __init__(self, profile: RuntimeCostProfile) -> None:
        """Start empty without replay or synthetic misses."""
        super().__init__(profile, LIMIT, profile.floor)
        self.peeks = 0
        self.replay = False
        self.executed: list[MemoEntry] = []


def stream(width: int, seed: int) -> list[tuple[str, list[Pair], Pair]]:
    """Switch to unrelated roots, then introduce a new set of useful blocks."""
    rng = random.Random(seed)
    edge = 16 if width == 512 else 256

    def exact(bits: int) -> int:
        return (1 << (bits - 1)) | rng.getrandbits(bits - 1)

    def embed(a: int, b: int) -> int:
        return (
            exact(edge) + (a << edge) + (b << (edge + width)) + (exact(edge) << (edge + 2 * width))
        )

    requests = []
    for stage, count in (("hot", 6), ("scan", 25 if width == 512 else 9), ("recovery", 8)):
        a, b, c, d = (exact(width) for _ in range(4))
        for index in range(count):
            if stage == "scan":
                keys = []
                x, y = exact(2 * (edge + width)), exact(2 * (edge + width))
            else:
                keys = [(a, c), (a, d), (b, c), (b, d)]
                x, y = embed(a, b), embed(c, d)
            requests.append((stage, keys, (-y, x) if index % 2 else (x, y)))
    return requests


def run(profile: RuntimeCostProfile, arm: str, seed: int) -> list[list[str | int]]:
    cache = Live(profile)
    trial = Trial(profile, arm)
    rows: list[list[str | int]] = []
    old: list[Pair] = []
    for index, (stage, keys, pair) in enumerate(stream(profile.floor, seed)):
        if stage == "hot":
            old = keys
        if stage == "recovery" and old:
            assert all(cache.peek(*key) is None for key in old)
            old = []
        before = cache.evictions
        producer_ns = 0
        for x, y in keys:
            start = perf_counter_ns()
            value = adaptive_multiply_iterative(x, y, cache)
            producer_ns += perf_counter_ns() - start
            assert value == x * y
        assert cache.peek(*pair) is None
        prior = [cache.peek(*key) for key in keys]
        eligible = [(entry, entry.exec_hits) for entry in prior if entry is not None]
        row = trial.measure(pair, cache)
        reused = sum(entry.exec_hits > hits for entry, hits in eligible)
        assert cache.charged_bytes <= LIMIT
        rows.append(
            [
                profile.cutoff,
                profile.floor,
                seed,
                arm,
                stage,
                index,
                producer_ns,
                *row,
                len(eligible),
                reused,
                cache.evictions - before,
                cache.charged_bytes,
            ]
        )
    return rows


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("profile", type=Path)
    profile = RuntimeCostProfile.load(parser.parse_args().profile)
    if profile.engine != "iterative" or (profile.cutoff, profile.floor) not in {
        (128, 7680),
        (16, 512),
    }:
        parser.error("use the matched iterative cutoff/floor profile")
    writer = csv.writer(sys.stdout, lineterminator="\n")
    writer.writerow(
        [
            "trial",
            "cutoff",
            "floor",
            "seed",
            "arm",
            "stage",
            "index",
            "producer_ns",
            "ns",
            "sample",
            "accepted",
            "planner_ns",
            "peeks",
            "hits",
            "model_credit_ns",
            "eligible",
            "prior_hits",
            "evictions",
            "charge",
        ]
    )
    for trial in range(8):
        arms = ["off", "always", "accept", "yield"]
        offset = trial % 4
        arms = arms[offset:] + arms[:offset]
        for arm in arms[::-1] if trial >= 4 else arms:
            for row in run(profile, arm, 17001 + trial % 4):
                writer.writerow([trial, *row])


if __name__ == "__main__":
    main()
