"""Measure cache-guided search on identical second calls from real priming."""

# ruff: noqa: SLF001 -- instrumentation observes the private scheduler

from __future__ import annotations

import argparse
import copy
import json
import platform
import random
import sys
import time
from pathlib import Path
from typing import TYPE_CHECKING, Any

import karatsuba.adaptive_multiply as engine
from benchmarks.compare import portable_command
from benchmarks.cross_call import ProofCache
from karatsuba import (
    MemoCache,
    adaptive_multiply_iterative,
    canonical_pair,
    karatsuba_multiply_iterative,
)
from karatsuba.planner import PlannerCacheSynopsis
from karatsuba.splits import choose_split as original_split

if TYPE_CHECKING:
    from collections.abc import Callable

    from benchmarks.cross_call import Case
    from karatsuba.baseline import KaratsubaStats

ARMS = ("empty", "exact-only", "root-only", "full", "fixed", "native")
ORIGINAL_SCHEDULE = engine._schedule


class Controller:
    """Apply identical split dispatch while choosing when hints may be used."""

    def __init__(self) -> None:
        """Start with search disabled and no recorded decisions."""
        self.mode = "empty"
        self.count = 0
        self.trace = False
        self.depths: dict[tuple[int, int], int] = {}
        self.decisions: list[dict[str, int]] = []

    def reset(self, mode: str, x: int, y: int, *, trace: bool = False) -> None:
        """Set the next operation's policy outside its timing window."""
        self.mode, self.count, self.trace = mode, 0, trace
        self.depths = {canonical_pair(abs(x), abs(y)): 1}
        self.decisions = []

    def choose(  # noqa: PLR0913
        self,
        x: int,
        y: int,
        cache: MemoCache,
        synopsis: PlannerCacheSynopsis | None,
        toom3_min_bits: int,
        *,
        stats: KaratsubaStats | None = None,
    ) -> tuple[int, int]:
        """Pass hints at every node, the root only, or no nodes."""
        root = self.count == 0
        self.count += 1
        allow = self.mode in {"empty", "full"} or (self.mode == "root-only" and root)
        if self.mode == "size-gate" and synopsis is not None:
            allow = x.bit_length() >= 1024 and y.bit_length() >= 1024
        result = original_split(
            x, y, cache, synopsis if allow else None, toom3_min_bits, stats=stats
        )
        if self.trace:
            self.decisions.append(
                {
                    "depth": self.depths.get(canonical_pair(x, y), 0),
                    "kind": result[0],
                    "shift": result[1],
                }
            )
        return result

    def schedule(
        self, stack: list[tuple[int, int, int, int]], frame: tuple[int, int, int, int], depth: int
    ) -> None:
        """Record depths of scheduled children during instrumentation only."""
        start = len(stack)
        ORIGINAL_SCHEDULE(stack, frame, depth)
        for op, x, y, _ in stack[start:]:
            if op == 0:
                self.depths[canonical_pair(abs(x), abs(y))] = depth


def timed_call(call: Callable[[], int]) -> tuple[int, int]:
    """Measure one call with the monotonic nanosecond clock."""
    start = time.perf_counter_ns()
    value = call()
    return value, time.perf_counter_ns() - start


def setup_cache(case: Case, cutoff: int, ctl: Controller) -> tuple[MemoCache, int]:
    """Prime an empty cache using the first actual multiplication."""
    cache = MemoCache(cutoff_bits=cutoff)
    ctl.reset("empty", *case.first)
    empty_hints = PlannerCacheSynopsis(())
    result, elapsed = timed_call(
        lambda: adaptive_multiply_iterative(*case.first, cache, synopsis=empty_hints)
    )
    assert result == case.first[0] * case.first[1]
    if cache.plan_probes:
        message = "Cold priming made candidate probes"
        raise AssertionError(message)
    assert canonical_pair(abs(case.second[0]), abs(case.second[1])) not in dict(
        cache.entries_snapshot()
    )
    return cache, elapsed


def observe(case: Case, cutoff: int, arm: str, ctl: Controller) -> dict[str, Any]:
    """Collect distinct Call 1 execution and planning hits and split depths."""
    cache = ProofCache(cutoff)
    ctl.reset("empty", *case.first)
    assert (
        adaptive_multiply_iterative(*case.first, cache, synopsis=PlannerCacheSynopsis(()))
        == case.first[0] * case.first[1]
    )
    cold_probes = cache.plan_probes
    if arm == "empty":
        cache = ProofCache(cutoff)
    first_keys = set(cache.first_keys)
    cache.phase = 2
    cache.reset_metrics()
    hints = (
        PlannerCacheSynopsis.recent(cache)
        if arm in {"exact-only", "root-only", "full", "size-gate"}
        else PlannerCacheSynopsis(())
    )
    ctl.reset(arm, *case.second, trace=True)
    engine._schedule = ctl.schedule
    try:
        assert (
            adaptive_multiply_iterative(*case.second, cache, synopsis=hints)
            == case.second[0] * case.second[1]
        )
    finally:
        engine._schedule = ORIGINAL_SCHEDULE
    assert cache.credited <= first_keys
    assert cache.plan_credited <= first_keys
    return {
        "call1_keys": [list(key) for key in sorted(first_keys)],
        "execution_hit_keys": [list(key) for key in sorted(cache.credited)],
        "plan_hit_keys": [list(key) for key in sorted(cache.plan_credited)],
        "target_execution_hit": case.target in cache.credited,
        "target_plan_hit": case.target in cache.plan_credited,
        "call1_plan_probes": cold_probes,
        "plan_probes": cache.plan_probes,
        "plan_hits": cache.plan_hits,
        "exec_probes": cache.exec_probes,
        "exec_hits": cache.exec_hits,
        "decisions": ctl.decisions,
    }


