# Copyright (c) 2021-2026 John "ComputerCraftr" Studnicka
"""Compare fresh, deliberately primed and continuously evolving caches."""

import argparse
import csv
import hashlib
import random
import sys
from dataclasses import astuple, dataclass
from pathlib import Path
from time import perf_counter_ns

from benchmarks import workload_generators as gen
from karatsuba import MemoCache, adaptive_multiply_iterative, adaptive_multiply_recursive
from karatsuba.native import Session
from karatsuba.runtime_cost_model import RuntimeCostProfile

type Pair = tuple[int, int]


@dataclass(frozen=True)
class Case:
    """Input pairs and independent priming calls for a single stream."""

    name: str
    prime: list[Pair]
    pairs: list[Pair]


def cases(seed: int) -> list[Case]:
    """Use the existing A-D generators, then structured pairs with explicit provenance."""
    count, bits, width = 12, 4096, 2048
    rng = random.Random(seed)
    a = gen.generate_workload_a_independent_random(count, bits, seed)
    b = gen.generate_workload_b_exact_repeated_pair(count, bits, seed)
    c = gen.generate_workload_c_repeated_a_random_b(count, bits, seed)
    d = gen.generate_workload_d_aligned_low_subtree(count, bits, width, seed)
    mask = (1 << width) - 1
    low = (d[0][0] & mask, d[0][1] & mask)
    high, e = gen.generate_workload_off_midpoint_msb(count, bits, 1376, seed)
    pool = [
        (rng.getrandbits(1376) | (1 << 1375), rng.getrandbits(1376) | (1 << 1375)) for _ in range(6)
    ]

    def embed(keys: list[Pair], offset: int) -> list[Pair]:
        field = ((1 << 1376) - 1) << offset
        return [
            ((x & ~field) | (u << offset), (y & ~field) | (v << offset))
            for (x, y), (u, v) in zip(a, keys, strict=True)
        ]

    previous = [(x & mask, y & mask) for x, y in a]
    chain = [
        pair for (x, y), (u, _) in zip(previous, a, strict=True) for pair in ((x, y), (x * y, u))
    ]
    # Known common factors are supplied in the generator only. Engines see integers.
    shared = low[0]
    factors = [(shared * (x & mask), shared * (y & mask)) for x, y in a]
    return [
        Case("A-independent", pool, a),
        Case("B-repeat", b[:1], b),
        Case("C-fixed", [(c[0][0], pool[0][1])], c),
        Case("D-low", [low], d),
        Case("E-high", [high], e),
        Case("F-interior", pool[:1], embed(pool[:1] * count, 1280)),
        Case("G-prior-product", previous, chain),
        Case("H-hot-pool", pool[:3], embed(pool[:3] * 4, 0)),
        Case("I-switch", pool[:3], embed(pool[:3] * 2 + pool[3:] * 2, 0)),
        Case("J-factors", [(shared, shared)], factors),
    ]


def measured_bytes(cache: MemoCache) -> int:
    """Sum shallow CPython sizes once per live table, tuple, entry and integer."""
    table = vars(cache)["_entries"]
    seen: set[int] = set()

    def size(obj: object) -> int:
        if id(obj) in seen:
            return 0
        seen.add(id(obj))
        return sys.getsizeof(obj)

    total = size(table)
    for pair, entry in cache.entries_snapshot():
        total += size(pair) + size(entry) + sum(size(obj) for obj in (*pair, *astuple(entry)))
    return total


def report(cache: Session | MemoCache) -> tuple[int, int, int, int]:
    if isinstance(cache, Session):
        stats = cache.stats()
        return (
            stats["hits"],
            stats["plan_probes"],
            stats["retained_bytes"] + stats["pinned_bytes"],
            stats["entries"],
        )
    return cache.exec_hits, cache.plan_probes, measured_bytes(cache), len(cache)


def run(profile: RuntimeCostProfile, case: Case, mode: str) -> list[int]:  # noqa: C901
    native = profile.engine.startswith("native")
    kernel = (
        adaptive_multiply_recursive
        if profile.engine == "recursive"
        else adaptive_multiply_iterative
    )

    def fresh() -> Session | MemoCache:
        if native:
            return Session(cutoff=profile.cutoff, bits=int(profile.engine[6:]), floor=profile.floor)
        return MemoCache(cutoff_bits=profile.cutoff, min_cache_bits=profile.floor)

    def call(cache: Session | MemoCache, x: int, y: int) -> int:
        return cache.multiply(x, y) if isinstance(cache, Session) else kernel(x, y, cache)

    def initial() -> Session | MemoCache:
        cache = fresh()
        if mode == "warm":
            for x, y in case.prime:
                value = call(cache, x, y)
                assert value == x * y
        return cache

    pairs = [(-b, a) if index % 2 else (a, b) for index, (a, b) in enumerate(case.pairs)]
    cache = initial()
    elapsed = 0
    for x, y in pairs:
        if mode == "cold":
            cache = fresh()
        start = perf_counter_ns()
        result = call(cache, x, y)
        elapsed += perf_counter_ns() - start
        assert result == x * y

    # Replay independently so table traversal cannot perturb timed calls.
    cache = initial()
    hits = probes = roots = peak = 0
    for x, y in pairs:
        if mode == "cold":
            cache = fresh()
        old, prior, storage, _ = report(cache)
        root = (
            cache.stats()["root_hits"]
            if isinstance(cache, Session)
            else int(cache.peek(x, y) is not None)
        )
        result = call(cache, x, y)
        assert result == x * y
        now, plans, retained, entries = report(cache)
        hits += now - old
        probes += plans - prior
        roots += cache.stats()["root_hits"] - root if isinstance(cache, Session) else root
        peak = max(peak, storage, retained)
    return [len(case.pairs), elapsed, hits, roots, probes, peak, retained, entries]


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("profile", type=Path)
    args = parser.parse_args()
    profile = RuntimeCostProfile.load(args.profile)
    if profile.engine.startswith("native") and Session().stats().get("limb_bits") != int(
        profile.engine[6:]
    ):
        parser.error("install the matching native wheel")
    digest = hashlib.sha256(args.profile.read_bytes()).hexdigest()
    writer = csv.writer(sys.stdout, lineterminator="\n")
    writer.writerow(
        [
            "engine",
            "cutoff",
            "floor",
            "profile_sha256",
            "seed",
            "trial",
            "case",
            "mode",
            "calls",
            "ns",
            "exec_hits",
            "roots",
            "plan_probes",
            "peak_bytes",
            "final_bytes",
            "entries",
        ]
    )
    for trial in range(6):
        seed = 17001 + trial // 2
        modes = ["cold", "warm", "stream"]
        modes = modes[trial % 3 :] + modes[: trial % 3]
        for case in cases(seed):
            for mode in modes[::-1] if trial % 2 else modes:
                writer.writerow(
                    [
                        profile.engine,
                        profile.cutoff,
                        profile.floor,
                        digest,
                        seed,
                        trial,
                        case.name,
                        mode,
                        *run(profile, case, mode),
                    ]
                )


if __name__ == "__main__":
    main()
