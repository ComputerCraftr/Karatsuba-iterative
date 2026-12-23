# Copyright (c) 2021-2026 John "ComputerCraftr" Studnicka
"""Compare bounded and unbounded caches as the hot operand set changes."""

from __future__ import annotations

import argparse
import csv
import random
import sys
import time
from collections import deque
from pathlib import Path

from karatsuba import MemoCache, MemoEntry, adaptive_multiply_iterative
from karatsuba.bounded_cache import BoundedMemoCache, conservative_entry_bytes
from karatsuba.runtime_cost_model import RuntimeCostProfile


class Fifo(MemoCache):
    """Same conservative charges and input stream with insertion-order eviction."""

    def __init__(self, profile: RuntimeCostProfile, limit: int, floor: int) -> None:
        """Match the measured cutoff and admission floor."""
        super().__init__(profile.cutoff, min_cache_bits=floor)
        self.max_bytes = limit
        self.charged_bytes = self.evictions = 0
        self.queue: deque[tuple[int, int, int]] = deque()

    def insert(self, x: int, y: int, product: int, recompute_work: int) -> MemoEntry:
        """Evict oldest first until within the budget."""
        known = self.peek(x, y)
        entry = super().insert(x, y, product, recompute_work)
        if known is None:
            charge = conservative_entry_bytes(x, y, product, recompute_work)
            self.queue.append((x, y, charge))
            self.charged_bytes += charge
            while self.charged_bytes > self.max_bytes:
                a, b, old = self.queue.popleft()
                self.discard(a, b)
                self.charged_bytes -= old
                self.evictions += 1
        return entry


def make_cache(policy: str, profile: RuntimeCostProfile, max_bytes: int, bits: int) -> MemoCache:
    """Match admission floors between FIFO and weighted policy controls."""
    floor = max(profile.floor, bits // 2) if policy.endswith("-high") else profile.floor
    if policy.startswith("fifo"):
        return Fifo(profile, max_bytes, floor)
    if policy.startswith("bounded"):
        return BoundedMemoCache(
            max_bytes=max_bytes,
            cutoff_bits=profile.cutoff,
            min_cache_bits=floor,
            estimator=profile.price_bits,
        )
    return MemoCache(cutoff_bits=profile.cutoff, min_cache_bits=floor)


def main() -> None:
    """Write raw per-call CSV for repeated A then repeated B workloads."""
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--profile", type=Path, required=True, help="Calibrated iterative cost profile"
    )
    parser.add_argument("--max-bytes", type=int, default=65536)
    parser.add_argument("--seed", type=int, default=17001)
    parser.add_argument("--bits", type=int, default=1024)
    parser.add_argument("--pairs", type=int, default=16)
    parser.add_argument("--repetitions", type=int, default=4)
    parser.add_argument("--trials", type=int, default=7)
    parser.add_argument("--reverse", action="store_true")
    args = parser.parse_args()
    profile = RuntimeCostProfile.load(args.profile)
    if profile.engine != "iterative":
        message = "an iterative runtime profile is required"
        raise ValueError(message)
    rng = random.Random(args.seed)
    sets = [
        [(rng.getrandbits(args.bits), rng.getrandbits(args.bits)) for _ in range(args.pairs)]
        for _ in range(2)
    ]
    writer = csv.writer(sys.stdout, lineterminator="\n")
    writer.writerow(
        (
            "trial",
            "policy",
            "phase",
            "repetition",
            "pair",
            "ns",
            "exec_probes",
            "exec_hits",
            "plan_probes",
            "plan_hits",
            "retained_bytes",
            "charged_bytes",
            "evictions",
            "prior_root",
        )
    )
    for trial in range(args.trials):
        order = ["bounded", "bounded-high", "fifo", "fifo-high", "unbounded"]
        offset = trial % len(order)
        order = order[offset:] + order[:offset]
        if args.reverse != bool(trial % 2):
            order.reverse()
        for policy in order:
            cache = make_cache(policy, profile, args.max_bytes, args.bits)
            for phase, pairs in zip(("A", "B"), sets, strict=True):
                for repeat in range(args.repetitions):
                    for pair_index, (x, y) in enumerate(pairs):
                        before_probes, before_hits = cache.exec_probes, cache.exec_hits
                        before_plan, before_plan_hits = cache.plan_probes, cache.plan_hits
                        prior_root = cache.peek(x, y) is not None
                        start = time.perf_counter_ns()
                        result = adaptive_multiply_iterative(x, y, cache)
                        duration = time.perf_counter_ns() - start
                        assert result == x * y
                        if isinstance(cache, (BoundedMemoCache, Fifo)):
                            assert cache.charged_bytes <= args.max_bytes
                        writer.writerow(
                            (
                                trial,
                                policy,
                                phase,
                                repeat,
                                pair_index,
                                duration,
                                cache.exec_probes - before_probes,
                                cache.exec_hits - before_hits,
                                cache.plan_probes - before_plan,
                                cache.plan_hits - before_plan_hits,
                                cache.total_retained_bytes,
                                cache.charged_bytes
                                if isinstance(cache, (BoundedMemoCache, Fifo))
                                else "",
                                cache.evictions
                                if isinstance(cache, (BoundedMemoCache, Fifo))
                                else 0,
                                int(prior_root),
                            )
                        )


if __name__ == "__main__":
    main()
