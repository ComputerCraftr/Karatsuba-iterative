# Copyright (c) 2021-2026 John "ComputerCraftr" Studnicka
"""Iterative multiplication with optional interior block reuse."""

from time import perf_counter_ns
from typing import TYPE_CHECKING

from karatsuba.adaptive_multiply import adaptive_multiply_iterative
from karatsuba.block_convolution import execute_block_convolution
from karatsuba.phase4_planner import BlockConvolutionPlan, Phase4Planner
from karatsuba.phase4_stats import Phase4MultiplicationStats

if TYPE_CHECKING:
    from karatsuba.baseline import KaratsubaStats
    from karatsuba.memo_cache import MemoCache
    from karatsuba.planner import PlannerCacheSynopsis


def phase4_multiply_iterative(  # noqa: PLR0913
    multiplicand: int,
    multiplier: int,
    cache: MemoCache,
    stats: KaratsubaStats | None = None,
    *,
    planner: Phase4Planner | None = None,
    synopsis: PlannerCacheSynopsis | None = None,
    toom3_min_bits: int = 512,
    forced_plan: BlockConvolutionPlan | None = None,
) -> int:
    """Use a profitable block partition or the adaptive multiplier."""
    if multiplicand == 0 or multiplier == 0:
        return 0
    negative = (multiplicand < 0) ^ (multiplier < 0)
    x, y = abs(multiplicand), abs(multiplier)
    # On fallback the adaptive root owns the execution miss and its epoch.
    entry = cache.get(x, y) if cache.peek(x, y) is not None else None
    if entry is not None:
        return -entry.product if negative else entry.product
    plan = forced_plan
    if plan is None and len(cache):
        start = perf_counter_ns() if isinstance(stats, Phase4MultiplicationStats) else 0
        plan = (planner or Phase4Planner()).plan(
            x, y, cache, synopsis=synopsis, toom3_min_bits=toom3_min_bits
        )
        if isinstance(stats, Phase4MultiplicationStats):
            stats.block_planner_ns += perf_counter_ns() - start
            stats.block_searches += 1
    if plan is None:
        product = adaptive_multiply_iterative(
            x, y, cache, stats, synopsis=synopsis, toom3_min_bits=toom3_min_bits
        )
    else:
        product = execute_block_convolution(
            x,
            y,
            plan.x_block_specs,
            plan.y_block_specs,
            cache,
            stats,
            synopsis=synopsis,
            toom3_min_bits=toom3_min_bits,
        )
    return -product if negative else product
