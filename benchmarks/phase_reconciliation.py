"""Replay identical inputs on the historical patch, baseline or current checkout."""

import argparse
import csv
import random
import sys
from importlib import import_module
from pathlib import Path
from time import perf_counter_ns
from typing import Any

# Each revision exposes a different public API. Only import features it provides.
api: Any = import_module("karatsuba")
type Pair = tuple[int, int]


def fixture(case: str) -> tuple[int, int, list[Pair]]:
    """Reproduce the exact-width Mac acceptance pair and three controls."""
    rng = random.Random(42 if case == "central" else 123)

    def exact(n: int) -> int:
        return 1 << (n - 1) | rng.getrandbits(n - 1)

    if case == "central":
        a, c, b, d, p, q, m, n, s, t = (exact(256) for _ in range(10))
        x = p + (a << 256) + (m << 512) + (b << 768) + (s << 1024)
        y = q + (c << 256) + (n << 512) + (d << 768) + (t << 1024)
        return x, y, [(a, c), (b, d)]
    width, edge = (512, 16) if case == "small" else (7680, 256)
    a, b, c, d = (exact(width) for _ in range(4))

    def interior(u: int, v: int) -> int:
        return (
            exact(edge) + (u << edge) + (v << (edge + width)) + (exact(edge) << (edge + 2 * width))
        )

    x, y = interior(a, b), interior(c, d)
    keys = [(a, c), (a, d), (b, c), (b, d)]
    if case == "unrelated":
        keys = [(u + 2, v + 2) for u, v in keys]
    if case == "endpoint":
        x, y = a + (b << width), c + (d << width)
    return x, y, keys


def planners(version: str, profiles: Path, cutoff: int) -> dict[str, Any]:
    """Keep model loading out of the timed calls."""
    result = {"iterative": None, "structural": api.Phase4Planner()}
    if version == "mac":
        profile = api.RuntimeCostProfile.load_json(profiles / "runtime-cost-profile.json")
        result["calibrated"] = api.Phase4Planner(cost_model=api.EmpiricalRuntimeCostModel(profile))
    else:
        result["recursive"] = None
        if version == "current":
            profile = import_module("karatsuba.runtime_cost_model").RuntimeCostProfile.load(
                profiles / f"iterative-{cutoff}.json"
            )
            result["calibrated"] = api.Phase4Planner(profile=profile)
            result["expanded"] = api.Phase4Planner(profile=profile, budget_fraction=0.2)
    return result


def run(case: str, cutoff: int, arms: dict[str, Any], rounds: int) -> None:
    """Time independent preloaded contexts and check signed outputs outside timing."""
    writer = csv.writer(sys.stdout, lineterminator="\n")
    x, y, keys = fixture(case)
    entries = [(a, b, a * b, api.karatsuba_cold_work(a, b, cutoff_bits=cutoff)) for a, b in keys]

    def fresh() -> Any:  # noqa: ANN401 -- historical cache classes differ
        cache = api.MemoCache(cutoff_bits=cutoff)
        for row in entries:
            cache.insert(*row)
        return cache

    hints = api.PlannerCacheSynopsis.build_from_cache(fresh())
    for trial in range(rounds + 1):
        order = list(arms)
        offset = trial % len(order)
        order = order[offset:] + order[:offset]
        if trial % 2:
            order.reverse()
        for name in order:
            cache = fresh()
            kwargs = {"synopsis": hints}
            if arms[name] is None:
                fn = getattr(api, f"adaptive_multiply_{name}")
            else:
                fn = api.phase4_multiply_iterative
                kwargs["planner"] = arms[name]
            start = perf_counter_ns()
            product = fn(x, y, cache, **kwargs)
            elapsed = perf_counter_ns() - start
            assert product == x * y
            prior = sum(cache.peek(u, v).exec_hits for u, v in keys)
            if trial:
                writer.writerow([case, cutoff, trial, name, elapsed, prior, len(cache)])
            assert fn(-y, x, cache, **kwargs) == -product


def main() -> None:
    """Emit portable samples for the package selected on PYTHONPATH."""
    parser = argparse.ArgumentParser()
    parser.add_argument("version", choices=["mac", "baseline", "current"])
    parser.add_argument("profiles", type=Path)
    parser.add_argument("--rounds", type=int, default=8)
    args = parser.parse_args()
    if args.rounds < 1:
        parser.error("positive rounds required")
    print("case,cutoff,trial,arm,ns,prior,entries")  # noqa: T201
    for case in ("central", "four", "small", "unrelated", "endpoint"):
        for cutoff in (16,) if args.version == "mac" else (16, 128, 1024):
            run(case, cutoff, planners(args.version, args.profiles, cutoff), args.rounds)


if __name__ == "__main__":
    main()
