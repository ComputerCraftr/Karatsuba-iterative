"""Matched-tree recursive cache controls for integer multiplication."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import TYPE_CHECKING

from karatsuba import adaptive_multiply_iterative, karatsuba_multiply_iterative
from karatsuba.planner import PlannerCacheSynopsis

if TYPE_CHECKING:
    from karatsuba import MemoCache
    from karatsuba.baseline import KaratsubaStats
from karatsuba.toom3 import interpolate


@dataclass(slots=True)
class Counts:
    """Count actual split types and leaf multiplications in a proof run."""

    k2: int = 0
    toom: int = 0
    leaves: int = 0
    leaf_work: int = 0


type Recurse = Callable[[int, int, int, Recurse], tuple[int, int]]


def multiply(  # noqa: PLR0913, C901, PLR0915
    x: int,
    y: int,
    cache: MemoCache,
    *,
    tree: str,
    reads: bool,
    writes: bool,
    counts: Counts | None = None,
) -> int:
    """Use a conventional K2 or mixed tree with independent cache switches."""
    if tree not in {"k2", "mixed"}:
        raise ValueError(tree)
    if not x or not y:
        return 0
    cutoff = max(cache.cutoff_bits, 16)
    floor = cache.min_cache_bits

    def rec(left: int, right: int, depth: int, recurse: Recurse) -> tuple[int, int]:
        negative = (left < 0) != (right < 0)
        a, b = abs(left), abs(right)
        bx, by = a.bit_length(), b.bit_length()
        eligible = depth == 1 or (bx >= floor and by >= floor)
        if reads and cache.enabled and eligible:
            entry = cache.get(a, b)
            if entry is not None:
                return (-entry.product if negative else entry.product), entry.recompute_work
        if bx <= cutoff or by <= cutoff:
            if counts is not None:
                counts.leaves += 1
            product = a * b
            work = ((bx + 15) // 16) * ((by + 15) // 16)
            if counts is not None:
                counts.leaf_work += work
        else:
            dx, dy = (bx + 15) // 16, (by + 15) // 16
            small, large = min(dx, dy), max(dx, dy)
            third = (large + 2) // 3
            toom = tree == "mixed" and min(bx, by) >= 512 and 2 * third < small
            shift = (third if toom else small // 2) * 16
            mask = (1 << shift) - 1
            a0, b0 = a & mask, b & mask
            a1, b1 = a >> shift, b >> shift
            if not toom:
                if counts is not None:
                    counts.k2 += 1
                p0, w0 = recurse(a0, b0, depth + 1, recurse)
                p1, w1 = recurse(a0 + a1, b0 + b1, depth + 1, recurse)
                p2, w2 = recurse(a1, b1, depth + 1, recurse)
                product = (p2 << (2 * shift)) + ((p1 - p2 - p0) << shift) + p0
                work = w0 + w1 + w2
            else:
                if counts is not None:
                    counts.toom += 1
                a2, b2 = a1 >> shift, b1 >> shift
                a1, b1 = a1 & mask, b1 & mask
                p0, w0 = recurse(a0, b0, depth + 1, recurse)
                p1, w1 = recurse(a0 + a1 + a2, b0 + b1 + b2, depth + 1, recurse)
                pn, wn = recurse(a0 - a1 + a2, b0 - b1 + b2, depth + 1, recurse)
                p2, w2 = recurse(a0 + 2 * a1 + 4 * a2, b0 + 2 * b1 + 4 * b2, depth + 1, recurse)
                p4, w4 = recurse(a2, b2, depth + 1, recurse)
                product = interpolate(shift, (p0, p1, pn, p2, p4))
                work = w0 + w1 + wn + w2 + w4
        if writes and cache.enabled and eligible:
            cache.insert(a, b, product, work)
        return (-product if negative else product), work

    return rec(x, y, 1, rec)[0]


ARMS = (
    "native",
    "fixed-public",
    "public-k2",
    "public-mixed",
    "public-disabled",
    "public-adaptive",
    "k2-none",
    "k2-read",
    "k2-write",
    "k2-read-write",
    "k2-primed-read",
    "mixed-none",
    "mixed-read",
    "mixed-write",
    "mixed-read-write",
    "mixed-primed-read",
)


def execute(  # noqa: PLR0913
    arm: str,
    x: int,
    y: int,
    cache: MemoCache,
    *,
    second: bool,
    counts: Counts | None = None,
    public_stats: KaratsubaStats | None = None,
) -> int:
    """Run one named control with its designated independent read/write policy."""
    if arm == "native":
        return x * y
    if arm == "fixed-public":
        return karatsuba_multiply_iterative(x, y, cutoff_bits=cache.cutoff_bits, stats=public_stats)
    if arm.startswith("public-"):
        hints = None if arm == "public-adaptive" else PlannerCacheSynopsis(())
        return adaptive_multiply_iterative(
            x,
            y,
            cache,
            public_stats,
            synopsis=hints,
            toom3_min_bits=1_000_000 if arm == "public-k2" else 512,
        )
    tree, mode = arm.split("-", 1)
    read = mode in {"read", "read-write"} or (mode == "primed-read" and second)
    write = mode in {"write", "read-write"} or (mode == "primed-read" and not second)
    return multiply(x, y, cache, tree=tree, reads=read, writes=write, counts=counts)
