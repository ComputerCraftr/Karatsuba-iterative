"""Benchmark-only cache admission experiments for two consecutive calls."""

from __future__ import annotations

import argparse
import json
import platform
import random
import sys
import time
from pathlib import Path
from typing import Any

from benchmarks.compare import portable_command
from benchmarks.cross_call import ProofCache, computed_keys, make_case, prove
from karatsuba import MemoCache, adaptive_multiply_iterative, karatsuba_multiply_iterative
from karatsuba.adaptive_multiply import _combine, _schedule
from karatsuba.planner import PlannerCacheSynopsis
from karatsuba.splits import choose_split

POLICIES = (
    "native",
    "fixed",
    "adaptive",
    "loop-default",
    "shallow",
    "read-only",
    "write-only",
    "write-then-read",
    "neither",
    "lean-handoff",
)


def experimental(x: int, y: int, cache: MemoCache, policy: str) -> int:
    """Run a local copy of the mixed engine with independent cache controls."""
    reads = policy not in {"write-only", "neither"}
    writes = policy not in {"read-only", "neither"}
    shallow = policy in {"shallow", "lean"}
    cutoff = max(cache.cutoff_bits, 16)
    floor = cache.min_cache_bits
    stack = [(0, abs(x), abs(y), 1, 1)]
    values: list[tuple[int, int]] = []
    synopsis = PlannerCacheSynopsis.recent(cache) if len(cache) and reads else None
    while stack:
        op, a, b, arg, depth = stack.pop()
        if op == -1:
            value, work = values.pop()
            values.append((-value, work))
            continue
        if op > 0:
            value, work = _combine(values, op, arg)
        else:
            allowed = (
                depth <= 2
                if shallow
                else depth == 1 or (a.bit_length() >= floor and b.bit_length() >= floor)
            )
            entry = cache.get(a, b) if reads and allowed else None
            if entry is not None:
                values.append((entry.product, entry.recompute_work))
                continue
            if a.bit_length() > cutoff and b.bit_length() > cutoff:
                if policy == "lean":
                    kind = 2
                    shift = min((a.bit_length() + 15) // 16, (b.bit_length() + 15) // 16) // 2 * 16
                else:
                    hints = synopsis if min(a.bit_length(), b.bit_length()) >= 768 else None
                    kind, shift = choose_split(a, b, cache, hints, 512)
                frames: list[tuple[int, int, int, int]] = []
                _schedule(frames, (kind, a, b, shift), depth + 1)
                stack.extend(
                    (fop, fx, fy, fa, depth if fop > 0 else depth + 1) for fop, fx, fy, fa in frames
                )
                continue
            value = a * b
            work = ((a.bit_length() + 15) // 16) * ((b.bit_length() + 15) // 16)
        allowed = (
            depth <= 2
            if shallow
            else depth == 1 or (a.bit_length() >= floor and b.bit_length() >= floor)
        )
        if writes and allowed:
            cache.insert(a, b, value, work)
        values.append((value, work))
    result = values[0][0]
    return -result if (x < 0) != (y < 0) else result


def lean_prime(x: int, y: int, cache: MemoCache) -> int:
    """Split once, use fixed Karatsuba on children and admit shallow results."""
    a, b = abs(x), abs(y)
    shift = min((a.bit_length() + 15) // 16, (b.bit_length() + 15) // 16) // 2 * 16
    mask = (1 << shift) - 1
    low_a, low_b = a & mask, b & mask
    high_a, high_b = a >> shift, b >> shift
    children = ((low_a, low_b), (low_a + high_a, low_b + high_b), (high_a, high_b))
    products = []
    works = []
    for u, v in children:
        product = karatsuba_multiply_iterative(u, v, cutoff_bits=cache.cutoff_bits)
        work = ((u.bit_length() + 15) // 16) * ((v.bit_length() + 15) // 16)
        cache.insert(u, v, product, work)
        products.append(product)
        works.append(work)
    low, middle, high = products
    result = (high << (2 * shift)) + ((middle - high - low) << shift) + low
    cache.insert(a, b, result, sum(works))
    return -result if (x < 0) != (y < 0) else result


def multiply(policy: str, x: int, y: int, cache: MemoCache, *, second: bool = False) -> int:
    """Select native, fixed, current or benchmark-only policy."""
    if policy == "native":
        return x * y
    if policy == "fixed":
        return karatsuba_multiply_iterative(x, y, cutoff_bits=cache.cutoff_bits)
    if policy == "lean-handoff":
        return adaptive_multiply_iterative(x, y, cache) if second else lean_prime(x, y, cache)
    if policy == "write-then-read":
        return experimental(x, y, cache, "read-only" if second else "write-only")
    if policy == "adaptive":
        return adaptive_multiply_iterative(x, y, cache)
    return experimental(x, y, cache, policy)


def parse_args() -> argparse.Namespace:
    """Check that the run can collect timing and proof records."""
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", required=True)
    parser.add_argument("--revision", required=True)
    parser.add_argument("--seeds", type=int, nargs="+", default=[12501, 12502, 12503])
    parser.add_argument("--trials", type=int, default=15)
    parser.add_argument("--reverse", action="store_true")
    args = parser.parse_args()
    if not __debug__:
        parser.error("The separate provenance run requires Python assertions")
    if args.trials <= 0:
        parser.error("Use a positive trial count")
    return args


def main() -> None:
    """Run paired trials in deterministic shuffled order and save raw timings."""
    args = parse_args()
    rows: list[dict[str, Any]] = []
    for bits in (2048, 4096):
        for cutoff in (128, 1024):
            for label in ("low", "high", "off-center", "midpoint", "no-share"):
                for seed in args.seeds:
                    case = make_case(bits, label, seed)
                    proof = prove(case, cutoff)
                    computed = computed_keys(case, cutoff)
                    target = case.target
                    state = (
                        "no-target"
                        if target is None
                        else (
                            "written"
                            if target in proof.first_keys
                            else "computed-not-written"
                            if target in computed
                            else "not-computed"
                        )
                    )
                    records: dict[str, list[tuple[int, int]]] = {p: [] for p in POLICIES}
                    for trial in range(args.trials):
                        policies = list(POLICIES)
                        random.Random(seed + trial).shuffle(policies)
                        if args.reverse:
                            policies.reverse()
                        for policy in policies:
                            cache = MemoCache(cutoff_bits=cutoff)
                            start = time.perf_counter_ns()
                            first = multiply(policy, *case.first, cache)
                            middle = time.perf_counter_ns()
                            second = multiply(policy, *case.second, cache, second=True)
                            end = time.perf_counter_ns()
                            if (
                                first != case.first[0] * case.first[1]
                                or second != case.second[0] * case.second[1]
                            ):
                                raise AssertionError((policy, bits, cutoff, label, seed))
                            records[policy].append((middle - start, end - middle))
                    for policy, samples in records.items():
                        policy_proof = ProofCache(cutoff)
                        x, y = case.first
                        assert multiply(policy, x, y, policy_proof) == x * y
                        policy_proof.phase = 2
                        x, y = case.second
                        assert policy_proof.peek(x, y) is None
                        assert multiply(policy, x, y, policy_proof, second=True) == x * y
                        assert policy_proof.credited <= policy_proof.first_keys
                        assert policy_proof.plan_credited <= policy_proof.first_keys
                        rows.append(
                            {
                                "bits": bits,
                                "cutoff": cutoff,
                                "label": label,
                                "seed": seed,
                                "policy": policy,
                                "samples_ns": samples,
                                "total_ns": [a + b for a, b in samples],
                                "target_state": state,
                                "target_written_by_policy": target in policy_proof.first_keys,
                                "first_keys": [
                                    list(key) for key in sorted(policy_proof.first_keys)
                                ],
                                "target_execution_hit": target in policy_proof.credited,
                                "target_plan_hit": target in policy_proof.plan_credited,
                                "execution_hits": [
                                    list(key) for key in sorted(policy_proof.credited)
                                ],
                                "plan_hits": [
                                    list(key) for key in sorted(policy_proof.plan_credited)
                                ],
                            }
                        )
    Path(args.output).write_text(
        json.dumps(
            {
                "revision": args.revision,
                "python": sys.version,
                "platform": platform.platform(),
                "command": [
                    "python",
                    "-m",
                    "benchmarks.cross_call_policies",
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
