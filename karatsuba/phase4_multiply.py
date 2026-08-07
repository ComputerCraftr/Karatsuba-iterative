"""
Copyright (c) 2021-2026 John "ComputerCraftr" Studnicka

Phase 4 Heterogeneous Multiplier (Iterative and Recursive) supporting Sparse Block Convolution.
Includes SnapshotWarmView and SnapshotReplayView for warm-plan replay accounting.
"""

from karatsuba.adaptive_multiply import (
    adaptive_multiply_iterative,
)
from karatsuba.baseline import KaratsubaStats
from karatsuba.block_convolution import execute_block_convolution
from karatsuba.hybrid_planner import TOOM3_STRUCTURAL_MIN_BITS
from karatsuba.memo_cache import MemoCache, MemoEntry
from karatsuba.phase4_planner import BlockConvolutionPlan, Phase4Plan, Phase4Planner
from karatsuba.planner import PlannerCacheSynopsis, PlanningMode


class SnapshotWarmView(MemoCache):
    """View over a MemoCache snapshot where get/peek return hits and insert is ignored."""

    def __init__(self, cache: MemoCache) -> None:
        super().__init__(cutoff_bits=cache.cutoff_bits, enabled=True)
        self._entries = cache._entries

    def insert(self, x: int, y: int, product: int, recompute_work: int) -> MemoEntry:
        # Ignore new insertions into warm snapshot
        ax, ay = abs(x), abs(y)
        bx, by = ax.bit_length(), ay.bit_length()
        bprod = abs(product).bit_length()
        est_bytes = (bx + 7) // 8 + (by + 7) // 8 + (bprod + 7) // 8 + 64
        return MemoEntry(
            product=product,
            operand_bits_x=bx,
            operand_bits_y=by,
            recompute_work=recompute_work,
            estimated_retained_bytes=est_bytes,
        )


class SnapshotReplayView(MemoCache):
    """View over a MemoCache snapshot where peek returns hits (planner sees same world) but get ALWAYS returns None (no arithmetic reuse)."""

    def __init__(self, cache: MemoCache) -> None:
        super().__init__(cutoff_bits=cache.cutoff_bits, enabled=True)
        self._snapshot_entries = cache._entries

    def peek(self, x: int, y: int) -> MemoEntry | None:
        key = (abs(y), abs(x)) if abs(x) > abs(y) else (abs(x), abs(y))
        return self._snapshot_entries.get(key)

    def get(self, x: int, y: int, is_plan_probe: bool = False) -> MemoEntry | None:
        if is_plan_probe:
            return self.peek(x, y)
        # Arithmetic execution gets NO external cache reuse during replay
        return None

    def insert(self, x: int, y: int, product: int, recompute_work: int) -> MemoEntry:
        ax, ay = abs(x), abs(y)
        bx, by = ax.bit_length(), ay.bit_length()
        bprod = abs(product).bit_length()
        est_bytes = (bx + 7) // 8 + (by + 7) // 8 + (bprod + 7) // 8 + 64
        return MemoEntry(
            product=product,
            operand_bits_x=bx,
            operand_bits_y=by,
            recompute_work=recompute_work,
            estimated_retained_bytes=est_bytes,
        )


def phase4_multiply_iterative(
    multiplicand: int,
    multiplier: int,
    cache: MemoCache,
    stats: KaratsubaStats | None = None,
    planner: Phase4Planner | None = None,
    synopsis: PlannerCacheSynopsis | None = None,
    mode: PlanningMode = PlanningMode.SPARSE,
    toom3_min_bits: int = TOOM3_STRUCTURAL_MIN_BITS,
    forced_plan: Phase4Plan | None = None,
) -> int:
    if multiplicand == 0 or multiplier == 0:
        return 0

    is_negative = (multiplicand < 0) ^ (multiplier < 0)
    x = abs(multiplicand)
    y = abs(multiplier)

    # 1. Exact root hit check
    centry = cache.get(x, y)
    if centry is not None:
        return -centry.product if is_negative else centry.product

    p4_planner = planner if planner is not None else Phase4Planner()

    if forced_plan is not None:
        chosen_plan = forced_plan
    else:
        chosen_plan = p4_planner.plan(
            x, y, cache, synopsis, toom3_min_bits=toom3_min_bits
        )

    if isinstance(chosen_plan, BlockConvolutionPlan):
        prod = execute_block_convolution(
            x, y, chosen_plan.x_block_specs, chosen_plan.y_block_specs, cache, stats
        )
    else:
        prod = adaptive_multiply_iterative(
            multiplicand=x,
            multiplier=y,
            cache=cache,
            stats=stats,
            planner=p4_planner.hybrid_planner,
            synopsis=synopsis,
            mode=mode,
            toom3_min_bits=toom3_min_bits,
        )

    return -prod if is_negative else prod


def phase4_multiply_recursive(
    multiplicand: int,
    multiplier: int,
    cache: MemoCache,
    stats: KaratsubaStats | None = None,
    planner: Phase4Planner | None = None,
    synopsis: PlannerCacheSynopsis | None = None,
    mode: PlanningMode = PlanningMode.SPARSE,
    toom3_min_bits: int = TOOM3_STRUCTURAL_MIN_BITS,
    forced_plan: Phase4Plan | None = None,
) -> int:
    return phase4_multiply_iterative(
        multiplicand=multiplicand,
        multiplier=multiplier,
        cache=cache,
        stats=stats,
        planner=planner,
        synopsis=synopsis,
        mode=mode,
        toom3_min_bits=toom3_min_bits,
        forced_plan=forced_plan,
    )
