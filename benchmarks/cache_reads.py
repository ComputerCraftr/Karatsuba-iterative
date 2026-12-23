# Copyright (c) 2021-2026 John "ComputerCraftr" Studnicka
"""Measure identical warmed reads and verify stream provenance outside timing."""

import argparse
import csv
import math
import sys
from collections import OrderedDict
from pathlib import Path
from time import perf_counter_ns

from benchmarks.bounded_cache import Fifo, make_cache
from benchmarks.cross_call import Pair, make_case
from karatsuba import adaptive_multiply_iterative
from karatsuba.bounded_cache import BoundedMemoCache
from karatsuba.memo_cache import canonical_pair
from karatsuba.runtime_cost_model import RuntimeCostProfile

LIMIT = 65536
type Stream = list[tuple[Pair, Pair | None]]


def order(names: list[str], trial: int) -> list[str]:
    offset = trial % len(names)
    rotated = names[offset:] + names[:offset]
    return rotated[::-1] if trial % 2 else rotated


def stream(*, scan: bool) -> tuple[list[Pair], Stream]:
    hot = [make_case(1024, "no-share", i).first for i in range(6)] if scan else []
    calls: Stream = []
    for i in range(36):
        if scan:
            calls.append((hot[i % len(hot)], None))
            calls.extend(
                (make_case(1024, "no-share", 17001 + 4 * i + j).first, None) for j in range(4)
            )
        else:
            case = make_case(1024, "low", 17001 + i)
            calls.extend(
                [
                    (case.first, None),
                    (case.second, case.target),
                    (case.first, None),
                    (case.second, None),
                ]
            )
    return hot * 2, calls


def prepared(policy: str, profile: RuntimeCostProfile, warm: list[Pair]) -> BoundedMemoCache | Fifo:
    cache = make_cache(policy, profile, LIMIT, 1024)
    assert isinstance(cache, (BoundedMemoCache, Fifo))
    for x, y in warm:
        assert adaptive_multiply_iterative(x, y, cache) == x * y
    cache.reset_metrics()
    return cache


def proof(cache: BoundedMemoCache | Fifo, calls: Stream) -> list[int]:
    roots = admitted = reused = peak = 0
    for index, ((x, y), target) in enumerate(calls):
        if index + 1 < len(calls) and (following := calls[index + 1][1]) is not None:
            assert cache.peek(*following) is None
            assert cache.peek(x, y) is None
        root = cache.peek(x, y)
        if target is not None:
            assert root is None
        prior = cache.peek(*target) if target is not None else None
        before = prior.exec_hits if prior else 0
        previous = root.exec_hits if root else 0
        assert adaptive_multiply_iterative(x, y, cache) == x * y
        roots += int(root is not None and root.exec_hits > previous)
        admitted += int(prior is not None)
        reused += int(prior is not None and prior.exec_hits > before)
        peak = max(peak, cache.charged_bytes)
        assert peak <= LIMIT
    assert cache.exec_hits == roots + reused
    return [
        roots,
        admitted,
        reused,
        cache.plan_hits,
        cache.evictions,
        peak,
        cache.charged_bytes,
        cache.total_retained_bytes,
    ]


def read(policy: str, profile: RuntimeCostProfile, pairs: list[Pair]) -> int:  # noqa: C901
    """Time actual methods and incremental mirrors of the original hit operations."""
    cache = prepared("fifo" if policy == "fifo" else "bounded", profile, pairs)
    get = cache.get
    if policy not in {"fifo", "bounded"}:
        assert isinstance(cache, BoundedMemoCache)
        get = super(BoundedMemoCache, cache).get
    keys = [canonical_pair(abs(x), abs(y)) for x, y in pairs]
    freq = dict.fromkeys(keys, (2.0, 0))
    protected = OrderedDict.fromkeys(keys)
    probation: OrderedDict[Pair, None] = OrderedDict()
    for key in keys[:4] if policy == "churn" else ():
        del protected[key]
        probation[key] = None
    capacity = len(protected)
    batch = pairs * 512
    start = perf_counter_ns()
    if policy == "canonical":
        for x, y in batch:
            get(x, y)
            canonical_pair(abs(x), abs(y))
    elif policy == "frequency":
        for x, y in batch:
            get(x, y)
            key = canonical_pair(abs(x), abs(y))
            value, epoch = freq[key]
            freq[key] = (value * math.pow(0.8, 0 - epoch) + 1.0, 0)
    elif policy in {"move", "churn"}:
        for x, y in batch:
            get(x, y)
            key = canonical_pair(abs(x), abs(y))
            value, epoch = freq[key]
            freq[key] = (value * math.pow(0.8, 0 - epoch) + 1.0, 0)
            probation.pop(key, None)
            protected[key] = None
            protected.move_to_end(key)
            if len(protected) > capacity:
                victim, _ = protected.popitem(last=False)
                probation[victim] = None
    else:
        for x, y in batch:
            get(x, y)
    elapsed = perf_counter_ns() - start
    assert cache.exec_hits == len(batch)
    return elapsed


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("profiles", type=Path)
    profiles = parser.parse_args().profiles
    writer = csv.writer(sys.stdout, lineterminator="\n")
    writer.writerow(
        [
            "trial",
            "fixture",
            "arm",
            "calls",
            "ns",
            "roots",
            "admitted",
            "reused",
            "plan_hits",
            "evictions",
            "peak_charge",
            "charge",
            "payload",
        ]
    )
    pairs = [make_case(1024, "no-share", i).first for i in range(8)]
    for scan in (True, False):
        profile = RuntimeCostProfile.load(
            profiles / ("iterative-1024.json" if scan else "iterative-128.json")
        )
        warm, calls = stream(scan=scan)
        policies = ["fifo", "bounded"] if scan else ["fifo", "bounded", "fifo-high", "bounded-high"]
        stats = {p: proof(prepared(p, profile, warm), calls) for p in policies}
        for trial in range(9):
            if scan:
                for arm in order(
                    ["fifo", "base", "canonical", "frequency", "move", "churn", "bounded"], trial
                ):
                    writer.writerow(
                        [trial, "read", arm, len(pairs) * 512, read(arm, profile, pairs), *[""] * 8]
                    )
            for policy in order(policies, trial):
                cache = prepared(policy, profile, warm)
                start = perf_counter_ns()
                for (x, y), _ in calls:
                    adaptive_multiply_iterative(x, y, cache)
                elapsed = perf_counter_ns() - start
                writer.writerow(
                    [
                        trial,
                        "scan" if scan else "mixed",
                        policy,
                        len(calls),
                        elapsed,
                        *stats[policy],
                    ]
                )


if __name__ == "__main__":
    main()