def run_case(  # noqa: PLR0915, PLR0913 -- keep paired trial configuration explicit
    case: Case, cutoff: int, trials: int, seed: int, *, reverse: bool, size_gate: bool = False
) -> dict[str, Any]:
    """Measure all arms on identical inputs and independent copies of the primed cache."""
    arms = tuple("size-gate" if size_gate and arm == "root-only" else arm for arm in ARMS)
    ctl = Controller()
    setattr(engine, "choose_split", ctl.choose)  # noqa: B010
    try:
        samples: dict[str, list[dict[str, float | int]]] = {arm: [] for arm in arms}
        anchor_order = ["adaptive", "fixed", "native"]
        random.Random(seed).shuffle(anchor_order)
        second_order = list(arms)
        random.Random(seed + 1).shuffle(second_order)
        if reverse:
            anchor_order.reverse()
            second_order.reverse()
        for trial in range(trials):
            shift = trial % len(anchor_order)
            anchors = anchor_order[shift:] + anchor_order[:shift]
            base = MemoCache(cutoff_bits=cutoff)
            times: dict[str, int] = {}
            for anchor in anchors:
                if anchor == "adaptive":
                    base, times[anchor] = setup_cache(case, cutoff, ctl)
                elif anchor == "fixed":
                    value, times[anchor] = timed_call(
                        lambda: karatsuba_multiply_iterative(*case.first, cutoff_bits=cutoff)
                    )
                    assert value == case.first[0] * case.first[1]
                else:
                    value, times[anchor] = timed_call(lambda: case.first[0] * case.first[1])
                    assert value == case.first[0] * case.first[1]
            cold_first, fixed_first, native_first = (
                times[k] for k in ("adaptive", "fixed", "native")
            )
            shift = trial % len(second_order)
            order = second_order[shift:] + second_order[:shift]
            current: dict[str, dict[str, float | int]] = {}
            for arm in order:
                cache = MemoCache(cutoff_bits=cutoff) if arm == "empty" else copy.deepcopy(base)
                hints = (
                    PlannerCacheSynopsis.recent(cache)
                    if arm in {"exact-only", "root-only", "full", "size-gate"}
                    else PlannerCacheSynopsis(())
                )
                ctl.reset(arm, *case.second)
                if arm == "native":
                    value, second_time = timed_call(lambda: case.second[0] * case.second[1])
                    first_time = native_first
                elif arm == "fixed":
                    value, second_time = timed_call(
                        lambda: karatsuba_multiply_iterative(*case.second, cutoff_bits=cutoff)
                    )
                    first_time = fixed_first
                else:
                    value, second_time = timed_call(
                        lambda: adaptive_multiply_iterative(*case.second, cache, synopsis=hints)  # noqa: B023
                    )
                    first_time = cold_first
                assert value == case.second[0] * case.second[1]
                current[arm] = {
                    "call1_ns": first_time,
                    "call2_ns": second_time,
                    "total_ns": first_time + second_time,
                }
            reference = current["empty"]
            for arm in arms:
                row = current[arm]
                row["call2_vs_empty"] = row["call2_ns"] / reference["call2_ns"]
                row["total_vs_empty"] = row["total_ns"] / reference["total_ns"]
                samples[arm].append(row)
        observations = {arm: observe(case, cutoff, arm, ctl) for arm in arms[:4]}
        return {
            "label": case.label,
            "cutoff": cutoff,
            "seed": seed,
            "first_bits": [abs(value).bit_length() for value in case.first],
            "second_bits": [abs(value).bit_length() for value in case.second],
            "target": list(case.target) if case.target is not None else None,
            "samples": samples,
            "observations": observations,
        }
    finally:
        setattr(engine, "choose_split", original_split)  # noqa: B010
        engine._schedule = ORIGINAL_SCHEDULE


def main() -> None:
    """Write raw measurements and separate instrumentation in portable JSON."""
    from benchmarks.populated_cases import cases  # noqa: PLC0415

    parser = argparse.ArgumentParser()
    parser.add_argument("--output", required=True)
    parser.add_argument("--revision", required=True)
    parser.add_argument("--seeds", type=int, nargs="+", default=[17001, 17002, 17003])
    parser.add_argument("--trials", type=int, default=18)
    parser.add_argument("--reverse", action="store_true")
    parser.add_argument(
        "--size-gate",
        action="store_true",
        help="Replace root-only with a 1024-bit minimum search width",
    )
    args = parser.parse_args()
    if args.trials <= 0:
        parser.error("Use a positive trial count")
    if not __debug__:
        message = "Benchmark requires assertions enabled"
        raise RuntimeError(message)
    if Path(args.output).exists():
        raise FileExistsError(args.output)
    rows = [
        run_case(case, cutoff, args.trials, seed, reverse=args.reverse, size_gate=args.size_gate)
        for bits in (2048, 4096, 8192)
        for cutoff in (128, 1024)
        for seed in args.seeds
        for case in cases(bits, seed)
    ]
    Path(args.output).write_text(
        json.dumps(
            {
                "revision": args.revision,
                "python": sys.version,
                "platform": platform.platform(),
                "command": [
                    "python",
                    "-m",
                    "benchmarks.populated_cache",
                    *portable_command(sys.argv)[1:],
                ],
                "rows": rows,
            },
            indent=2,
        ),
        encoding="utf-8",
    )


if __name__ == "__main__":
    main()
